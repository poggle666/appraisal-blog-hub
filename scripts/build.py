"""네이버 블로그 RSS를 읽어 구글 노출용 페이지(docs/)를 다시 만든다.

만드는 것
  docs/index.html            주제별 글 목록 (각 글 소개 페이지와 네이버 원문으로 연결)
  docs/posts/<글번호>.html    글마다 소개 페이지 (요약, 글 목차, 원문 링크, 같은 주제 글)
  docs/sitemap.xml           모든 페이지와 실제로 내용이 바뀐 날짜(lastmod)
  docs/feed.xml              최근 글 Atom 피드 (Search Console에 사이트맵으로 추가 제출 가능)

사용법:
  python scripts/build.py            # RSS와 글 목차를 받아 data/를 갱신하고 페이지 생성
  python scripts/build.py --offline  # 네트워크 없이 저장된 data/만으로 페이지 생성

RSS를 받지 못하면 기존 목록과 페이지를 그대로 두고 오류로 끝난다.
글 목차를 못 받은 글은 이전에 저장한 목차를 쓰고, 없으면 목차 없이 만든다.
"""
import hashlib
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"
KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST).replace(microsecond=0)

UA = "Mozilla/5.0 (compatible; appraisal-blog-hub/1.0; +https://poggle666.github.io/appraisal-blog-hub/)"
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
OUTLINE_REFRESH_DAYS = 7      # 발행 후 이 기간 안의 글은 목차를 다시 읽어 수정 사항을 반영
OUTLINE_REFRESH_HOURS = 12    # 같은 글 목차를 다시 읽는 최소 간격
MAX_OUTLINE_FETCH = 20        # 한 번 실행에 목차를 읽는 최대 글 수
RELATED_COUNT = 6
FEED_COUNT = 20
LASTMOD_MARK = "@@LASTMOD@@"

CSS = """
body{margin:0;font:16px/1.7 system-ui,-apple-system,"Malgun Gothic",sans-serif;color:#101418;background:#fff}
main{max-width:760px;margin:0 auto;padding:24px 18px 60px}
h1{font-size:25px;line-height:1.35;margin:6px 0 10px}
h2{font-size:19px;margin:34px 0 8px;padding-top:12px;border-top:2px solid #101418}
h3{font-size:17px;margin:20px 0 2px}
a{color:#0b57d0} p{margin:6px 0} ol,ul{padding-left:22px;margin:6px 0} li{margin:3px 0}
.d,.bc,.tags{color:#5a6470;font-size:14px}
.cta{margin:22px 0;padding:14px 16px;border:1px solid #c9d3dd;border-radius:8px;background:#f5f8fb}
.cta a{font-weight:700}
.toc a{margin-right:12px}
footer{margin-top:44px;padding-top:12px;border-top:1px solid #d6dce2;color:#5a6470;font-size:14px}
""".strip()


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch(url, ua=UA):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


# ---------------------------------------------------------------- RSS

def clean_text(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^안녕하세요,?\s*윤평가사입니다\.?\s*", "", s)
    s = re.sub(r"\.{2,}$", "", s).strip()  # RSS가 본문을 자른 자리의 '.......'
    # 첫 소제목(■) 앞의 도입부만 요약으로 쓴다. 도입부가 너무 짧으면 그대로 둔다
    intro = s.split("■", 1)[0].strip()
    if len(intro) >= 40:
        s = intro
    if len(s) > 160:
        s = s[:160].rsplit(" ", 1)[0] + " …"
    return s


def parse_rss(raw, blog_id):
    root = ET.fromstring(raw)
    posts = {}
    for item in root.iter("item"):
        link = (item.findtext("guid") or item.findtext("link") or "").strip()
        m = re.search(rf"{blog_id}/(\d+)", link)
        if not m:
            continue
        log_no = m.group(1)
        date = item.findtext("pubDate") or item.findtext("pubdate") or ""
        try:
            date = parsedate_to_datetime(date).astimezone(KST).isoformat()
        except (TypeError, ValueError):
            date = ""
        tags = [t.strip() for t in (item.findtext("tag") or "").split(",") if t.strip()]
        posts[log_no] = {
            "title": (item.findtext("title") or "").strip(),
            "category": (item.findtext("category") or "").strip(),
            "date": date,
            "excerpt": clean_text(item.findtext("description")),
            "tags": tags,
        }
    return posts


# ---------------------------------------------------------------- 글 목차 (■ 소제목)

def extract_outline(page):
    """글 본문에서 '■'로 시작하는 소제목을 차례대로 뽑는다."""
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section)>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", "", page))
    out = []
    for line in text.splitlines():
        s = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", line).replace("\xa0", " ").strip()
        if not s.startswith("■"):
            continue
        h = re.sub(r"\s+", " ", s.lstrip("■").strip())
        if not h or len(h) > 80 or h.startswith("마치며") or h in out:
            continue
        out.append(h)
    return out


