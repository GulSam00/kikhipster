---
id: 20261113-1630-i18n-artist-names-ja-en
title: 아티스트 이름 현지화를 일본어·영어로 확장 (Wikidata)
status: todo
priority: medium
summary: 한국어 전용인 artist_names(Wikidata)를 locale 별 이름으로 넓힌다. iTunes 는 어느 스토어도 아티스트 이름을 현지화하지 않는다
created: 2026-11-13
external:
---

## 맥락

상위 이슈 `20261113-0641-i18n-en-ja-zh-support` 의 ② 층 중 아티스트 부분. 앨범·곡 이름과 따로 둔 이유:
2026-11-13 실측에서 **아티스트 lookup 은 US·JP·TW·HK·CN·KR 전부 원어 그대로**(`BTS`, `IU`, `Taylor Swift`)였다.
스토어를 바꿔도 안 되므로, 한국어 이름을 Wikidata(P2850 = Apple Music 아티스트 ID, `backend/services/artist_names.py`)에서
가져오는 지금 방식을 언어 축으로 넓혀야 한다.

- 영어(`en`): iTunes 원어 이름을 그대로 쓰면 된다 — 대부분 이미 영문/원어. 추가 조회 불필요할 가능성이 높다.
- 일본어(`ja`): Wikidata `ja` 라벨. 표본으로 적중률을 먼저 잰다(한국어는 일반 검색어 표본에서 약 41% — `_workspace/spike_ko_names_README.md`).

`artist_names` 테이블이 한국어 한 칸이면 스키마 변경(언어 컬럼 또는 언어별 행)이 필요하다 — 착수 시 모델부터 확인.

## 착수 전 보강 (2026-12-17, 메인 세션)

- **locale 은 이미 들어온다.** `backend/routers/music.py` 의 `_request_locale` 의존성이 `?locale=ko|en|ja` 를 읽는다
  (PR 12, 이슈 `i18n-localized-music-names`). 매핑·정규화는 `services/music_api.py` 의 `LOCALE_LOOKUP_COUNTRY`·`normalize_locale`.
- **지금 한국어 이름을 찾는 경로는 두 갈래다**(`services/artist_names.py` `resolve_ko_name`): Wikidata(P2850) → 없으면
  KR 스토어 앨범의 `artistName`(`source: itunes_album`, `get_artist_album_artist_names`). **ja 도 같은 두 갈래가 통할 가능성이 크다** —
  2026-12-17 실측에서 宇多田 앨범의 JP lookup `artistName` 이 `宇多田ヒカル`(US `Hikaru Utada`, KR `우타다 히카루`)였다.
  실측 표본에 "Wikidata ja 라벨" 과 "JP 앨범 artistName" 을 둘 다 넣어 비교한다. 단 JP 앨범 artistName 은 한국 아티스트에겐
  영문(`IU`)이라 '현지 이름' 이 아니다 — 원어와 같으면 이름 없음으로 본다(한국어 경로의 판정 규칙을 확인해 맞춘다).
- **API 계약이 바뀐다.** 지금 `ArtistSummary.name_ko`(`backend/schemas/music.py`) ↔ `frontend/types/music.ts` `name_ko`,
  화면은 `frontend/app/artists/[id]/page.tsx`, `frontend/components/music/ArtistCard.tsx` 가 `name_ko ?? name` 으로 쓴다.
  필드를 locale 중립 이름(예: `name_local`)으로 바꿀지, `name_ko` 를 locale 이름 칸으로 의미만 넓힐지 결정해 로그에 근거를 남긴다.
  바꾸면 프론트·백엔드를 같은 브랜치에서 함께 고치고 Pydantic ↔ TS 필드명·nullable 을 대조한다.
- **en 은 조회하지 않는다**(iTunes 이름이 이미 원어/영문). en 에서 현지 이름 칸은 비워 원어만 보이게.
- **`artist_detail` 은 `music_cache` 에도 있다**(키 `artistId`). 현지 이름이 그 payload 에 섞여 저장되는지, 아니면 응답 직전에
  `artist_names` 에서 붙이는지 확인한다 — 섞여 있으면 locale 이 키에 필요하다.
- **마이그레이션:** 기존 한국어 행을 잃지 않게 데이터 이전을 포함한다(DROP 후 재생성 금지). `alembic.ini` 는 ASCII 유지. downgrade 도 쓴다.
- 이 컨테이너엔 Docker 가 없다 — alembic 업그레이드와 실 PostgreSQL 테스트는 PR CI 에서만 돈다.

## 완료 조건

- [ ] Wikidata `ja` 라벨 적중률 실측(K-POP·J-POP·서양 아티스트 섞은 표본)과 결과 기록
- [ ] `artist_names` 를 언어별로 저장하도록 모델·마이그레이션(alembic) 변경 — 관계에 `cascade="all, delete-orphan", passive_deletes=True`(CLAUDE.md)
- [ ] 아티스트 상세·검색 카드가 locale 에 맞는 이름(없으면 원어)을 보인다. 레이아웃 규칙은 기존 한국어(현지 이름 제목 + 원어 부제)와 같게
- [ ] 백엔드 테스트(`test_artist_names.py` 확장, 외부 호출은 MockTransport)

## 로그

- 2026-11-13: 상위 이슈에서 분할. 앨범·곡 이름 이슈(`20261113-1630-i18n-localized-music-names`)에 의존하지 않지만 locale 전달 통로는 UI 이슈에 의존
- 2026-12-17: medium 으로 승격, 착수 전 보강(locale 유입, 두 갈래 경로, API 계약, artist_detail 캐시, 마이그레이션)
