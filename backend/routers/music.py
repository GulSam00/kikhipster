from __future__ import annotations

import logging
from typing import Awaitable, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from services import artist_names
from services.music_api import DEFAULT_LOCALE, lookup_country, normalize_locale
from services.music_cache import (
    get_cached,
    get_cached_one,
    put_cached,
    put_cached_one,
)
from schemas.music import (
    AlbumSummary,
    AlbumWithTracks,
    ArtistDetail,
    SearchAlbumsResponse,
    SearchArtistsResponse,
    SearchTracksResponse,
    TrackSearchItem,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/music", tags=["music"])

# 월드컵 풀이 최대 512개라 그만큼은 한 번에 받을 수 있어야 한다.
# 실제 iTunes 호출은 services/music_api.py 가 150개씩 청크로 쪼개 처리한다.
MAX_LOOKUP_IDS = 512


class _AlbumListPayload(BaseModel):
    """목록 응답을 캐시에 넣기 위한 래퍼. JSONB 컬럼이라 최상위가 dict여야 한다."""

    items: list[AlbumSummary]


class _TrackListPayload(BaseModel):
    items: list[TrackSearchItem]


def _request_locale(
    locale: Optional[str] = Query(
        DEFAULT_LOCALE,
        description="UI 언어(ko|en|ja). 앨범·곡 이름을 그 언어 스토어 표기로 준다. 모르는 값은 ko",
    ),
) -> str:
    """프론트 `lib/api/client.ts` 가 `/api/music/*` 마다 붙이는 `?locale=` 을 읽는다.

    **`market` 과 다르다.** `market` 은 어느 스토어의 카탈로그를 보느냐(검색·아티스트 앨범 목록·
    앨범 상세 ② 단계), `locale` 은 이름을 어느 스토어 표기로 보여 주느냐다. 합치지 않는 이유:
    KR 판 앨범 ID 는 KR 스토어에만 있어(2026-12-17 실측, JP·US·생략 전부 0건) market 을 locale 에
    맞춰 JP 로 바꾸면 일본어 사용자에게 그 앨범이 404·빈 목록이 된다.
    """
    return normalize_locale(locale)


def _parse_ids(raw: str) -> list[str]:
    ids = [i.strip() for i in raw.split(",") if i.strip()]
    if not ids:
        raise HTTPException(status_code=400, detail="ids가 비어 있습니다")
    if len(ids) > MAX_LOOKUP_IDS:
        raise HTTPException(
            status_code=400, detail=f"한 번에 최대 {MAX_LOOKUP_IDS}개까지 조회할 수 있습니다"
        )
    # 중복은 응답에서 어차피 한 번만 나오므로 미리 걷어낸다(순서 보존).
    return list(dict.fromkeys(ids))


def _cache_hits(cached: dict[str, dict], model: type[BaseModel]) -> dict[str, dict]:
    """응답 스키마로 검증되는 캐시만 남긴다.

    매핑 로직이나 스키마가 바뀌면 예전에 적어둔 payload가 더는 스키마에 안 맞을 수 있다.
    그대로 돌려주면 FastAPI 직렬화에서 500이 나므로, 검증 실패는 캐시 미스로 취급해
    iTunes에서 다시 받아오고 덮어쓴다 — 스스로 낫는다.
    """
    ok = {}
    for item_id, payload in cached.items():
        try:
            model.model_validate(payload)
        except Exception:
            continue
        ok[item_id] = payload
    return ok


async def _lookup_with_cache(
    db: Session,
    item_type: str,
    ids: list[str],
    fetch: Callable[[list[str]], Awaitable[list[dict]]],
    model: type[BaseModel],
    locale: str,
) -> list[dict]:
    """캐시에 있는 건 DB에서, 없는 것만 iTunes에서 가져와 요청 순서대로 합친다.

    이 라우트들은 async라 동기 Session을 그대로 부르면 이벤트 루프가 막힌다 —
    DB 작업은 run_in_threadpool 로 뺀다.

    캐시는 locale 별이다(`scoped_key`) — payload 의 이름이 locale 스토어 표기라서다.
    `fetch` 도 같은 locale 로 불러야 한다.
    """
    hits, known_missing = await run_in_threadpool(get_cached, db, item_type, ids, locale)
    cached = _cache_hits(hits, model)

    # 캐시에 없고, "없다"고 확인된 것도 아닌 ID만 iTunes에 묻는다.
    to_fetch = [i for i in ids if i not in cached and i not in known_missing]

    fetched: list[dict] = []
    if to_fetch:
        fetched = await fetch(to_fetch)
        await run_in_threadpool(put_cached, db, item_type, fetched, to_fetch, locale)

    merged = dict(cached)
    for item in fetched:
        merged[str(item["id"])] = item

    # 요청 순서를 지키고, 끝내 못 찾은 ID는 뺀다 — 캐시 도입 전과 같은 동작이다.
    return [merged[i] for i in ids if i in merged]


async def _detail_with_cache(
    db: Session,
    item_type: str,
    key: str,
    fetch: Callable[[], Awaitable[dict]],
    model: type[BaseModel],
    is_empty: Optional[Callable[[dict], bool]] = None,
    empty_item_type: Optional[str] = None,
) -> dict:
    """단건 조회 경로의 캐시 래퍼. 배치 경로와 같은 테이블을 쓰되 item_type 으로 갈린다.

    TTL은 인자로 받지 않는다 — `ITEM_TYPE_TTL_DAYS` 가 정본이고 정리(purge)도 같은 표를 본다.

    캐시를 스키마로 한 번 검증하는 이유는 배치 경로와 같다 — 매핑이나 스키마가 바뀌면
    예전 payload가 더는 안 맞고, 그대로 돌려주면 직렬화에서 500이 난다. 검증에 실패하면
    미스로 취급해 다시 받아오고 덮어쓴다.

    **빈 결과는 짧게 따로 둔다** — `is_empty` 와 `empty_item_type` 을 같이 넘기면, `is_empty` 가
    참인 결과는 `item_type` 이 아니라 `empty_item_type`(TTL 이 짧은 타입)에 저장한다.
    지금은 앨범 상세의 0곡 결과만 해당한다(이슈 20261119-1455). 그리고 `item_type` 쪽에서
    읽은 값이 비어 있으면 **무시한다** — 이 규칙 전에 30일짜리로 저장된 0곡 행이 DB 를
    지우지 않고도 자연히 다시 시도되게 하려는 것이다(새 코드는 그 자리에 빈 값을 쓰지 않는다).
    """
    if (is_empty is None) != (empty_item_type is None):
        raise ValueError("is_empty 와 empty_item_type 은 함께 넘긴다")

    def _usable(payload: Optional[dict]) -> bool:
        if payload is None:
            return False
        try:
            model.model_validate(payload)
        except Exception:
            return False
        return True

    cached = await run_in_threadpool(get_cached_one, db, item_type, key)
    if _usable(cached) and not (is_empty is not None and is_empty(cached)):
        return cached

    if empty_item_type is not None:
        cached_empty = await run_in_threadpool(get_cached_one, db, empty_item_type, key)
        if _usable(cached_empty):
            return cached_empty

    data = await fetch()
    target = empty_item_type if is_empty is not None and is_empty(data) else item_type
    await run_in_threadpool(put_cached_one, db, target, key, data)
    return data


async def _warm_item_cache(
    db: Session, item_type: str, items: list[dict], locale: str
) -> None:
    """검색 결과를 배치 캐시에 미리 적어 둔다.

    검색 응답의 항목은 배치 조회 응답과 **같은 스키마**(AlbumSummary / TrackSearchItem)라
    그대로 재사용할 수 있다. 탑스터·월드컵을 만드는 흐름이 늘 "검색 → 고르기 → 저장 →
    목록에서 커버 배치 조회"라서, 여기서 적어 두면 저장 직후의 배치 조회가 캐시에 맞는다.

    **넘기는 항목은 배치 조회의 검증 모델과 같은 모양이어야 한다** — `album` 이면 `AlbumSummary`,
    `track` 이면 `TrackSearchItem`. 모양이 다르면 데우기 효과가 없을 뿐 아니라 이미 있던 올바른
    캐시를 덮어 미스로 만든다(앨범 상세의 `TrackItem` 이 그랬다, 이슈 20261112-1548).

    `requested` 를 비워 넘기는 게 중요하다 — 넘기면 검색에 안 걸린 ID를 tombstone 으로
    남기는데, 여기서는 "요청한 ID" 자체가 없다.

    **`locale` 은 그 항목의 이름이 실제로 어느 locale 표기인지다** — 다른 locale 칸에 적으면 그
    언어 사용자에게 엉뚱한 표기가 30일 간다.
    """
    if not items:
        return
    await run_in_threadpool(put_cached, db, item_type, items, [], locale)


async def _localized_search_items(
    db: Session,
    item_type: str,
    items: list[dict],
    fetch: Callable[[list[str]], Awaitable[list[dict]]],
    model: type[BaseModel],
    locale: str,
) -> list[dict]:
    """검색 결과의 이름을 사용자 언어로 바꿔 돌려준다(ko=KR, ja=JP, en=US lookup).

    **iTunes 는 검색에서만 영어를 준다.** `/search` 는 KR 스토어프론트에서 앨범·곡을
    0건으로 주기 때문에 US 로 검색할 수밖에 없는데(`music_api.py` 의 `_search_country`),
    같은 항목을 `/lookup?country=KR` 로 다시 물으면 이름이 한국어로 온다. 그래서
    **검색은 US, 이름은 KR lookup** 2단으로 간다.

    왕복이 한 번 늘지만 `_lookup_with_cache` 를 그대로 타므로 **두 번째 검색부터는
    DB 캐시가 받아 iTunes 요청이 0회**다. 캐시에 적히는 payload 도 한국어판이라
    검색 화면과 저장된 탑스터·월드컵이 같은 이름을 쓴다 — 예전에는 검색이 `IU`,
    배치 조회가 `IU` 로 우연히 같았을 뿐 근거가 없었다.

    **lookup 으로 안 풀리는 항목은 버리지 않는다.** 검색은 돌려주는데 lookup 으로는
    안 잡히는 앨범 ID 가 실제로 있다(1508421225, 754383858 등). 그런 항목은 검색이 준
    원본을 그대로 쓰고, 캐시에도 그 payload 로 덮어 둔다 — `_lookup_with_cache` 가
    직전에 tombstone 을 찍어 놨을 것이라 안 덮으면 배치 조회에서 하루 동안 '없음'이 된다.
    """
    ids = [str(i["id"]) for i in items if i.get("id")]
    if not ids:
        return items

    resolved = {
        str(r["id"]): r
        for r in await _lookup_with_cache(db, item_type, ids, fetch, model, locale)
    }

    # lookup 사슬이 못 푼 항목은 받은 표기 그대로 이 locale 칸에 적는다 — 직전에 찍힌 tombstone 을
    # 덮으려는 것이다(아래). 표기가 그 언어가 아닐 수 있지만, 사슬 전체가 못 찾았으니 더 나은 값이 없다.
    unresolved = [i for i in items if str(i.get("id")) not in resolved]
    if unresolved:
        await _warm_item_cache(db, item_type, unresolved, locale)

    # 검색이 준 순서(= 관련도 순)를 그대로 지킨다.
    return [resolved.get(str(i.get("id")), i) for i in items]


async def _localized_listing_items(
    db: Session,
    item_type: str,
    items: list[dict],
    market: str,
    fetch: Callable[[list[str]], Awaitable[list[dict]]],
    model: type[BaseModel],
    locale: str,
) -> list[dict]:
    """`market` 스토어 lookup 으로 받은 목록(아티스트 앨범·곡)을 사용자 언어로 맞춘다.

    목록 payload 의 이름은 `market` 스토어 표기다. 그 스토어가 곧 locale 의 이름 스토어면
    (기본값 market=KR + ko) **추가 호출 없이** 그대로 배치 캐시에 적고 돌려준다 — 이 이슈 전 동작.
    다르면(ja·en) 검색 결과와 같은 경로로 이름을 다시 묻는다(`_localized_search_items`, 배치 캐시 경유라
    두 번째부터 iTunes 0회). market 스토어 표기를 다른 locale 칸에 적지 않는 게 요점이다.
    """
    if lookup_country(locale) == market.upper():
        await _warm_item_cache(db, item_type, items, locale)
        return items
    return await _localized_search_items(db, item_type, items, fetch, model, locale)



@router.get("/search/artists", response_model=SearchArtistsResponse)
async def search_artists(
    request: Request,
    q: str = Query(..., min_length=1, description="검색어"),
    market: str = Query("KR", description="마켓 코드 (예: KR, JP, US)"),
    limit: int = Query(20, ge=1, le=50, description="최대 결과 수"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    service = request.app.state.music_service
    result = await service.search_artists(q, market=market, limit=limit)
    # 현지 이름은 **저장된 것만** 붙인다. 검색 한 번에 외부 호출을 N번 하지 않는다 —
    # 찾아서 저장하는 건 아티스트 상세를 그 locale 로 열 때다(`get_artist_detail`).
    items = result.get("items", [])
    stored = await run_in_threadpool(
        artist_names.get_stored, db, [str(i["id"]) for i in items], locale
    )
    return {**result, "items": [{**i, "name_local": stored.get(str(i["id"]))} for i in items]}


@router.get("/search/albums", response_model=SearchAlbumsResponse)
async def search_albums(
    request: Request,
    q: str = Query(..., min_length=1, description="검색어"),
    market: str = Query("KR", description="마켓 코드 (예: KR, JP, US)"),
    limit: int = Query(20, ge=1, le=50, description="최대 결과 수"),
    include_singles: bool = Query(
        True, description='iTunes가 " - Single" / " - EP" 로 표기한 항목을 포함할지'
    ),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """앨범 검색. **싱글·EP를 포함해서 준다** (2026-08-31에 제외 → 포함으로 뒤집었다).

    꼬리 표기(` - Single` / ` - EP`)가 거추장스럽다는 것이 원래 요청이었고, 그건 프론트가
    표시할 때 떼는 것으로 옮겼다(`lib/domain/album-title.ts`). 항목을 빼는 쪽은
    K-POP 미니앨범까지 지워서 대가가 컸다 — 자세한 경위는 `services/music_api.py`.

    `include_singles=false` 로 예전 동작을 여전히 부를 수 있다.
    ID 배치 조회(`/albums?ids=`)에는 어느 쪽이든 필터를 걸지 않는다 — 이미 저장된 탑스터가
    싱글을 담고 있으면 그 커버가 안 나와 화면이 깨진다.

    검색 자체는 캐시하지 않는다(질의어마다 키가 갈려 적중률이 낮다). 대신 결과로 받은
    개별 앨범을 배치 캐시에 적어 둔다 — 사용자가 곧 그중 몇 개를 골라 저장하기 때문이다.
    """
    service = request.app.state.music_service
    result = await service.search_albums(
        q, market=market, limit=limit, include_singles=include_singles
    )
    items = await _localized_search_items(
        db, "album", result.get("items", []),
        lambda ids: service.get_albums_by_ids(ids, locale=locale), AlbumSummary, locale,
    )
    return {"items": items, "total": result.get("total", len(items))}


@router.get("/artists/{artist_id}", response_model=ArtistDetail)
async def get_artist_detail(
    request: Request,
    artist_id: str,
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """아티스트 상세. 이름·장르는 사실상 불변이라 길게 캐시한다.

    **현지 이름(`name_local`)은 여기서 찾아 저장한다.** 그 locale 로 저장된 게 있으면 그대로 쓰고, 없으면
    외부(ko: Wikidata → KR 앨범 표기, ja: JP 앨범 표기 → Wikidata)에서 찾아 `artist_names` 에 적는다.
    en 은 찾지 않는다(iTunes 이름이 원어/영문). 찾기에 실패해도(외부 장애) 상세 화면은 원어 이름으로
    정상 응답하고 아무것도 저장하지 않는다 — 다음에 열 때 다시 시도한다.

    `music_cache` 의 `artist_detail` payload(키 `artistId`)에는 현지 이름을 섞지 않는다 — 그래서 그 키에는
    locale 이 필요 없다. iTunes 아티스트 레코드는 어느 스토어에서도 이름이 같다(캐시 30일 vs 이름 영구).
    """
    service = request.app.state.music_service
    data = await _detail_with_cache(
        db,
        "artist_detail",
        artist_id,
        lambda: service.get_artist_detail(artist_id),
        ArtistDetail,
    )
    name_local = await _local_name(request, db, artist_id, locale, data.get("name", ""))
    return {**data, "name_local": name_local}


async def _local_name(
    request: Request, db: Session, artist_id: str, locale: str, original_name: str
) -> str | None:
    if locale not in artist_names.LOCAL_NAME_LOCALES:
        return None
    stored = await run_in_threadpool(artist_names.get_stored, db, [artist_id], locale)
    if artist_id in stored:
        return stored[artist_id]
    service = request.app.state.music_service
    try:
        name, source = await artist_names.resolve_local_name(
            service._client, artist_id, locale, original_name, service.get_artist_album_artist_names
        )
    except Exception:
        logger.warning("아티스트 현지 이름(%s) 조회 실패: %s", locale, artist_id, exc_info=True)
        return None
    await run_in_threadpool(artist_names.save, db, artist_id, locale, name, source)
    return name


@router.get("/artists/{artist_id}/albums", response_model=list[AlbumSummary])
async def get_artist_albums(
    request: Request,
    artist_id: str,
    market: str = Query("KR", description="마켓 코드"),
    limit: int = Query(50, ge=1, le=50, description="최대 결과 수"),
    include_singles: bool = Query(
        True, description='iTunes가 " - Single" / " - EP" 로 표기한 항목을 포함할지'
    ),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """아티스트의 앨범 목록. 앨범 검색과 기본값을 맞춘다 — 싱글·EP를 포함해서 준다.

    **응답을 가르는 파라미터를 전부 캐시 키에 넣는다.** market·limit·include_singles 중
    하나라도 빠지면 필터를 끈 요청이 켠 결과를 받는 식으로 섞인다.
    TTL이 짧은 쪽(LISTING)인 이유는 신보가 나오면 목록이 실제로 바뀌기 때문이다.

    locale 은 키에 넣지 않는다 — 캐시에는 market 스토어가 준 그대로를 두고, 이름은 응답 직전에
    `_localized_listing_items` 가 locale 별 배치 캐시로 맞춘다.
    """
    service = request.app.state.music_service
    key = f"{artist_id}:{market}:{limit}:{int(include_singles)}"

    async def fetch() -> dict:
        albums = await service.get_artist_albums(
            artist_id, market=market, limit=limit, include_singles=include_singles
        )
        # 캐시 payload는 dict여야 한다(JSONB 컬럼) — 목록은 한 겹 감싼다.
        return {"items": albums}

    cached = await _detail_with_cache(
        db, "artist_albums", key, fetch, _AlbumListPayload
    )
    # 목록 항목도 배치 캐시에 적어 둔다 — 아티스트 페이지에서 고른 앨범이 곧 탑스터로 간다.
    return await _localized_listing_items(
        db, "album", cached["items"], market,
        lambda ids: service.get_albums_by_ids(ids, locale=locale), AlbumSummary, locale,
    )


@router.get("/albums/{album_id}/tracks", response_model=AlbumWithTracks)
async def get_album_tracks(
    request: Request,
    album_id: str,
    market: str = Query("KR", description="마켓 코드"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """앨범 상세 + 트랙 목록. 발매된 앨범의 트랙 구성은 바뀌지 않아 길게 캐시한다.

    **트랙 0개 결과는 1시간만 캐시한다**(`album_tracks_empty`, 이슈 20261119-1455). 0곡은
    "이 앨범은 원래 곡이 없다"가 아니라 "이번엔 어느 판에서도 못 찾았다"는 뜻이라 30일 TTL 로
    남기면 고쳐진 뒤에도 그 앨범은 한 달 내내 빈 상세로 열린다(KR 판 ID 가 실제로 그랬다).
    반대로 아예 저장하지 않으면 그런 앨범을 열 때마다 iTunes 를 다시 불러 호출 제한을 같이
    쓰는 검색까지 막힌다. 예전에 `album_tracks` 에 저장된 0곡 행은 읽을 때 무시한다.

    **트랙을 `track` 배치 캐시에 적지 않는다**(이슈 20261112-1548). 여기 트랙은 `TrackItem`
    (`album` 없음)이라 배치 조회의 `TrackSearchItem` 검증을 못 넘는다 — 적어 봐야 데우기 효과가
    없고, 오히려 배치 조회가 채워 둔 올바른 캐시를 upsert 로 덮어 미스로 만든다. 상세의 `album`
    으로 재조립하지도 않는다: KR 판 앨범은 트랙을 그 밖 판에서 빌려 오므로(이슈 1455) 곡의 실제
    `collectionId` 가 상세 `album.id` 와 다르다. 맞춰 적으면 곡이 엉뚱한 앨범을 가리키게 된다.

    **캐시 키는 `{album_id}:{market}:{locale}`** — 응답의 이름이 locale 스토어 표기라서다. `market` 은
    앨범을 찾는 스토어(② 단계)라 그대로 둔다. 이 규칙 전의 `{album_id}:{market}` 행은 자연 미스.
    """
    service = request.app.state.music_service
    result = await _detail_with_cache(
        db,
        "album_tracks",
        f"{album_id}:{market}:{locale}",
        lambda: service.get_album_tracks(album_id, market=market, locale=locale),
        AlbumWithTracks,
        is_empty=lambda data: not data.get("tracks"),
        empty_item_type="album_tracks_empty",
    )
    return result


@router.get("/artists/{artist_id}/top-tracks", response_model=list[TrackSearchItem])
async def get_artist_top_tracks(
    request: Request,
    artist_id: str,
    market: str = Query("KR", description="마켓 코드"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """아티스트의 트랙 목록. 앨범 목록과 같은 이유로 TTL이 짧고, 같은 방식으로 이름을 locale 에 맞춘다."""
    service = request.app.state.music_service

    async def fetch() -> dict:
        return {"items": await service.get_artist_top_tracks(artist_id, market=market)}

    cached = await _detail_with_cache(
        db, "artist_top_tracks", f"{artist_id}:{market}", fetch, _TrackListPayload
    )
    return await _localized_listing_items(
        db, "track", cached["items"], market,
        lambda ids: service.get_tracks_by_ids(ids, locale=locale), TrackSearchItem, locale,
    )


@router.get("/search/tracks", response_model=SearchTracksResponse)
async def search_tracks(
    request: Request,
    q: str = Query(..., min_length=1, description="검색어"),
    market: str = Query("KR", description="마켓 코드 (예: KR, JP, US)"),
    limit: int = Query(20, ge=1, le=50, description="최대 결과 수"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """곡 검색. 앨범 검색과 같은 이유로 결과 항목만 배치 캐시에 적어 둔다."""
    service = request.app.state.music_service
    result = await service.search_tracks(q, market=market, limit=limit)
    items = await _localized_search_items(
        db, "track", result.get("items", []),
        lambda ids: service.get_tracks_by_ids(ids, locale=locale), TrackSearchItem, locale,
    )
    return {"items": items, "total": result.get("total", len(items))}


@router.get("/tracks", response_model=list[TrackSearchItem])
async def get_tracks_by_ids(
    request: Request,
    ids: str = Query(..., description=f"콤마로 구분된 iTunes 트랙 ID (최대 {MAX_LOOKUP_IDS}개)"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """트랙 ID 목록을 한 번에 조회한다. 존재하지 않는 ID는 결과에서 빠진다.

    DB 캐시를 먼저 보고 없는 것만 iTunes에서 받아온다.
    """
    track_ids = _parse_ids(ids)
    service = request.app.state.music_service
    return await _lookup_with_cache(
        db, "track", track_ids,
        lambda ids: service.get_tracks_by_ids(ids, locale=locale), TrackSearchItem, locale,
    )


@router.get("/albums", response_model=list[AlbumSummary])
async def get_albums_by_ids(
    request: Request,
    ids: str = Query(..., description=f"콤마로 구분된 iTunes 앨범 ID (최대 {MAX_LOOKUP_IDS}개)"),
    locale: str = Depends(_request_locale),
    db: Session = Depends(get_db),
):
    """앨범 ID 목록을 한 번에 조회한다. 앨범 월드컵의 풀·대진, 탑스터 커버 표시용.

    DB 캐시를 먼저 보고 없는 것만 iTunes에서 받아온다.
    """
    album_ids = _parse_ids(ids)
    service = request.app.state.music_service
    return await _lookup_with_cache(
        db, "album", album_ids,
        lambda ids: service.get_albums_by_ids(ids, locale=locale), AlbumSummary, locale,
    )