def refresh_outlines(blog_id, posts):
    """새 글과 최근 글의 목차를 네이버 모바일 글 페이지에서 읽는다. 실패하면 이전 값을 둔다."""
    todo = []
    for log_no, p in posts.items():
        if "outline" not in p:
            todo.append(log_no)
            continue
        try:
            age = NOW - datetime.fromisoformat(p.get("date", ""))
            last = NOW - datetime.fromisoformat(p.get("outline_at", ""))
        except ValueError:
            continue
        if age < timedelta(days=OUTLINE_REFRESH_DAYS) and last >= timedelta(hours=OUTLINE_REFRESH_HOURS):
            todo.append(log_no)
    for log_no in sorted(todo, reverse=True)[:MAX_OUTLINE_FETCH]:
        url = f"https://m.blog.naver.com/{blog_id}/{log_no}"
        try:
            outline = extract_outline(fetch(url, MOBILE_UA).decode("utf-8", "replace"))
        except Exception as ex:  # 네트워크 오류 등: 이전 목차 유지
            print(f"목차 읽기 실패 {log_no}: {ex}")
            continue
        if not outline and posts[log_no].get("outline"):
            print(f"목차 없음 {log_no}: 이전 목차 유지")
            continue
        print(f"목차 {log_no}: {len(outline)}개")
        posts[log_no]["outline"] = outline
        posts[log_no]["outline_at"] = NOW.isoformat()


# ---------------------------------------------------------------- 페이지

def esc(s):
    return html.escape(str(s or ""), quote=True)


