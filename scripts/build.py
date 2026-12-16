"""네이버 블로그 RSS를 읽어 글 목록 페이지(docs/)를 다시 만든다.

사용법:
  python scripts/build.py            # RSS를 받아 data/posts.json을 갱신하고 페이지 생성
  python scripts/build.py --offline  # RSS 없이 저장된 글 목록만으로 페이지 생성

RSS를 받지 못하면 기존 목록과 페이지를 그대로 두고 오류로 끝난다.
"""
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


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def fetch_rss(blog_id):
    url = f"https://rss.blog.naver.com/{blog_id}.xml"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (blog-hub RSS reader)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def clean_text(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^안녕하세요,?\s*윤평가사입니다\.?\s*", "", s)
    s = s.rstrip(". ")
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


def render(site, posts, summaries):
    e = html.escape
    order = site.get("category_order", [])
    names = site.get("category_names", {})
    groups = {}
    for log_no, p in posts.items():
        groups.setdefault(p.get("category") or "기타", []).append((log_no, p))
    cats = [c for c in order if c in groups] + sorted(c for c in groups if c not in order)

    sections = []
    for c in cats:
        items = sorted(groups[c], key=lambda x: x[1].get("date", ""), reverse=True)
        rows = []
        for log_no, p in items:
            url = f"https://m.blog.naver.com/{site['blog_id']}/{log_no}"
            summary = summaries.get(log_no) or p.get("excerpt", "")
            day = p.get("date", "")[:10]
            rows.append(
                f'<article><h3><a href="{e(url)}">{e(p["title"])}</a></h3>'
                f'<p class="d">{e(day)}</p><p>{e(summary)}</p></article>'
            )
        sections.append(f'<section><h2>{e(names.get(c, c))}</h2>{"".join(rows)}</section>')

    verify = site.get("google_site_verification", "").strip()
    verify_tag = f'<meta name="google-site-verification" content="{e(verify)}">' if verify else ""
    newest = max((p.get("date", "") for p in posts.values()), default="")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(site['title'])}</title>
<meta name="description" content="{e(site['intro'])}">
{verify_tag}
<link rel="canonical" href="{e(site['site_url'])}">
<meta property="og:title" content="{e(site['title'])}">
<meta property="og:description" content="{e(site['intro'])}">
<meta property="og:url" content="{e(site['site_url'])}">
<style>
body{{margin:0;font:16px/1.65 system-ui,-apple-system,"Malgun Gothic",sans-serif;color:#101418;background:#fff}}
main{{max-width:760px;margin:0 auto;padding:28px 18px 60px}}
h1{{font-size:26px;line-height:1.3;margin:0 0 12px}}
h2{{font-size:20px;margin:36px 0 6px;padding-top:12px;border-top:3px solid #101418}}
h3{{font-size:17px;margin:18px 0 2px}}
a{{color:#0b57d0}} p{{margin:4px 0}} .d{{color:#5a6470;font-size:14px}}
footer{{margin-top:40px;color:#5a6470;font-size:14px}}
</style></head><body><main>
<h1>{e(site['title'])}</h1>
<p>{e(site['intro'])}</p>
{''.join(sections)}
<footer><p>{e(site['footer'])}<br>
블로그 : <a href="https://m.blog.naver.com/{e(site['blog_id'])}">https://m.blog.naver.com/{e(site['blog_id'])}</a><br>
문의 : {e(site['email'])}<br>
마지막 갱신 : {e(newest[:10])}</p></footer>
</main></body></html>
""", newest


def main():
    site = load("site.json", {})
    posts = load("posts.json", {})
    summaries = load("summaries.json", {})

    if "--offline" not in sys.argv:
        fresh = parse_rss(fetch_rss(site["blog_id"]), site["blog_id"])
        if not fresh:
            sys.exit("RSS에서 글을 하나도 찾지 못했습니다. 기존 페이지를 그대로 둡니다.")
        for log_no, p in fresh.items():
            posts[log_no] = p
        print(f"RSS 글 {len(fresh)}편, 누적 {len(posts)}편")
        (DATA / "posts.json").write_text(
            json.dumps(dict(sorted(posts.items(), reverse=True)), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    page, newest = render(site, posts, summaries)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    lastmod = newest[:10] or datetime.now(KST).date().isoformat()
    (DOCS / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{html.escape(site['site_url'])}</loc><lastmod>{lastmod}</lastmod></url>\n"
        "</urlset>\n",
        encoding="utf-8",
    )
    (DOCS / ".nojekyll").touch()


if __name__ == "__main__":
    main()
