# 윤평가사의 인사이트 글 모음 (구글 노출용)

네이버 블로그(poggle1124)의 RSS를 하루 두 번 읽어 글 목록 페이지(`docs/index.html`)와 사이트맵(`docs/sitemap.xml`)을 자동으로 갱신합니다.
구글은 이 페이지의 링크를 따라 네이버 글을 찾아갑니다.

- 자동 실행: `.github/workflows/update.yml` (매일 09시·21시, Actions 탭에서 수동 실행도 가능)
- 글 요약을 직접 쓰고 싶으면 `data/summaries.json`에 `"글번호": "요약"`을 추가합니다. 없으면 RSS 첫 문단을 씁니다.
- 구글 소유권 확인 코드는 `data/site.json`의 `google_site_verification`에 넣습니다.
- RSS를 못 읽은 날은 기존 페이지를 그대로 둡니다.
