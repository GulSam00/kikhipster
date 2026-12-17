"""아티스트 현지 이름(ko·ja) — 순수 함수 + 해석 순서 + 상세/검색 라우트(Wikidata·iTunes 는 가짜로 대체).

해석 규칙의 근거: ko 는 `_workspace/spike_ko_names_README.md`, ja 는 이슈
`20261113-1630-i18n-artist-names-ja-en` 로그의 2026-12-17 실측.
"""
import asyncio
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from services.artist_names import (
    clean_ja_label,
    clean_label,
    pick_hangul_artist_name,
    pick_japanese_artist_name,
    resolve_local_name,
)


@pytest.mark.parametrize(
    "label,expected",
    [
        ("아이유", "아이유"),
        ("딘 (가수)", "딘"),  # 끝의 동음이의 괄호 표기는 뗀다
        ("NewJeans", None),  # 한글이 없는 '한국어 라벨'은 병기할 이름이 아니다
        ("EXO", None),
        ("", None),
        (None, None),
    ],
)
def test_clean_label(label, expected):
    assert clean_label(label) == expected


@pytest.mark.parametrize(
    "label,expected",
    [
        ("ビートルズ", "ビートルズ"),
        ("米津玄師", "米津玄師"),
        ("Official髭男dism", "Official髭男dism"),  # 라틴 문자가 섞여도 일본 문자가 있으면 이름이다
        ("クイーン (バンド)", "クイーン"),
        ("IU", None),  # K-POP 의 ja 라벨은 대개 라틴 표기 그대로 — 현지 이름이 아니다
        ("BTS", None),
        ("아이유", None),  # 한글은 일본 문자가 아니다
        ("", None),
        (None, None),
    ],
)
def test_clean_ja_label(label, expected):
    assert clean_ja_label(label) == expected


def test_pick_hangul_ignores_collaborations_and_foreign():
    names = ["Epik High", "周笔畅 & 에픽하이", "에픽하이", "에픽하이", "혁오 & Sunset Rollercoaster"]
    assert pick_hangul_artist_name(names) == "에픽하이"
    assert pick_hangul_artist_name(["HYUKOH", "Nosaj Thing & 혁오"]) is None
    assert pick_hangul_artist_name([]) is None


def test_pick_japanese_ignores_collaborations_and_latin():
    # 2026-12-17 실측의 JP 앨범 표기 그대로.
    names = ["宇多田ヒカル", "宇多田ヒカル", "米津玄師 & 宇多田ヒカル", "Hikaru Utada"]
    assert pick_japanese_artist_name(names) == "宇多田ヒカル"
    assert pick_japanese_artist_name(["Official髭男dism"]) == "Official髭男dism"
    assert pick_japanese_artist_name(["IU", "IU", "BTS"]) is None
    assert pick_japanese_artist_name(["アンドリュー・アンダーバーグ & Sam Haft"]) is None
    assert pick_japanese_artist_name(["King Gnu × 米津玄師", "A、B"]) is None
    assert pick_japanese_artist_name([]) is None


# ── 해석 순서(resolve_local_name) — DB 없이 돈다 ─────────────────────────


class Recorder:
    """Wikidata 는 MockTransport 로(소켓을 열지 않는다), 앨범 표기는 함수로 흉내 낸다."""

    def __init__(self, labels=None, album_names=None, wikidata_fails=False):
        self.labels = labels or {}  # {lang: label}
        self.album_names = album_names or {}  # {country: [artistName, ...]}
        self.calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "query.wikidata.org", request.url
            query = parse_qs(urlparse(str(request.url)).query)["query"][0]
            lang = query.split("LANG(?label)='")[1][:2]
            self.calls.append(f"wikidata:{lang}")
            if wikidata_fails:
                return httpx.Response(500)
            label = self.labels.get(lang)
            rows = [{"label": {"value": label}}] if label else [{}]
            return httpx.Response(200, json={"results": {"bindings": rows}})

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def album_artist_names(self, artist_id, country):
        self.calls.append(f"albums:{country}")
        return self.album_names.get(country, [])

    def resolve(self, locale, original="X"):
        return asyncio.run(
            resolve_local_name(self.client, "111", locale, original, self.album_artist_names)
        )


def test_ko_prefers_wikidata_then_kr_albums():
    r = Recorder(labels={"ko": "아이유"}, album_names={"KR": ["아이유"]})
    assert r.resolve("ko", "IU") == ("아이유", "wikidata")
    assert r.calls == ["wikidata:ko"]  # 찾았으면 앨범은 묻지 않는다

    r = Recorder(album_names={"KR": ["Epik High", "에픽하이"]})
    assert r.resolve("ko", "Epik High") == ("에픽하이", "itunes_album")
    assert r.calls == ["wikidata:ko", "albums:KR"]


