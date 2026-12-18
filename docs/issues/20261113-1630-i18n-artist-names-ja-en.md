---
id: 20261113-1630-i18n-artist-names-ja-en
title: 아티스트 이름 현지화를 일본어·영어로 확장 (Wikidata)
status: done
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

- [x] Wikidata `ja` 라벨 적중률 실측(K-POP·J-POP·서양 아티스트 섞은 표본)과 결과 기록
- [x] `artist_names` 를 언어별로 저장하도록 모델·마이그레이션(alembic) 변경 — 관계에 `cascade="all, delete-orphan", passive_deletes=True`(CLAUDE.md)
- [x] 아티스트 상세·검색 카드가 locale 에 맞는 이름(없으면 원어)을 보인다. 레이아웃 규칙은 기존 한국어(현지 이름 제목 + 원어 부제)와 같게
- [x] 백엔드 테스트(`test_artist_names.py` 확장, 외부 호출은 MockTransport)

## 로그

- 2026-11-13: 상위 이슈에서 분할. 앨범·곡 이름 이슈(`20261113-1630-i18n-localized-music-names`)에 의존하지 않지만 locale 전달 통로는 UI 이슈에 의존
- 2026-12-17: medium 으로 승격, 착수 전 보강(locale 유입, 두 갈래 경로, API 계약, artist_detail 캐시, 마이그레이션)
- 2026-12-17: 착수(서브에이전트, 브랜치 `issue/20261113-1630-i18n-artist-names-ja-en`). status: doing
- 2026-12-17: 실측. 표본은 기존 스파이크의 iTunes 아티스트 ID 651명(`_workspace/spike_coverage.json`, 검색어 16종 × 상위 50, iTunes 재검색 없이 ID 재사용)
  + 그중 골라 낸 K·J·서양 28팀. Wikidata SPARQL 3회(마침 `1 req/min` 임시 제한 중이라 429 3회 → 70초 대기 후 성공), iTunes 9회(JP `entity=album` 다건 lookup, 3.6초 간격, 403·429 0회).
  판정: Wikidata `ja` 라벨은 **일본 문자(가나·한자)가 있고 iTunes 이름과 다를 때만** 현지 이름. JP 앨범은 일본 문자가 든 **단독 표기**(`&`·`,`·`、`·`×`·`/`·feat 없음) 중 최빈값.

  | 구분 | n | Wikidata 항목 | ja 라벨(일본 문자) | ja 라벨(라틴·같음) | ko 라벨(한글, 참고) |
  |------|---|---------------|--------------------|--------------------|---------------------|
  | 전체 651 | 651 | 296 | **243 (37.3%)** | 37 | 265 (40.7%) |
  | k-pop 50 | 50 | 27 | 3 (6%) | 23 | 20 (40%) |
  | j-pop 50 | 50 | 15 | 8 (16%) | 6 | 12 (24%) |
  | 서양 장르(indie·hip hop·punk·electronic·R&B·metal) | 241 | 181 | 168 (69.7%) | 7 | 167 |

  JP 앨범 artistName(최빈) 이 iTunes 원어와 **다른 비율**: 골라 낸 28팀 14/28(50%), j-pop 50 중 14, k-pop 50 중 5(대부분 `JUNG KOOK`·`ido` 같은 대소문자 차이 — 일본 문자 단독표기로 거르면 2).
  두 경로를 합친 적중(일본 문자 현지 이름): 28팀 15, j-pop 15/50, k-pop 5/50. 둘 다 있을 때 일치 6/7, 불일치 1(`Yumi Arai` — Wikidata 는 지금 이름 `松任谷由実`, 그 iTunes ID 의 JP 앨범은 전부 `荒井由実`).

  | 아티스트(iTunes) | Wikidata ja | JP 앨범 artistName | | 아티스트(iTunes) | Wikidata ja | JP 앨범 artistName |
  |---|---|---|---|---|---|---|
  | IU | IU | IU | | The Beatles | ビートルズ | ビートルズ |
  | BTS | BTS | BTS | | Coldplay | コールドプレイ | コールドプレイ |
  | NewJeans · aespa · YOASOBI · Aimer | (라틴 그대로) | (라틴 그대로) | | Adele | アデル | アデル |
  | BLACKPINK · Stray Kids · SEVENTEEN · TWICE | (라틴) | (라틴) | | Billie Eilish | ビリー・アイリッシュ | ビリー・アイリッシュ |
  | Kenshi Yonezu | 米津玄師 | 米津玄師 | | Ed Sheeran | エド・シーラン | エド・シーラン |
  | Hikaru Utada | 宇多田ヒカル | 宇多田ヒカル | | Queen | クイーン | クイーン |
  | OFFICIAL HIGE DANDISM | Official髭男dism | Official髭男dism | | Daft Punk | ダフト・パンク | ダフト・パンク |
  | Ado | Ado | Ado | | Bruno Mars | ブルーノ・マーズ | ブルーノ・マーズ |
  | Yumi Arai | 松任谷由実 | **荒井由実** | | Arctic Monkeys | アークティック・モンキーズ | **Arctic Monkeys** |
  | Tatsuro Yamashita | 山下達郎 | 山下達郎 | | Miki Matsubara | 松原みき | 松原みき |
  | Eve · Ayase | (항목 없음) | (라틴) | | | | |

  한쪽에만 있던 것: Wikidata 만 — Arctic Monkeys, DAY6 `デイシックス`, TAEMIN `テミン`, JENNIE `ジェニー`, ROSÉ `ロゼ`, J.Y. Park `パク・ジニョン`.
  JP 앨범만 — Switch `スウィッチ`, ATU `あつ`, Tomoko Aran `亜蘭知子`, Uno `ウーノ`, Manuka `間濘`, SOO-MAN LEE `イ・スマン`.
  iTunes 이름이 이미 일본어인 아티스트(`加藤和彦`, `宇崎竜童`)는 두 경로 모두 같은 글자를 준다 → 이름 없음으로 본다.
