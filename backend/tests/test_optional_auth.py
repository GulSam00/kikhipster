"""로그인 선택 의존성(`get_optional_user`)의 401 경계 (`20261215-1527-optional-auth-expired-token-silent`).

헤더가 **없으면** 비로그인(None), 헤더가 **있는데** 무효·만료·없는 유저면 401 이다.
예전엔 뒤쪽도 None 이라 만료 토큰의 로그인 사용자가 게스트로 취급됐고(댓글이 게스트 댓글로 저장),
프론트 `apiFetch` 의 자동 갱신(401 에만 반응)이 발동하지 않았다.

앞쪽 단위 테스트는 의존성 함수를 DB 없이 직접 부른다 — `db` 자리에 조회 결과만 흉내 내는 대역을 넣는다.
뒤쪽은 실제 엔드포인트(댓글·좋아요·플레이)를 PostgreSQL 위에서 부른다(conftest 의 `client` 픽스처).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwt

from config import settings
from routers.deps import get_optional_user
from services.auth import create_access_token, create_refresh_token

GUEST = {"X-Guest-Token": "guest-token-aaaaaaaaaaaaaaaa"}


def _expired_token(user_id: str) -> str:
    return jwt.encode(
        {"sub": user_id, "exp": datetime.utcnow() - timedelta(minutes=1), "type": "access"},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def _bearer(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


class _FakeQuery:
    def __init__(self, result):
        self._result = result

    def filter_by(self, **_):
        return self

    def first(self):
        return self._result


class _FakeDB:
    """`db.query(User).filter_by(id=...).first()` 만 흉내 낸다."""

    def __init__(self, user=None):
        self.user = user
        self.queried = False

    def query(self, _model):
        self.queried = True
        return _FakeQuery(self.user)


# --------------------------------------------------------------------------
# 의존성 단위 테스트 (DB 불필요)
# --------------------------------------------------------------------------


def test_no_header_is_anonymous():
    db = _FakeDB()
    assert get_optional_user(credentials=None, db=db) is None
    assert db.queried is False


def test_valid_token_returns_user():
    user = object()
    assert get_optional_user(credentials=_bearer(create_access_token("u1")), db=_FakeDB(user)) is user


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(_expired_token("u1"), id="expired"),
        pytest.param("not-a-token", id="garbage"),
        pytest.param(
            jwt.encode(
                {"sub": "u1", "type": "access"},
                "another-secret-that-is-long-enough-012345",
                algorithm="HS256",
            ),
            id="wrong-signature",
        ),
        # refresh 토큰을 Bearer 에 실으면 로그인 선택 엔드포인트도 401 — 게스트로 넘기지 않는다
        # (`20261220-0900-jwt-token-type-not-checked`).
        pytest.param(create_refresh_token("u1"), id="refresh-token"),
        pytest.param(
            jwt.encode(
                {"sub": "u1", "exp": datetime.utcnow() + timedelta(minutes=5)},
                settings.jwt_secret_key,
                algorithm=settings.jwt_algorithm,
            ),
            id="legacy-untyped",
        ),
    ],
)
def test_invalid_or_expired_token_is_401(token):
    with pytest.raises(HTTPException) as exc:
        get_optional_user(credentials=_bearer(token), db=_FakeDB(object()))
    assert exc.value.status_code == 401


def test_token_of_missing_user_is_401():
    """삭제된 유저의 토큰으로 게스트 행세를 하지 않는다 — `get_current_user` 와 같은 판정."""
    with pytest.raises(HTTPException) as exc:
        get_optional_user(credentials=_bearer(create_access_token("gone")), db=_FakeDB(None))
    assert exc.value.status_code == 401


# --------------------------------------------------------------------------
# 엔드포인트 (실 PostgreSQL)
# --------------------------------------------------------------------------


def _topster(client, headers):
    return client.post(
        "/api/topsters/", json={"title": "t", "width": 1, "height": 1}, headers=headers
    ).json()["id"]


def _expired_headers(user) -> dict:
    return {"Authorization": f"Bearer {_expired_token(str(user.id))}", **GUEST}


def test_comment_with_expired_token_is_401_and_not_saved_as_guest(client, make_user, db):
    from models.comment import Comment

    user, owner = make_user()
    tid = _topster(client, owner)

    res = client.post(
        f"/api/comments/topster/{tid}/", json={"content": "hi"}, headers=_expired_headers(user)
    )
    assert res.status_code == 401
    assert db.query(Comment).count() == 0

    # 프론트가 갱신 후 새 토큰으로 재시도한 상황 — 로그인 사용자 댓글로 저장된다.
    retried = client.post(
        f"/api/comments/topster/{tid}/", json={"content": "hi"}, headers={**owner, **GUEST}
    )
    assert retried.status_code == 201
    row = db.query(Comment).one()
    assert row.user_id == user.id
    assert row.guest_token_hash is None


def test_comment_endpoints_reject_expired_token(client, make_user):
    user, owner = make_user()
    tid = _topster(client, owner)
    created = client.post(f"/api/comments/topster/{tid}/", json={"content": "x"}, headers=owner)
    cid = created.json()["id"]
    bad = _expired_headers(user)

    base = f"/api/comments/topster/{tid}"
    assert client.get(f"{base}/", headers=bad).status_code == 401
    assert client.put(f"{base}/{cid}", json={"content": "y"}, headers=bad).status_code == 401
    assert client.delete(f"{base}/{cid}", headers=bad).status_code == 401
    assert client.post(f"{base}/{cid}/report", json={"reason": "r"}, headers=bad).status_code == 401
    # 탑스터 전용 호환 경로도 같은 의존성을 쓴다.
    assert client.get(f"/api/topsters/{tid}/comments/", headers=bad).status_code == 401


def test_guest_without_authorization_header_still_works(client, make_user):
    _, owner = make_user()
    tid = _topster(client, owner)
    res = client.post(f"/api/comments/topster/{tid}/", json={"content": "hi"}, headers=GUEST)
    assert res.status_code == 201
    assert res.json()["user"] is None
    assert client.get(f"/api/comments/topster/{tid}/").status_code == 200


def test_comment_with_token_of_deleted_user_is_401(client, make_user, db):
    _, owner = make_user()
    tid = _topster(client, owner)
    ghost, ghost_headers = make_user("ghost")
    db.delete(ghost)
    db.commit()

    res = client.post(
        f"/api/comments/topster/{tid}/", json={"content": "hi"}, headers={**ghost_headers, **GUEST}
    )
    assert res.status_code == 401


def test_like_status_rejects_expired_token(client, make_user):
    user, _ = make_user()
    bad = {"Authorization": f"Bearer {_expired_token(str(user.id))}"}
    assert client.get("/api/likes/album/1", headers=bad).status_code == 401
    assert client.get("/api/likes/batch/album", params={"ids": "1,2"}, headers=bad).status_code == 401
    # 헤더가 없으면 지금처럼 비로그인 기준으로 답한다.
    assert client.get("/api/likes/album/1").status_code == 200
