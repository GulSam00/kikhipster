"""아티스트의 현지 이름(locale 별) 해석·저장.

iTunes 는 **아티스트 레코드의 이름을 어느 스토어에서도 현지화하지 않는다**(KR·JP·US·TW·HK·CN 전부
`BTS`·`IU`·`Hikaru Utada`, 2026-11-13 실측). 그래서 현지 이름은 따로 찾아 `artist_names` 에 locale 별로 영구 저장한다.

locale 별 경로 (`LOCAL_NAME_LOCALES`):
- **ko** — 근거 `_workspace/spike_ko_names_README.md`.
  1. Wikidata 의 P2850("Apple Music artist ID")이 iTunes artistId 와 같은 ID 공간이다. 그 항목의 `ko` 라벨.
  2. Wikidata 에 없으면(에픽하이·혁오 등) KR `/lookup?entity=album` 앨범 `artistName` 중 **순수 한글 단독 표기**.
- **ja** — 근거는 이슈 `20261113-1630-i18n-artist-names-ja-en` 로그(2026-12-17 실측). 순서가 ko 와 **반대**다.
  1. JP `/lookup?entity=album` 앨범 `artistName` 중 일본 문자가 든 단독 표기. JP 스토어는 서양 아티스트까지
     앨범 표기를 현지화하고(`ビートルズ`), 앨범 카드(JP lookup)와 같은 이름이 된다. Wikidata 와 갈린 1건
     (`Yumi Arai`: Wikidata 는 지금 이름 `松任谷由実`, 그 iTunes ID 의 앨범은 `荒井由実`)도 이쪽이 맞았다.
  2. 없으면 Wikidata `ja` 라벨 중 일본 문자가 든 것(`アークティック・モンキーズ`, K-POP 의 `ロゼ`).
- **en** — 찾지 않는다. iTunes 이름이 이미 원어/영문이다.

어느 경로든 **iTunes 이름과 같으면 이름 없음**이다(`加藤和彦` 처럼 원래 일본어 이름인 아티스트, `IU` 처럼 ja 라벨이
라틴 표기 그대로인 K-POP). 제목과 부제가 같은 글자로 두 번 나오지 않게 한다.
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Awaitable, Callable

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.artist_name import ArtistName

logger = logging.getLogger(__name__)

WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
# Wikidata 는 식별 가능한 User-Agent 를 요구한다(없으면 403).
WIKIDATA_HEADERS = {
    "User-Agent": "kikhipster/0.1 (https://github.com/GulSam00/kikhipster)",
    "Accept": "application/sparql-results+json",
}
NOT_FOUND_RETRY_DAYS = 30

# 현지 이름을 찾는 locale. 여기 없는 locale(en)은 조회도 저장도 하지 않는다.
LOCAL_NAME_LOCALES = ("ko", "ja")
# 앨범 artistName 을 물어볼 스토어. `services/music_api.py` 의 LOCALE_LOOKUP_COUNTRY 와 같은 값이다.
_ALBUM_COUNTRY = {"ko": "KR", "ja": "JP"}

_HANGUL = re.compile(r"[가-힣]")
# 순수 한글 단독 표기: 한글(+숫자·공백·마침표·가운뎃점·하이픈)만. '&'·',' 가 들어간 협업 표기는 걸러진다.
_PURE_HANGUL = re.compile(r"^[가-힣0-9\s·.\-]+$")
_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")
# 일본 문자: 히라가나·가타카나(장음 ー·가운뎃점 ・ 포함)·한자.
_JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
# 협업 표기. 일본어 표기는 한글처럼 '순수 표기' 로 거를 수 없어(`Official髭男dism`) 구분자로 거른다.
_COLLAB = re.compile(r"&|＆|,|、|×|/|\bfeat\b|\bwith\b|\s[xX]\s", re.IGNORECASE)


def clean_label(label: str | None) -> str | None:
    """Wikidata 한국어 라벨 → 표시용 이름. 한글이 없으면 None.

    - 끝의 괄호 동음이의 표기를 뗀다: `딘 (가수)` → `딘`.
    - 한글이 하나도 없는 라벨(NewJeans·EXO 처럼 영문 표기를 한국어 라벨로 둔 것)은 병기할 한국어 이름이
      아니므로 None.
    """
    if not label:
        return None
    name = _TRAILING_PAREN.sub("", label).strip()
    return name if name and _HANGUL.search(name) else None


def clean_ja_label(label: str | None) -> str | None:
    """Wikidata 일본어 라벨 → 표시용 이름. 일본 문자가 없으면 None(`IU`, `BTS` 처럼 라틴 표기 그대로인 라벨)."""
    if not label:
        return None
    name = _TRAILING_PAREN.sub("", label).strip()
    return name if name and _JAPANESE.search(name) else None


def pick_japanese_artist_name(names: list[str]) -> str | None:
    """JP 앨범들의 artistName 중 일본 문자가 든 단독 표기를 고른다(가장 많이 나온 것).

    `米津玄師 & 宇多田ヒカル` 같은 협업 표기는 뺀다. 라틴 문자가 섞여도 된다(`Official髭男dism`).
    """
    picked = [n.strip() for n in names if n and _JAPANESE.search(n) and not _COLLAB.search(n)]
    if not picked:
        return None
    return Counter(picked).most_common(1)[0][0]


def pick_hangul_artist_name(names: list[str]) -> str | None:
    """앨범들의 artistName 중 순수 한글 단독 표기를 고른다(가장 많이 나온 것)."""
    pure = [n.strip() for n in names if n and _PURE_HANGUL.match(n.strip()) and _HANGUL.search(n)]
    if not pure:
        return None
    return Counter(pure).most_common(1)[0][0]


async def fetch_wikidata_label(client: httpx.AsyncClient, artist_id: str, lang: str = "ko") -> str | None:
    """P2850 으로 항목을 찾아 `lang` 라벨을 다듬어 돌려준다. 항목·라벨이 없으면 None. 네트워크 실패는 예외."""
    # artist_id·lang 은 쿼리 문자열에 들어가므로 허용된 값만 받는다(SPARQL 주입 방지).
    if not artist_id.isdigit() or lang not in _LABEL_CLEANERS:
        return None
    query = (
        f'SELECT ?label WHERE {{ ?item wdt:P2850 "{artist_id}" . '
        f"OPTIONAL {{ ?item rdfs:label ?label FILTER(LANG(?label)='{lang}') }} }}"
    )
    resp = await client.get(
        WIKIDATA_SPARQL,
        params={"query": query, "format": "json"},
        headers=WIKIDATA_HEADERS,
        timeout=15.0,
    )
    resp.raise_for_status()
    clean = _LABEL_CLEANERS[lang]
    for row in resp.json().get("results", {}).get("bindings", []):
        label = clean(row.get("label", {}).get("value"))
        if label:
            return label
    return None


_LABEL_CLEANERS: dict[str, Callable[[str | None], str | None]] = {"ko": clean_label, "ja": clean_ja_label}
_ALBUM_PICKERS: dict[str, Callable[[list[str]], str | None]] = {
    "ko": pick_hangul_artist_name,
    "ja": pick_japanese_artist_name,
}


async def resolve_local_name(
    client: httpx.AsyncClient,
    artist_id: str,
    locale: str,
    original_name: str,
    fetch_album_artist_names: Callable[[str, str], Awaitable[list[str]]],
) -> tuple[str | None, str]:
    """(locale 현지 이름 또는 None, source). 외부 호출이 실패하면 예외를 그대로 올린다 — 저장하지 말라는 뜻.

    `fetch_album_artist_names(artist_id, country)` 는 그 스토어 앨범들의 `artistName` 목록을 준다.
    `original_name`(iTunes 이름)과 같은 후보는 이름 없음으로 보고 다음 경로로 넘어간다.
    """
    if locale not in LOCAL_NAME_LOCALES:
        return None, "none"

    async def from_wikidata() -> str | None:
        return await fetch_wikidata_label(client, artist_id, locale)

    async def from_albums() -> str | None:
        names = await fetch_album_artist_names(artist_id, _ALBUM_COUNTRY[locale])
        return _ALBUM_PICKERS[locale](names)

    steps = [("wikidata", from_wikidata), ("itunes_album", from_albums)]
    if locale == "ja":
        steps.reverse()  # 순서의 근거는 모듈 docstring
    for source, step in steps:
        name = await step()
        if name and name != original_name.strip():
            return name, source
    return None, "none"


def get_stored(db: Session, artist_ids: list[str], locale: str) -> dict[str, str | None]:
    """저장된 `locale` 이름을 {id: name|None} 로. '없음'이 오래돼 재시도할 때가 된 행은 뺀다."""
    if not artist_ids or locale not in LOCAL_NAME_LOCALES:
        return {}
    cutoff = datetime.utcnow() - timedelta(days=NOT_FOUND_RETRY_DAYS)
    rows = (
        db.query(ArtistName)
        .filter(ArtistName.artist_id.in_(artist_ids), ArtistName.locale == locale)
        .all()
    )
    return {r.artist_id: r.name for r in rows if r.name or r.fetched_at >= cutoff}


def save(db: Session, artist_id: str, locale: str, name: str | None, source: str) -> None:
    row = db.get(ArtistName, (artist_id, locale))
    if row is None:
        db.add(ArtistName(artist_id=artist_id, locale=locale, name=name, source=source, fetched_at=datetime.utcnow()))
    else:
        row.name, row.source, row.fetched_at = name, source, datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        # 같은 아티스트 상세를 동시에 연 다른 요청이 먼저 적었다 — 같은 값이라 버려도 된다.
        db.rollback()
