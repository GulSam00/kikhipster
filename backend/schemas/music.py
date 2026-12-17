from __future__ import annotations

from pydantic import BaseModel


class ArtistSummary(BaseModel):
    id: str
    name: str
    image_url: str | None = None
    genres: list[str] = []
    popularity: int = 0
    # 요청 locale 의 현지 이름(ko `아이유`, ja `ビートルズ`). `artist_names` 표에서 붙인다.
    # 없으면 None = `name`(iTunes 원어 이름) 그대로. en 은 항상 None. 캐시 payload 에는 넣지 않는다.
    name_local: str | None = None


class ArtistDetail(ArtistSummary):
    pass


class AlbumSummary(BaseModel):
    id: str
    title: str
    cover_url: str | None = None
    artist_name: str = ""
    release_date: str = ""
    total_tracks: int = 0
    album_type: str = "album"


class TrackItem(BaseModel):
    id: str
    name: str
    track_number: int = 0
    duration_ms: int = 0
    preview_url: str | None = None
    artists: list[str] = []


class AlbumWithTracks(BaseModel):
    album: AlbumSummary
    tracks: list[TrackItem]


class SearchArtistsResponse(BaseModel):
    items: list[ArtistSummary]
    total: int = 0


class SearchAlbumsResponse(BaseModel):
    items: list[AlbumSummary]
    total: int = 0


class TrackAlbumInfo(BaseModel):
    id: str
    name: str
    cover_url: str | None = None


class TrackSearchItem(BaseModel):
    id: str
    name: str
    artists: list[str] = []
    album: TrackAlbumInfo
    duration_ms: int = 0
    popularity: int = 0
    explicit: bool = False
    preview_url: str | None = None


class SearchTracksResponse(BaseModel):
    items: list[TrackSearchItem]
    total: int = 0
