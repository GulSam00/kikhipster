---
id: 20261113-1630-i18n-localized-music-names
title: 앨범·곡 이름을 사용자 언어로 (ko→KR, ja→JP, en→US lookup)
status: done
priority: medium
summary: 이름을 받아 오는 lookup 스토어를 locale 별로 바꾸고(ja=JP, en=US), 캐시 키에 locale 을 넣는다. 검색 스토어는 US 그대로
created: 2026-11-13
external:
---

## 맥락

상위 이슈 `20261113-0641-i18n-en-ja-zh-support` 의 ② 층. 전제: `20261113-1630-i18n-ui-strings-next-intl` 이 locale(`ko|en|ja`)을 백엔드로 보낸다.

지금 구조(`backend/services/music_api.py`): **검색은 US 스토어, 이름은 KR lookup 으로 갈아끼운다**(`_localized_search_items`,
`_lookup_chunked` 의 `LOOKUP_COUNTRY = "KR"` → 못 찾은 것만 country 생략 재조회). 2026-11-13 실측으로
이름 현지화는 **스토어 단위**임이 확인됐다 — 宇多田 앨범의 artistName 이 US `Hikaru Utada` / JP `宇多田ヒカル`.
그래서 `LOOKUP_COUNTRY` 를 locale 에 따라 KR/JP/US 로 고르면 같은 구조가 그대로 확장된다. `lang=ja_jp` 는 효과 없음.

**검색 스토어는 바꾸지 않는다.** 일본어 검색어(`宇多田ヒカル`)는 US 에서도 10건이 찾힌다. 검색 스토어를 넓히면
스토어 전용 ID 문제(CLAUDE.md, TW 사례)를 끌고 들어오므로 이 이슈 범위 밖이다.

## 착수 전 보강 (2026-12-17, 메인 세션)

- **locale 은 이미 들어온다.** PR 10(`i18n-ui-strings-next-intl`) 이후 프론트 `frontend/lib/api/client.ts` 가
  `/api/music/*` 요청마다 `?locale=ko|en|ja` 를 붙인다. 백엔드는 아직 이 값을 읽지 않는다. 알 수 없는 값·없음은 `ko` 로 본다
  (프론트 `lib/domain/locale.ts` 의 `DEFAULT_LOCALE` 과 같게).
- **기존 `market` 파라미터(기본 `KR`)와 헷갈리지 말 것.** `market` 은 `_detail_with_cache` 키(`{id}:{market}`)와 서비스의
  ② 단계 스토어에 쓰인다. 이름 스토어는 locale 로 정하고, `market` 의 의미를 바꿀지 둘을 합칠지는 코드를 보고 결정해 로그에 남긴다.
- **12-13 이후 바뀐 것** (이슈 1455): 앨범 상세 0곡 결과는 `album_tracks_empty`(TTL 1시간)에 따로 저장된다 —
  이 타입의 키에도 locale 을 넣어야 한다. 아티스트 목록 폴백(A-2)은 제거됐다.
- **이슈 1548 이 먼저 들어간 브랜치 위에서 시작한다** — 앨범 상세는 더 이상 `track` 배치 캐시를 데우지 않는다.
- 배치 캐시(`album`·`track` 의 `get_cached`/`put_cached`)도 이름이 들어 있으므로 locale 이 키에 필요하다. 키 형식을
  어떻게 바꾸든 **tombstone(NULL payload)** 의 의미가 locale 별로 달라지는지(KR 에 없지만 JP 에 있는 ID) 확인한다.
- 이 컨테이너엔 Docker 가 없다 — 실 PostgreSQL 테스트는 PR CI 에서만 돈다.

## 완료 조건

