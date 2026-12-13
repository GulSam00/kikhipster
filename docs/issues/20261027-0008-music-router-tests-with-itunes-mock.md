---
id: 20261027-0008-music-router-tests-with-itunes-mock
title: `/api/music/*` 라우터 테스트 (iTunes 목, KR→폴백 로직)
status: done
priority: medium
created: 2026-10-27
external:
---

## 맥락

TASKS.md T3 '테스트 공백'. 백엔드 테스트는 auth·topster·tournament·comment·like·설정·iTunes 순수 함수와
아티스트 한국어 이름까지 덮지만 `/api/music/*` 라우터는 비어 있다.
가장 위험한 곳은 `_lookup_chunked` 의 KR 먼저 → 못 찾은 것만 country 없이 재조회하는 폴백이다.
이게 깨지면 저장된 탑스터의 커버가 조용히 사라진다(CLAUDE.md 참조).
`tests/test_artist_names.py` 의 `FakeService` + `httpx.MockTransport` 방식을 참고할 수 있다.

## 완료 조건

- [x] iTunes 응답을 목으로 대체하는 픽스처 작성
- [x] KR 응답에 없는 앨범이 country 없는 재조회로 채워지는 테스트
- [x] 캐시 적중 시 iTunes 호출이 0회인 테스트
- [x] 검색은 US 스토어프론트로 나가고 lookup 은 KR 로 나가는 테스트

## 로그

- 2026-10-27: TASKS.md T3 에서 옮겨 적음
- 2026-11-12: 착수
- 2026-11-12: 테스트 21개 작성(test_music_storefront 13·test_music_router 8), 변이 9종 전부 검출. 실 PostgreSQL 미실행(컨테이너에 Docker 데몬 없음) — 전체 pytest 통과 확인 후 done
- 2026-12-13: PR CI(Postgres 16, Python 3.9.25)에서 전체 pytest 117 passed — 실 PostgreSQL 검증 완료, done