def test_ja_prefers_jp_albums_then_wikidata():
    # Yumi Arai: Wikidata 는 지금 이름(松任谷由実), 그 iTunes ID 의 JP 앨범은 荒井由実 — 앨범 쪽이 맞다.
    r = Recorder(labels={"ja": "松任谷由実"}, album_names={"JP": ["荒井由実", "荒井由実"]})
    assert r.resolve("ja", "Yumi Arai") == ("荒井由実", "itunes_album")
    assert r.calls == ["albums:JP"]

    # Arctic Monkeys: JP 앨범은 라틴 표기 그대로 → Wikidata ja 라벨.
    r = Recorder(labels={"ja": "アークティック・モンキーズ"}, album_names={"JP": ["Arctic Monkeys"]})
    assert r.resolve("ja", "Arctic Monkeys") == ("アークティック・モンキーズ", "wikidata")
    assert r.calls == ["albums:JP", "wikidata:ja"]


def test_ja_kpop_latin_names_are_not_local_names():
    r = Recorder(labels={"ja": "IU", "ko": "아이유"}, album_names={"JP": ["IU"], "KR": ["아이유"]})
    assert r.resolve("ja", "IU") == (None, "none")
    assert "albums:KR" not in r.calls and "wikidata:ko" not in r.calls  # 다른 locale 경로를 섞지 않는다


def test_candidate_equal_to_itunes_name_is_no_name():
    # 원래 일본어 이름인 아티스트(加藤和彦) — 제목·부제가 같은 글자로 두 번 나오지 않게.
    r = Recorder(labels={"ja": "加藤和彦"}, album_names={"JP": ["加藤和彦"]})
    assert r.resolve("ja", "加藤和彦") == (None, "none")


def test_en_never_looks_anything_up():
    r = Recorder(labels={"en": "IU"}, album_names={"US": ["IU"]})
    assert r.resolve("en", "IU") == (None, "none")
    assert r.calls == []


def test_external_failure_raises():
    r = Recorder(wikidata_fails=True)
    with pytest.raises(httpx.HTTPStatusError):
        r.resolve("ko", "IU")


# ── 라우트(실 PostgreSQL) ─────────────────────────────────────────────


class FakeService:
    """music_service 대역. Wikidata 응답은 MockTransport 로, iTunes 쪽은 메서드로 흉내 낸다."""

    def __init__(self, wikidata_labels=None, wikidata_fails=False, album_names=None, name="IU"):
        self.wikidata_calls = 0
        self.album_calls: list[str] = []
        self._album_names = album_names or {}
        self._name = name
        labels = wikidata_labels or {}

        def handler(request: httpx.Request) -> httpx.Response:
            self.wikidata_calls += 1
            if wikidata_fails:
                return httpx.Response(500)
            query = parse_qs(urlparse(str(request.url)).query)["query"][0]
            label = labels.get(query.split("LANG(?label)='")[1][:2])
            rows = [{"label": {"value": label}}] if label else [{}]
            return httpx.Response(200, json={"results": {"bindings": rows}})

        self._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def get_artist_detail(self, artist_id):
        return {"id": artist_id, "name": self._name, "image_url": None, "genres": ["K-Pop"], "popularity": 0}

    async def get_artist_album_artist_names(self, artist_id, country="KR"):
        self.album_calls.append(country)
        return self._album_names.get(country, [])

    async def search_artists(self, q, market="KR", limit=20):
        return {
            "items": [{"id": "111", "name": self._name, "image_url": None, "genres": [], "popularity": 0}],
            "total": 1,
        }


@pytest.fixture()
def use_service(client):
    from main import app

    def _use(service):
        app.state.music_service = service
        return client

    yield _use
    del app.state.music_service


def test_detail_resolves_via_wikidata_and_persists(use_service, db):
    from models.artist_name import ArtistName

    svc = FakeService(wikidata_labels={"ko": "아이유"})
    client = use_service(svc)

    body = client.get("/api/music/artists/111").json()
    assert body["name"] == "IU" and body["name_local"] == "아이유"
    assert "name_ko" not in body

    row = db.get(ArtistName, ("111", "ko"))
    assert row.name == "아이유" and row.source == "wikidata"

    # 두 번째 열기는 저장된 값을 쓴다 — 외부 호출이 늘지 않는다.
    assert client.get("/api/music/artists/111").json()["name_local"] == "아이유"
    assert svc.wikidata_calls == 1