def jsonld(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return '<script type="application/ld+json">' + s.replace("</", "<\\/") + "</script>"


def naver_url(site, log_no):
    return f"https://m.blog.naver.com/{site['blog_id']}/{log_no}"


def post_url(site, log_no):
    return f"{site['site_url']}posts/{log_no}.html"


def cat_name(site, c):
    return site.get("category_names", {}).get(c, c) or "기타"


def summary_of(log_no, p, summaries):
    return summaries.get(log_no) or p.get("excerpt", "")


def author_ld(site):
    return {
        "@type": "Person",
        "name": site.get("author", "윤평가사"),
        "jobTitle": "감정평가사",
        "worksFor": {"@type": "Organization", "name": site.get("org", "감정평가법인감동")},
        "url": f"https://m.blog.naver.com/{site['blog_id']}",
    }


def head(site, title, desc, url, extra=""):
    verify = site.get("google_site_verification", "").strip()
    verify_tag = f'<meta name="google-site-verification" content="{esc(verify)}">\n' if verify else ""
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{verify_tag}<link rel="canonical" href="{esc(url)}">
<link rel="alternate" type="application/atom+xml" title="{esc(site['title'])}" href="{esc(site['site_url'])}feed.xml">
<meta property="og:site_name" content="{esc(site.get('blog_name', '윤평가사의 인사이트'))}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:locale" content="ko_KR">
{extra}<style>{CSS}</style></head><body><main>
"""


def foot(site):
    return f"""<footer><p>{esc(site['footer'])}<br>
네이버 블로그 : <a href="https://m.blog.naver.com/{esc(site['blog_id'])}">https://m.blog.naver.com/{esc(site['blog_id'])}</a><br>
문의 : {esc(site['email'])}<br>
이 페이지는 <a href="{esc(site['site_url'])}">윤평가사의 인사이트 글 모음</a>의 일부입니다. 내용 갱신 : {LASTMOD_MARK}</p></footer>
</main></body></html>
"""


def sorted_posts(posts):
    return sorted(posts.items(), key=lambda x: x[1].get("date", ""), reverse=True)


def related(site, log_no, posts):
    me = posts[log_no]
    ordered = sorted_posts(posts)
    same = [(k, p) for k, p in ordered if k != log_no and p.get("category") == me.get("category")]
    other = [(k, p) for k, p in ordered if k != log_no and p.get("category") != me.get("category")]
    return (same + other)[:RELATED_COUNT]


def render_post(site, log_no, posts, summaries):
    p = posts[log_no]
    url = post_url(site, log_no)
    src = naver_url(site, log_no)
    title = p["title"]
    summary = summary_of(log_no, p, summaries)
    cname = cat_name(site, p.get("category"))
    day = p.get("date", "")[:10]
    outline = p.get("outline") or []
    tags = p.get("tags") or []

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BlogPosting",
                "headline": title,
                "description": summary,
                "url": url,
                "mainEntityOfPage": url,
                "isBasedOn": src,
                "inLanguage": "ko",
                "articleSection": cname,
                "datePublished": p.get("date", ""),
                "dateModified": LASTMOD_MARK,
                "author": author_ld(site),
                **({"keywords": ", ".join(tags)} if tags else {}),
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": site.get("short_title", "윤평가사의 인사이트 글 모음"), "item": site["site_url"]},
                    {"@type": "ListItem", "position": 2, "name": title, "item": url},
                ],
            },
        ],
    }
    extra = (
        '<meta property="og:type" content="article">\n'
        f'<meta property="article:published_time" content="{esc(p.get("date", ""))}">\n'
        f'<meta property="article:section" content="{esc(cname)}">\n'
        + jsonld(ld) + "\n"
    )
    page_title = f"{title} | {site.get('blog_name', '윤평가사의 인사이트')}"
    out = [head(site, page_title, summary, url, extra)]
    out.append(
        f'<p class="bc"><a href="{esc(site["site_url"])}">{esc(site.get("short_title", "윤평가사의 인사이트 글 모음"))}</a>'
        f' › {esc(cname)}</p>'
    )
    out.append(f"<article><h1>{esc(title)}</h1>")
    out.append(f'<p class="d">{esc(day)} · {esc(cname)} · 글 윤평가사(감정평가사, 감정평가법인감동)</p>')
    out.append(f"<h2>요약</h2><p>{esc(summary)}</p>")
    if outline:
        out.append("<h2>이 글에서 다루는 내용</h2><ol>")
        out.extend(f"<li>{esc(h)}</li>" for h in outline)
        out.append("</ol>")
    out.append(
        f'<p class="cta">전체 글과 그림·표는 네이버 블로그에 있습니다.<br>'
        f'<a href="{esc(src)}">네이버 블로그에서 「{esc(title)}」 전체 글 읽기</a></p>'
    )
    if tags:
        out.append(f'<p class="tags">관련 키워드 : {esc(" · ".join(tags))}</p>')
    out.append("</article>")
    rel = related(site, log_no, posts)
    if rel:
        out.append("<h2>함께 보면 좋은 글</h2><ul>")
        for k, q in rel:
            out.append(
                f'<li><a href="{esc(post_url(site, k))}">{esc(q["title"])}</a>'
                f' <span class="d">({esc(q.get("date", "")[:10])})</span></li>'
            )
        out.append("</ul>")
    out.append(foot(site))
    return "\n".join(out)


def render_index(site, posts, summaries):
    order = site.get("category_order", [])
    groups = {}
    for log_no, p in posts.items():
        groups.setdefault(p.get("category") or "기타", []).append((log_no, p))
    cats = [c for c in order if c in groups] + sorted(c for c in groups if c not in order)

    toc = []
    sections = []
    for i, c in enumerate(cats, 1):
        anchor = f"c{i}"
        name = cat_name(site, c)
        toc.append(f'<a href="#{anchor}">{esc(name)}</a>')
        rows = []
        for log_no, p in sorted(groups[c], key=lambda x: x[1].get("date", ""), reverse=True):
            rows.append(
                f'<article><h3><a href="{esc(post_url(site, log_no))}">{esc(p["title"])}</a></h3>'
                f'<p class="d">{esc(p.get("date", "")[:10])} · <a href="{esc(naver_url(site, log_no))}">네이버 블로그 원문</a></p>'
                f"<p>{esc(summary_of(log_no, p, summaries))}</p></article>"
            )
        sections.append(f'<section id="{anchor}"><h2>{esc(name)}</h2>{"".join(rows)}</section>')

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": site.get("short_title", "윤평가사의 인사이트 글 모음"),
                "url": site["site_url"],
                "inLanguage": "ko",
                "author": author_ld(site),
            },
            {
                "@type": "ItemList",
                "itemListElement": [
                    {"@type": "ListItem", "position": i, "url": post_url(site, k), "name": p["title"]}
                    for i, (k, p) in enumerate(sorted_posts(posts), 1)
                ],
            },
        ],
    }
    out = [head(site, site["title"], site["intro"], site["site_url"], '<meta property="og:type" content="website">\n' + jsonld(ld) + "\n")]
    out.append(f"<h1>{esc(site['title'])}</h1>")
    out.append(f"<p>{esc(site['intro'])}</p>")
    out.append(f'<p class="toc">{"".join(toc)}</p>')
    out.extend(sections)
    out.append(foot(site))
    return "\n".join(out)


# ---------------------------------------------------------------- 저장·사이트맵·피드

def write_pages(site, pages, state):
    """내용이 바뀐 페이지만 lastmod를 지금 시각으로 바꾸고 파일을 쓴다."""
    for rel, body in pages.items():
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        st = state.get(rel)
        if not st or st.get("hash") != digest:
            st = {"hash": digest, "lastmod": NOW.isoformat()}
            state[rel] = st
        path = DOCS / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fill_lastmod(body, st["lastmod"]), encoding="utf-8")
    for rel in list(state):
        if rel not in pages:
            (DOCS / rel).unlink(missing_ok=True)
            del state[rel]


def fill_lastmod(body, lastmod):
    # JSON-LD의 dateModified는 전체 시각, 화면 표시는 날짜만
    body = body.replace(f'"dateModified":"{LASTMOD_MARK}"', f'"dateModified":"{lastmod}"')
    return body.replace(LASTMOD_MARK, lastmod[:10])


def write_sitemap(site, state):
    urls = []
    for rel in sorted(state, key=lambda r: (r != "index.html", r)):
        loc = site["site_url"] if rel == "index.html" else site["site_url"] + rel
        urls.append(f"  <url><loc>{esc(loc)}</loc><lastmod>{state[rel]['lastmod']}</lastmod></url>")
    (DOCS / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls) + "\n</urlset>\n",
        encoding="utf-8",
    )


def write_feed(site, posts, summaries, state):
    entries = []
    latest = sorted_posts(posts)[:FEED_COUNT]
    for log_no, p in latest:
        url = post_url(site, log_no)
        upd = state.get(f"posts/{log_no}.html", {}).get("lastmod", p.get("date", ""))
        entries.append(
            "  <entry>\n"
            f"    <title>{esc(p['title'])}</title>\n"
            f'    <link href="{esc(url)}"/>\n'
            f"    <id>{esc(url)}</id>\n"
            f"    <published>{esc(p.get('date', ''))}</published>\n"
            f"    <updated>{esc(upd)}</updated>\n"
            f"    <summary>{esc(summary_of(log_no, p, summaries))}</summary>\n"
            "  </entry>"
        )
    updated = max((state[r]["lastmod"] for r in state), default=NOW.isoformat())
    (DOCS / "feed.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"  <title>{esc(site['title'])}</title>\n"
        f'  <link href="{esc(site["site_url"])}"/>\n'
        f'  <link rel="self" href="{esc(site["site_url"])}feed.xml"/>\n'
        f"  <id>{esc(site['site_url'])}</id>\n"
        f"  <updated>{esc(updated)}</updated>\n"
        f"  <author><name>{esc(site.get('author', '윤평가사'))}</name></author>\n"
        + "\n".join(entries) + "\n</feed>\n",
        encoding="utf-8",
    )


def main():
    site = load("site.json", {})
    posts = load("posts.json", {})
    summaries = load("summaries.json", {})
    state = load("pages.json", {})
    offline = "--offline" in sys.argv

    if not offline:
        fresh = parse_rss(fetch(f"https://rss.blog.naver.com/{site['blog_id']}.xml"), site["blog_id"])
        if not fresh:
            sys.exit("RSS에서 글을 하나도 찾지 못했습니다. 기존 페이지를 그대로 둡니다.")
        for log_no, p in fresh.items():
            posts[log_no] = {**posts.get(log_no, {}), **p}
        print(f"RSS 글 {len(fresh)}편, 누적 {len(posts)}편")
        refresh_outlines(site["blog_id"], posts)
        save("posts.json", dict(sorted(posts.items(), reverse=True)))

    pages = {"index.html": render_index(site, posts, summaries)}
    for log_no in posts:
        pages[f"posts/{log_no}.html"] = render_post(site, log_no, posts, summaries)

    DOCS.mkdir(exist_ok=True)
    write_pages(site, pages, state)
    save("pages.json", dict(sorted(state.items())))
    write_sitemap(site, state)
    write_feed(site, posts, summaries, state)
    (DOCS / ".nojekyll").touch()
    print(f"페이지 {len(pages)}개 생성")


if __name__ == "__main__":
    main()