- 2026-12-17: 설계 결정.
  - **ja 는 JP 앨범 표기 먼저, 없으면 Wikidata `ja`**(ko 와 순서가 반대). 근거: (1) 일치하지 않은 1건에서 앨범 쪽이 그 iTunes ID 에 맞았다(Wikidata 는 사람 항목이라 지금 이름을 준다).
    (2) ja 화면의 앨범 카드 `artist_name` 은 이미 JP lookup 표기라 아티스트 제목과 같은 글자가 된다. (3) JP 스토어는 서양 아티스트까지 현지화해서(KR 스토어와 다르다) 앨범 경로가 ko 처럼 좁은 보완이 아니다.
    ko 경로(Wikidata → KR 순수 한글)는 바꾸지 않았다.
  - **en 은 조회·저장하지 않는다** — `name_local` 은 항상 null, 원어만 보인다.
  - **API 필드 `name_ko` → `name_local`** 로 이름을 바꿨다. 의미만 넓히면 ja 화면에서 `name_ko` 에 일본어가 들어가 읽는 사람을 속인다. 프론트는 같은 브랜치에서 함께 고쳤다.
  - **저장 스키마**: `artist_names` PK 를 `(artist_id, locale)` 로, `name_ko` → `name`. 마이그레이션 `c5a7e2d9f314` 는 기존 행을 지우지 않고 `locale` 을 `'ko'` 로 채운 뒤 컬럼 이름만 바꾼다.
    downgrade 는 `ko` 가 아닌 행을 지우고 되돌린다(옛 스키마에 둘 자리가 없다). 관계가 없는 독립 표라 cascade 대상 아님(FK 없음).
  - **`artist_detail` 캐시와의 관계**: `music_cache` payload 에는 현지 이름이 들어가지 않고(서비스 결과만 저장) 응답 직전에 `artist_names` 에서 붙인다 → 키(`artistId`)에 locale 이 필요 없다. 아티스트 레코드 이름은 스토어와 무관하다(실측).
  - iTunes 이름과 같은 후보는 이름 없음 → 다음 경로로 넘어간다(제목·부제 중복 방지).
- 2026-12-17: (정정) 커밋 484c6fc 메시지의 "JP 앨범 lookup 128명" 은 **109명**(골라 낸 28 + j-pop·k-pop 각 50, 중복 제외)이다.
- 2026-12-17: 프론트 `name_ko` → `name_local`(`types/music.ts`, `ArtistCard`, `app/artists/[id]/page.tsx`). 레이아웃은 그대로(현지 이름 제목 + 원어 부제, 없으면 원어 + 장르).
  Pydantic `ArtistSummary.name_local: str | None = None`(항상 직렬화됨) ↔ TS `name_local: string | null` 대조 완료.
- 2026-12-17: 검증(이 컨테이너, Docker 없음).
  - 백엔드 `test_artist_names.py` 30개: 비DB 23개(순수 함수·해석 순서·en 무조회·실패 전파)는 `--noconftest` 로 통과. 라우트 7개는 메모리 대역(`get_stored`/`save`/캐시를 dict 로 바꾼 임시 플러그인, 커밋 안 함)으로 통과 —
    **실제 SQL(복합 PK `db.get(ArtistName, (id, locale))`, locale 필터)은 PR CI 의 실 PostgreSQL 에서만 검증된다.** 새 테스트는 수정 전 코드에서 import 단계(`clean_ja_label` 없음)로 실패함을 확인.
  - 회귀: `test_music_router`·`test_music_storefront`·`test_music_helpers` 메모리 캐시 대역으로 88 passed / 4 failed — 4건은 수정 전 코드에서도 같은 4건(대역이 DB 를 흉내 못 내는 테스트)이다.
  - 마이그레이션: `alembic heads` = `c5a7e2d9f314` 단일, `--sql` 오프라인으로 upgrade/downgrade SQL 확인(ADD COLUMN locale DEFAULT 'ko' → DROP DEFAULT → RENAME name_ko→name → PK 교체 / 역순). **실 DB upgrade·downgrade 는 미실행.**
  - 프론트: `tsc --noEmit` OK, `eslint .` 0 error(기존 경고 1), `pnpm test` 54 passed, `pnpm build` 성공.
  - status 는 doing 유지 — 실 PostgreSQL(CI) 통과 확인 후 done.
- 2026-12-17: PR CI(Postgres 16, Python 3.9)에서 전체 pytest 163 passed — 빈 DB 에 alembic upgrade head(c5a7e2d9f314 포함) 적용 후 복합 PK·locale 쿼리 검증, done. 기존 행이 있는 DB 의 데이터 이전·downgrade 는 CI 로 돌지 않았다(빈 DB 라서) — 로컬 개발 DB 에서 처음 upgrade 할 때 확인
