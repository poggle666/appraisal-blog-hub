# 윤평가사의 인사이트 글 모음 (구글 노출용)

네이버 블로그(poggle1124)의 RSS를 3시간마다 읽어 구글이 찾아갈 수 있는 페이지를 자동으로 다시 만듭니다.
주소 : https://poggle666.github.io/appraisal-blog-hub/

## 만드는 페이지
- `docs/index.html` : 주제별 글 목록. 각 글의 소개 페이지와 네이버 원문으로 연결합니다.
- `docs/posts/<글번호>.html` : 글마다 한 장. 요약, 글 목차(본문의 ■ 소제목), 네이버 원문 링크, 같은 주제의 다른 글, 구조화 데이터(BlogPosting·BreadcrumbList).
- `docs/sitemap.xml` : 모든 페이지와 실제로 내용이 바뀐 시각(lastmod). Search Console에 제출된 주소입니다.
- `docs/feed.xml` : 최근 글 Atom 피드. Search Console에 사이트맵으로 추가 제출할 수 있습니다.

## 손으로 고칠 수 있는 것
- 글 요약 : `data/summaries.json`에 `"글번호": "요약"`을 넣습니다. 없으면 RSS의 첫 문단을 씁니다. 요약은 원문을 복사하지 말고 따로 써야 합니다.
- 카테고리 이름·순서, 소개 문구, 구글 확인 코드 : `data/site.json`.
- 네이버에서 지운 글 : `data/posts.json`에서 그 글번호 항목을 지우면 다음 실행 때 페이지도 지워집니다.

## 자동 처리
- 실행 : `.github/workflows/update.yml` (3시간마다, Actions 탭에서 수동 실행도 가능).
- 글 목차는 새 글과 발행 7일 안의 글만 네이버 모바일 글 페이지에서 다시 읽습니다. 못 읽으면 이전 목차를 씁니다.
- `data/pages.json`에 페이지별 내용 해시와 바뀐 시각을 저장해, 내용이 바뀐 페이지만 lastmod가 바뀝니다.
- RSS를 못 읽은 날은 기존 페이지를 그대로 둡니다.