- [x] locale → lookup 스토어 매핑(ko=KR, ja=JP, en=US)을 한 곳에 정의. `LOOKUP_COUNTRY` 고정값 제거
- [x] **폴백 유지**: 그 스토어에 없는 앨범은 country 생략으로 재조회(KR 에 없는 서양 앨범, JP 에 없는 KR 전용 앨범 둘 다).
      이 폴백을 빠뜨리면 저장된 탑스터 커버가 조용히 사라진다 — `tests/test_music_storefront.py` 의 폴백 테스트를 locale 별로 확장
- [x] `get_album_tracks` 의 `_localize_names` 도 locale 스토어로(`preview_url` 은 덮지 않는다 — 기존 규칙)
- [x] **`music_cache` 키에 locale 포함** — 지금 키(`{id}:{market}` 등)에 locale 이 없으면 일본어 이름이 한국어 사용자에게 섞인다.
      기존 행 처리(키 형식이 바뀌면 옛 행은 자연 미스 → 30일 TTL 로 소멸하는지) 판단을 로그에 기록
- [x] 실측 표본 추가: JP lookup 에서 한국 앨범·곡 이름이 어떻게 오는지(원어 유지인지), KR 전용 앨범이 JP 에 없을 때 폴백이 실제로 채우는지
- [x] 백엔드 테스트(실제 iTunes 호출 금지, `fake_itunes.py` 대역)

## 로그

- 2026-11-13: 상위 이슈에서 분할
- 2026-12-17: 착수 전 보강(locale 유입 경로, market 과의 관계, album_tracks_empty, 1548 위에서 시작)
- 2026-12-17: 착수(서브에이전트, 브랜치 `issue/20261113-1630-i18n-localized-music-names`). status: doing
- 2026-12-17: 실측(iTunes 24회, 3.6초 간격, 403 0회). 같은 ID 묶음(album + track 4~5개)을 스토어별 lookup:

  | 대상 | KR | JP | US | country 생략 |
  |------|----|----|----|--------------|
  | IU Palette 1229073300 (5건) | 5건, 아이유 / `이 지금`·`이런 엔딩` | 5건, **IU / Dlwlrma·Ending Scene**(US 와 동일) | 5건, IU / Dlwlrma | US 와 동일 |
  | BTS LOVE YOURSELF 承 'Her' 1596529064 (6건) | 6건, 방탄소년단 / `보조개` | **0건** | 6건, BTS / Dimple | US 와 동일 |
  | 宇多田 First Love 1440763349 (5건) | 5건, 우타다 히카루 | 5건, **宇多田ヒカル**, 곡 `Movin’ on without you` | 5건, Hikaru Utada | US 와 동일 |
  | YOASOBI THE BOOK 1542182291 (5건) | 5건, `アンコール`·`ハルジオン` | 5건, 같음 | (①) `Encore`·`Harujion` 로마자 | — |
  | aespa Armageddon KR 판 1745285216 | **1건** | **0건** | **0건** | **0건** |

  결론: (1) JP 는 한국 앨범·곡을 한국어로 주지 않는다 — US 와 같은 영문. (2) JP 에 통째로 없는 한국 앨범이 있다(BTS Her) → 생략 폴백이 영문으로 채운다.
  (3) **KR 판 ID 는 KR 에서만 찾힌다 — 생략 폴백으로는 못 채운다.** 그래서 ja·en 사슬 끝에 KR 을 붙였다(안 붙이면 아티스트 페이지에서 고른 KR 판 앨범의 탑스터 커버가 일본어·영어 사용자에게만 빈다).
  (4) US 와 생략은 4건 전부 결과·이름이 같았다 → en 은 생략 단계를 건너뛴다. (5) 앨범 제목은 어느 스토어도 안 바꿨다(기존 관측과 같음).
