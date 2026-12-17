"""`/api/music/*` 라우터 — 진짜 서비스 + DB 캐시, iTunes 만 대역(`fake_itunes` 픽스처).

라우터에서 지킬 것:
- 저장된 탑스터의 커버(`/albums?ids=`)는 KR 에 없는 앨범도 채운다.
- 캐시에 맞으면 iTunes 를 **0회** 부른다 — '없음'(tombstone)도 마찬가지.
- 검색은 US 로 나가고, 이름은 KR lookup 으로 바꿔 돌려준다. 두 번째 검색부터 lookup 은 캐시가 받는다.
- 앨범 상세의 트랙 0개 결과는 `album_tracks_empty` 에 1시간만 캐시한다. 예전에 30일짜리
  `album_tracks` 로 저장된 0곡 행은 무시하고 다시 시도한다.
- 앨범 상세는 `track` 배치 캐시에 적지 않는다 — 모양(`TrackItem`)이 달라 올바른 캐시를 덮는다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fake_itunes import KR, US, album, artist, track

IU_ALBUM = "1500000001"
BEATLES = "1441164426"  # KR 스토어에 없는 앨범
SPRING_DAY = "900001"


def _seed(fake) -> None:
    fake.add(album(IU_ALBUM, "Love poem", "아이유"), KR)
    fake.add(album(IU_ALBUM, "Love poem", "IU"), US)
    fake.add(album(BEATLES, "Abbey Road", "The Beatles"), US)
    fake.add(track(SPRING_DAY, "봄날", "방탄소년단", IU_ALBUM), KR)
    fake.add(track(SPRING_DAY, "Spring Day", "BTS", IU_ALBUM), US)


# ── KR 에 없는 앨범 폴백 ─────────────────────────────────────────────────────


def test_saved_topster_covers_include_album_missing_in_kr(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)

    resp = client.get("/api/music/albums", params={"ids": f"{IU_ALBUM},{BEATLES}"})

    assert resp.status_code == 200
    body = resp.json()
    assert [a["id"] for a in body] == [IU_ALBUM, BEATLES]
    assert body[0]["artist_name"] == "아이유"
    assert body[1]["title"] == "Abbey Road" and body[1]["cover_url"]
    assert [c.get("country") for c in fake.calls("/lookup")] == ["KR", None]


# ── 캐시 적중 시 iTunes 0회 ──────────────────────────────────────────────────


def test_album_batch_cache_hit_makes_zero_itunes_calls(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)
    ids = {"ids": f"{IU_ALBUM},{BEATLES},1999999999"}  # 마지막은 어디에도 없는 ID

    first = client.get("/api/music/albums", params=ids).json()
    assert len(fake.requests) > 0
    fake.reset_calls()

    second = client.get("/api/music/albums", params=ids).json()

    assert second == first and [a["id"] for a in second] == [IU_ALBUM, BEATLES]
    assert fake.requests == []  # '없음'으로 확인된 ID 도 다시 묻지 않는다


def test_track_batch_cache_hit_makes_zero_itunes_calls(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)

    first = client.get("/api/music/tracks", params={"ids": SPRING_DAY}).json()
    assert first[0]["name"] == "봄날"
    fake.reset_calls()

    assert client.get("/api/music/tracks", params={"ids": SPRING_DAY}).json() == first
    assert fake.requests == []


def test_album_detail_cache_hit_makes_zero_itunes_calls(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)
    fake.album_songs[IU_ALBUM] = [track(SPRING_DAY, "Spring Day", "BTS", IU_ALBUM)]

    first = client.get(f"/api/music/albums/{IU_ALBUM}/tracks")
    assert first.status_code == 200
    assert first.json()["tracks"][0]["name"] == "봄날"
    fake.reset_calls()

    second = client.get(f"/api/music/albums/{IU_ALBUM}/tracks")
    assert second.json() == first.json()
    assert fake.requests == []


def test_album_detail_does_not_clobber_track_batch_cache(fake_itunes):
    """앨범 상세는 `track` 배치 캐시에 적지 않는다(이슈 20261112-1548).

    상세의 트랙은 `TrackItem`(`album` 없음)이라 배치 조회의 `TrackSearchItem` 검증을 못 넘는다.
    예전엔 그걸 upsert 로 덮어 써서, 배치 조회로 채워 둔 올바른 캐시가 미스가 됐다.
    """
    fake, client = fake_itunes
    _seed(fake)
    fake.album_songs[IU_ALBUM] = [track(SPRING_DAY, "Spring Day", "BTS", IU_ALBUM)]

    first = client.get("/api/music/tracks", params={"ids": SPRING_DAY}).json()
    assert first[0]["album"]["id"] == IU_ALBUM

    detail = client.get(f"/api/music/albums/{IU_ALBUM}/tracks")
    assert detail.status_code == 200 and detail.json()["tracks"][0]["id"] == SPRING_DAY
    fake.reset_calls()

    # 앨범 상세 → 배치 조회: iTunes 0회, 응답도 그대로.
    assert client.get("/api/music/tracks", params={"ids": SPRING_DAY}).json() == first
    assert fake.requests == []


KR_ONLY = "1745285216"  # KR 판 ID — ② 에서만 collection 이 잡히고 트랙은 어디서도 안 온다
SIBLING = "1773694541"  # 같은 앨범의 그 밖 판
AESPA = "1540251304"


def _seed_kr_only(fake, with_sibling: bool) -> None:
    name = "Armageddon - The 1st Album"
    fake.add(album(KR_ONLY, name, "aespa", track_count=1, artist_id=AESPA), KR)
    fake.add(artist(AESPA, "aespa"), US)
    if with_sibling:
        fake.add(album(SIBLING, name, "aespa", track_count=1, artist_id=AESPA), US)
        songs = [
            track("1773694600", "Supernova", "aespa", SIBLING, artist_id=AESPA,
                  collection_name=name, track_count=1),
        ]
        fake.album_songs[SIBLING] = songs
        fake.search_results = {"song": songs}  # ③ US 검색이 그 밖 판 곡을 돌려준다 (A-1)


def _cache_rows(item_type: str) -> list:
    from database import SessionLocal
    from models.music_cache import MusicCache

    with SessionLocal() as db:
        return db.query(MusicCache).filter(MusicCache.item_type == item_type).all()


def _age_cache(item_type: str, by: timedelta) -> None:
    from database import SessionLocal
    from models.music_cache import MusicCache

    with SessionLocal() as db:
        db.query(MusicCache).filter(MusicCache.item_type == item_type).update(
            {MusicCache.fetched_at: datetime.utcnow() - by}
        )
        db.commit()


def test_album_detail_with_zero_tracks_is_cached_for_one_hour(fake_itunes):
    fake, client = fake_itunes
    _seed_kr_only(fake, with_sibling=False)

    first = client.get(f"/api/music/albums/{KR_ONLY}/tracks")
    assert first.status_code == 200 and first.json()["tracks"] == []
    # 30일짜리 album_tracks 가 아니라 짧은 타입에 들어간다.
    assert [r.item_id for r in _cache_rows("album_tracks_empty")] == [f"{KR_ONLY}:KR"]
    assert _cache_rows("album_tracks") == []
    fake.reset_calls()

    # 1시간 안: iTunes 0회
    assert client.get(f"/api/music/albums/{KR_ONLY}/tracks").json() == first.json()
    assert fake.requests == []

    # 1시간이 지나면 다시 묻는다
    _age_cache("album_tracks_empty", timedelta(hours=1, minutes=1))
    assert client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()["tracks"] == []
    assert len(fake.requests) > 0


def test_album_detail_retry_after_empty_stores_tracks_under_long_type(fake_itunes):
    """0곡이 만료된 뒤 곡이 찾히면 30일짜리 album_tracks 에 들어간다."""
    fake, client = fake_itunes
    _seed_kr_only(fake, with_sibling=False)
    assert client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()["tracks"] == []

    _age_cache("album_tracks_empty", timedelta(hours=2))
    _seed_kr_only(fake, with_sibling=True)
    second = client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()
    assert [t["name"] for t in second["tracks"]] == ["Supernova"]
    assert [r.item_id for r in _cache_rows("album_tracks")] == [f"{KR_ONLY}:KR"]


def test_legacy_zero_track_row_under_album_tracks_is_ignored(fake_itunes):
    """이 규칙 전에 30일짜리로 저장된 0곡 행은 DB 를 지우지 않아도 다시 시도된다."""
    from database import SessionLocal
    from models.music_cache import MusicCache

    fake, client = fake_itunes
    _seed_kr_only(fake, with_sibling=False)
    assert client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()["tracks"] == []
    # 실제 0곡 응답을 예전 방식(album_tracks, 방금 저장)으로 옮겨 놓는다.
    with SessionLocal() as db:
        db.query(MusicCache).filter(MusicCache.item_type == "album_tracks_empty").update(
            {MusicCache.item_type: "album_tracks"}
        )
        db.commit()

    _seed_kr_only(fake, with_sibling=True)
    fake.reset_calls()
    body = client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()
    assert [t["name"] for t in body["tracks"]] == ["Supernova"]
    assert len(fake.requests) > 0


def test_album_detail_borrowed_from_sibling_is_cached_under_kr_id(fake_itunes):
    fake, client = fake_itunes
    _seed_kr_only(fake, with_sibling=True)

    first = client.get(f"/api/music/albums/{KR_ONLY}/tracks").json()
    assert first["album"]["id"] == KR_ONLY
    assert [t["name"] for t in first["tracks"]] == ["Supernova"]
    fake.reset_calls()

    assert client.get(f"/api/music/albums/{KR_ONLY}/tracks").json() == first
    assert fake.requests == []


# ── 검색은 US, 이름은 KR lookup ──────────────────────────────────────────────


def test_album_search_goes_to_us_and_names_come_from_kr_lookup(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)
    fake.search_results["album"] = [album(IU_ALBUM, "Love poem", "IU")]

    resp = client.get("/api/music/search/albums", params={"q": "아이유"})  # market 기본값 KR

    assert resp.status_code == 200
    assert [a["artist_name"] for a in resp.json()["items"]] == ["아이유"]
    (search,) = fake.calls("/search")
    assert search["country"] == "US" and search["entity"] == "album"
    (lookup,) = fake.calls("/lookup")
    assert lookup["country"] == "KR" and lookup["id"] == IU_ALBUM

    # 두 번째 검색부터 이름 lookup 은 DB 캐시가 받는다.
    fake.reset_calls()
    client.get("/api/music/search/albums", params={"q": "아이유"})
    assert [c["path"] for c in fake.calls()] == ["/search"]


def test_track_search_goes_to_us_and_names_come_from_kr_lookup(fake_itunes):
    fake, client = fake_itunes
    _seed(fake)
    fake.search_results["song"] = [track(SPRING_DAY, "Spring Day", "BTS", IU_ALBUM)]

    resp = client.get("/api/music/search/tracks", params={"q": "spring day"})

    item = resp.json()["items"][0]
    assert (item["name"], item["artists"]) == ("봄날", ["방탄소년단"])
    assert fake.calls("/search")[0]["country"] == "US"
    assert fake.calls("/lookup")[0]["country"] == "KR"


def test_artist_search_goes_to_us_storefront(fake_itunes):
    fake, client = fake_itunes
    fake.search_results["musicArtist"] = [
        {"wrapperType": "artist", "artistId": 3296287, "artistName": "IU"}
    ]

    resp = client.get("/api/music/search/artists", params={"q": "아이유"})

    assert resp.json()["items"][0]["id"] == "3296287"
    assert fake.calls("/search")[0]["country"] == "US"


def test_search_item_unresolved_by_lookup_is_kept_and_cached(fake_itunes):
    """검색은 주는데 lookup 은 KR·US 어디서도 못 푸는 앨범 — 버리지 않고, tombstone 도 덮는다."""
    fake, client = fake_itunes
    ghost = "1508421225"
    fake.search_results["album"] = [album(ghost, "Ghost", "Someone")]

    resp = client.get("/api/music/search/albums", params={"q": "ghost"})
    assert [a["id"] for a in resp.json()["items"]] == [ghost]

    fake.reset_calls()
    cover = client.get("/api/music/albums", params={"ids": ghost}).json()
    assert [a["id"] for a in cover] == [ghost]  # 하루짜리 '없음'으로 남지 않았다
    assert fake.requests == []
