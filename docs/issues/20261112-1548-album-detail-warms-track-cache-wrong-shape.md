---
id: 20261112-1548-album-detail-warms-track-cache-wrong-shape
title: 앨범 상세가 `track` 배치 캐시에 스키마가 다른 payload 를 덮어쓴다
status: done
priority: medium
created: 2026-11-12
external:
---

## 맥락

`backend/routers/music.py` 의 `get_album_tracks` 라우트는 `_warm_item_cache(db, "track", result["tracks"])` 로
트랙을 배치 캐시에 적는다. 그런데 이 트랙들은 `TrackItem` 모양(`track_number` 있음, `album` 없음)이고,
배치 조회(`/api/music/tracks?ids=`)는 캐시를 `TrackSearchItem`(필수 `album`)으로 검증한다.
검증에 실패하면 미스로 취급하므로:

1. 데우기 효과가 없다 — 앨범 상세를 본 직후의 배치 조회도 iTunes 를 부른다.
2. **이미 있던 올바른 `TrackSearchItem` 캐시를 upsert 로 덮어써** 미스로 만든다. 배치 조회가 다시 받아와 고치고,
   상세를 열면 또 덮인다(스스로 낫지만 핑퐁).

이슈 20261027-0008(라우터 테스트)을 하다가 `tests/fake_itunes.py` 대역으로 확인했다 — 배치 조회로 캐시를 채운 뒤
앨범 상세를 열면, 다음 `/api/music/tracks?ids=` 가 `/lookup?country=KR` 을 다시 1회 부른다.

## 결정 (2026-12-17, 메인 세션 권고 → 사용자 진행 지시)

**데우기를 없앤다**(`get_album_tracks` 라우트의 `_warm_item_cache(db, "track", ...)` 한 줄).
- 상세의 트랙(`TrackItem`)엔 `album` 이 없어 `TrackSearchItem` 으로 맞추려면 상세 응답의 `album` 으로 재조립하는
  코드가 생긴다. 얻는 것은 "상세를 본 뒤 같은 곡을 배치 조회할 때 왕복 1회"뿐이다.
- KR 판 앨범은 트랙을 **그 밖 판에서 빌려 오므로**(이슈 1455 A-1) 곡의 `collectionId` 가 상세 `album.id` 와
  다르다. 재조립하면 곡이 실제와 다른 앨범을 가리키게 된다 — 맞춰 적는 쪽이 오히려 위험하다.
- 다른 데우기(`album`·검색 결과의 `track`)는 모양이 맞으면 그대로 둔다. 각 호출부가 넘기는 모양이
  배치 조회의 검증 모델과 같은지 함께 확인한다.

## 완료 조건

- [x] 상세 트랙을 `TrackSearchItem` 모양(앨범 정보 포함)으로 바꿔 적거나, 이 데우기를 없앤다 — 어느 쪽인지 결정
  → **없앴다**(`get_album_tracks` 라우트의 `_warm_item_cache(db, "track", ...)` 제거). 나머지 호출부 3곳
  (`get_artist_albums`→`album`/`AlbumSummary`, `get_artist_top_tracks`→`track`/`TrackSearchItem`,
  `_localized_search_items` 미해결분→검색 결과 = 각 배치 모델)은 넘기는 모양이 배치 조회 검증 모델과 같아 그대로 뒀다.
- [x] "앨범 상세 → 배치 조회가 iTunes 0회" 테스트를 `tests/test_music_router.py` 에 추가
  → `test_album_detail_does_not_clobber_track_batch_cache`: 배치 조회로 캐시를 채운 뒤 앨범 상세를 열고,
  다음 배치 조회가 iTunes 0회·같은 응답인지 본다. 데우기를 없앴으므로 "상세만 보고 처음 배치 조회"는
  여전히 iTunes 를 1회 부른다(의도된 동작) — 시험하는 것은 '덮어쓰지 않음'이다.

## 로그

- 2026-11-12: 이슈 20261027-0008 작업 중 발견, later 로 기록
- 2026-12-17: todo/medium 으로 승격, 결정(데우기 제거) 기록
- 2026-12-17: doing — 서브에이전트 착수(issue/20261112-1548-album-detail-warms-track-cache-wrong-shape)
- 2026-12-17: done — 데우기 제거 + 라우터 테스트 추가. 수정 전 코드에서 새 테스트가 `/lookup?country=KR` 1회로 실패, 수정 후 통과를 DB 대역(메모리 캐시)으로 확인. 실 PostgreSQL 실행은 CI 몫