def test_detail_falls_back_to_korean_album_artist_name(use_service, db):
    from models.artist_name import ArtistName

    svc = FakeService(album_names={"KR": ["Epik High", "周笔畅 & 에픽하이", "에픽하이"]}, name="Epik High")
    body = use_service(svc).get("/api/music/artists/111", params={"locale": "ko"}).json()
    assert body["name_local"] == "에픽하이"
    assert db.get(ArtistName, ("111", "ko")).source == "itunes_album"


def test_detail_without_local_name_stores_negative_result(use_service, db):
    from models.artist_name import ArtistName

    svc = FakeService(album_names={"KR": ["Taylor Swift"]}, name="Taylor Swift")
    client = use_service(svc)
    assert client.get("/api/music/artists/111").json()["name_local"] is None
    assert db.get(ArtistName, ("111", "ko")).name is None

    client.get("/api/music/artists/111")
    assert svc.wikidata_calls == 1  # '없음'도 기억해서 매번 다시 묻지 않는다


def test_lookup_failure_is_not_persisted_and_page_still_works(use_service, db):
    from models.artist_name import ArtistName

    svc = FakeService(wikidata_fails=True)
    resp = use_service(svc).get("/api/music/artists/111")
    assert resp.status_code == 200
    assert resp.json()["name"] == "IU" and resp.json()["name_local"] is None
    # 실패를 '없음'으로 적으면 영구히 원어로 남는다.
    assert db.get(ArtistName, ("111", "ko")) is None


def test_detail_names_are_stored_per_locale(use_service, db):
    """같은 아티스트의 ko·ja 이름은 서로 다른 행이다 — 한쪽이 다른 쪽을 덮거나 막지 않는다."""
    from models.artist_name import ArtistName

    svc = FakeService(
        wikidata_labels={"ko": "우타다 히카루", "ja": "宇多田ヒカル"},
        album_names={"JP": ["宇多田ヒカル", "米津玄師 & 宇多田ヒカル"]},
        name="Hikaru Utada",
    )
    client = use_service(svc)

    assert client.get("/api/music/artists/111", params={"locale": "ko"}).json()["name_local"] == "우타다 히카루"
    ja = client.get("/api/music/artists/111", params={"locale": "ja"}).json()
    assert ja["name"] == "Hikaru Utada" and ja["name_local"] == "宇多田ヒカル"
    assert svc.album_calls == ["JP"]  # ja 는 JP 앨범 표기 먼저(찾았으니 Wikidata 는 안 묻는다)

    assert db.get(ArtistName, ("111", "ko")).name == "우타다 히카루"
    jrow = db.get(ArtistName, ("111", "ja"))
    assert jrow.name == "宇多田ヒカル" and jrow.source == "itunes_album"

    # 다시 열어도 각자 저장된 값 — 외부 호출 없음.
    calls = (svc.wikidata_calls, list(svc.album_calls))
    assert client.get("/api/music/artists/111", params={"locale": "ja"}).json()["name_local"] == "宇多田ヒカル"
    assert client.get("/api/music/artists/111", params={"locale": "ko"}).json()["name_local"] == "우타다 히카루"
    assert (svc.wikidata_calls, svc.album_calls) == calls


def test_detail_en_shows_original_name_without_lookup(use_service, db):
    from models.artist_name import ArtistName

    svc = FakeService(wikidata_labels={"ko": "아이유"})
    body = use_service(svc).get("/api/music/artists/111", params={"locale": "en"}).json()
    assert body["name"] == "IU" and body["name_local"] is None
    assert svc.wikidata_calls == 0 and svc.album_calls == []
    assert db.query(ArtistName).count() == 0


def test_search_attaches_only_stored_names_of_request_locale(use_service, db):
    from services import artist_names

    svc = FakeService(wikidata_labels={"ko": "아이유"})
    client = use_service(svc)

    # 아직 저장 전: 검색은 외부 호출 없이 원어 이름만.
    first = client.get("/api/music/search/artists", params={"q": "IU"}).json()
    assert first["items"][0]["name_local"] is None
    assert svc.wikidata_calls == 0

    artist_names.save(db, "111", "ko", "아이유", "wikidata")
    second = client.get("/api/music/search/artists", params={"q": "IU", "locale": "ko"}).json()
    assert second["items"][0]["name_local"] == "아이유"
    # 한국어 이름이 일본어·영어 화면에 새지 않는다.
    for locale in ("ja", "en"):
        other = client.get("/api/music/search/artists", params={"q": "IU", "locale": locale}).json()
        assert other["items"][0]["name_local"] is None
    assert svc.wikidata_calls == 0