- 2026-12-17: 구현과 결정.
  - **매핑 한 곳**: `services/music_api.py` 의 `LOCALE_LOOKUP_COUNTRY`(ko=KR, ja=JP, en=US)·`normalize_locale`(모르는 값·없음 → ko)·`lookup_chain`.
    `LOOKUP_COUNTRY` 고정값 제거. 사슬: ko → KR, 생략(이 이슈 전과 같음) / ja → JP, 생략, KR / en → US, KR. 각 단계는 앞에서 못 찾은 ID 만 묻는다.
    ja 에서 생략(영문)을 KR 보다 앞에 둔 이유: 일본어 사용자에게 KR 표기(`우타다 히카루`)보다 영문이 낫다.
  - **`market` 과 `locale` 은 합치지 않았다.** `market` 은 카탈로그 스토어(검색·아티스트 앨범/곡 목록·앨범 상세 ② 단계), `locale` 은 이름 스토어.
    ② 를 locale(JP)로 보내면 KR 판 앨범이 일본어 사용자에게 404 가 된다(실측 (3)). 라우터는 `?locale=` 을 `_request_locale` 의존성으로 읽는다.
  - **`_localize_names`**: locale 스토어로 lookup(preview_url·track_number·duration 은 그대로). en 은 호출하지 않는다 — ①·③ 이 이미 US 표기이고 US lookup 은 생략과 같았다(실측 (4)).
  - **캐시 키**: 배치 `album`·`track` 은 `item_id = "{id}:{locale}"`(`music_cache.scoped_key`, `get_cached`/`put_cached` 의 `scope` 인자),
    `album_tracks`·`album_tracks_empty` 는 `"{id}:{market}:{locale}"`. locale 을 item_type 이 아니라 item_id 에 붙인 이유: TTL 표·purge 가 item_type 으로 갈려서
    `album_tracks_empty:ja` 같은 타입은 기본 30일을 받는다. `artist_albums`·`artist_top_tracks`·`artist_detail` 키는 그대로 — 목록 payload 는 market 스토어 표기 그대로 두고,
    응답 직전에 `_localized_listing_items` 가 locale 배치 캐시로 이름을 맞춘다(market 스토어 = locale 스토어인 기본 ko 는 추가 호출 0, ja·en 은 배치 lookup 1~3회 후 30일 캐시).
  - **tombstone 은 locale 별**이다. '없음'은 그 locale 사슬 전체가 못 찾았다는 뜻이라 사슬이 다르면 결과가 다를 수 있다 — 키를 나눠 서로 영향이 없다.
    KR 판 ID 는 세 사슬 모두 KR 까지 가므로 어느 locale 에서도 tombstone 이 되지 않는다.
  - **기존 행**: locale 없는 옛 키(`{id}`, `{id}:{market}`)는 새 키에 안 걸려 자연 미스 → 다음 요청에서 새 키로 다시 채워진다. 옛 행은 purge 가 item_type 별 TTL
    (payload 30일 / 0곡 1시간 / tombstone 1일)로 지운다. DB 를 손으로 지울 필요는 없다. 배포 직후 한 번은 저장된 탑스터 커버 조회가 iTunes 로 간다(150개당 1~2회).
- 2026-12-17: 테스트(DB 없는 환경). `tests/test_music_storefront.py`·`test_music_helpers.py` 72 passed(locale 테스트 20건 추가 — 수정 전 코드에서 20건 전부 실패 확인, 대부분 `locale` 인자 부재).
  `tests/test_music_router.py` 를 메모리 캐시 대역으로 돌려 20건 중 16 passed — 실패 4건은 `SessionLocal`·`artist_names` 가 실제 DB 를 쓰는 테스트로 수정 전 코드에서도 같은 이유로 실패한다.
  새 라우터 테스트 7건 중 4건(locale 별 캐시·검색·상세·아티스트 앨범 ja)은 수정 전 코드에서 실패 확인. 실 PostgreSQL 테스트는 PR CI 에서만 돈다 — 그 확인 전이라 status 는 doing 으로 둔다.
- 2026-12-17: PR CI(Postgres 16, Python 3.9)에서 전체 pytest 145 passed — scoped_key 의 IN 조회·upsert, album_tracks 키 테스트 포함 실 DB 검증 완료, done
