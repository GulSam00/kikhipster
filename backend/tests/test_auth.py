"""JWT 발급·검증과 인증 의존성.

access/refresh 는 `type` 클레임으로 구분하고, 디코드는 용도별 함수가 type 까지 검사한다
(`20261220-0900-jwt-token-type-not-checked`). 예전 `decode_token` 은 `sub` 만 꺼내서
30일짜리 refresh 토큰이 access 토큰으로, access 토큰이 refresh 로 통했다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from jose import jwt

from config import settings
from services.auth import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
)


def _sign(claims: dict, secret: str | None = None) -> str:
    return jwt.encode(claims, secret or settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def _in(minutes: int) -> datetime:
    return datetime.utcnow() + timedelta(minutes=minutes)


def _legacy_access_token(user_id: str) -> str:
    """이 수정 전 `create_access_token` 이 만들던 모양 — type 클레임이 없다."""
    return _sign({"sub": user_id, "exp": _in(30)})


# --------------------------------------------------------------------------
# 디코드 함수 (DB 불필요)
# --------------------------------------------------------------------------


def test_tokens_carry_their_type():
    def claims(token):
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])

    assert claims(create_access_token("u"))["type"] == "access"
    assert claims(create_refresh_token("u"))["type"] == "refresh"


def test_token_roundtrip():
    assert decode_access_token(create_access_token("user-1")) == "user-1"
    assert decode_refresh_token(create_refresh_token("user-2")) == "user-2"


def test_token_of_the_other_type_is_rejected():
    assert decode_access_token(create_refresh_token("user-1")) is None
    assert decode_refresh_token(create_access_token("user-1")) is None


def test_untyped_legacy_token_is_rejected_by_both():
    legacy = _legacy_access_token("user-1")
    assert decode_access_token(legacy) is None
    assert decode_refresh_token(legacy) is None


@pytest.mark.parametrize("decode", [decode_access_token, decode_refresh_token])
def test_garbage_and_wrong_signature_are_rejected(decode):
    assert decode("not-a-token") is None
    for typ in ("access", "refresh"):
        forged = _sign({"sub": "u", "exp": _in(5), "type": typ}, secret="another-secret-0123456789abcdef")
        assert decode(forged) is None


@pytest.mark.parametrize(
    ("decode", "typ"), [(decode_access_token, "access"), (decode_refresh_token, "refresh")]
)
def test_expired_token_is_rejected(decode, typ):
    assert decode(_sign({"sub": "u", "exp": _in(-1), "type": typ})) is None


@pytest.mark.parametrize("decode", [decode_access_token, decode_refresh_token])
def test_token_without_sub_is_rejected(decode):
    assert decode(_sign({"exp": _in(5), "type": "access"})) is None
    assert decode(_sign({"exp": _in(5), "type": "refresh"})) is None


# --------------------------------------------------------------------------
# 엔드포인트 (실 PostgreSQL)
# --------------------------------------------------------------------------


def test_me_requires_login(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_me_returns_the_user(client, make_user):
    user, headers = make_user("함상준")
    res = client.get("/api/auth/me", headers=headers)
    assert res.status_code == 200
    assert res.json()["nickname"] == "함상준"
    assert res.json()["id"] == str(user.id)


def test_token_of_deleted_user_is_rejected(client, make_user, db):
    user, headers = make_user()
    db.delete(user)
    db.commit()
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_refresh_token_cannot_be_used_as_bearer(client, make_user):
    user, _ = make_user()
    bearer = {"Authorization": f"Bearer {create_refresh_token(str(user.id))}"}
    assert client.get("/api/auth/me", headers=bearer).status_code == 401
    # 로그인 필수 쓰기 엔드포인트도 같은 의존성(get_current_user)이다.
    res = client.post("/api/topsters/", json={"title": "t", "width": 1, "height": 1}, headers=bearer)
    assert res.status_code == 401


def test_untyped_legacy_access_token_is_401(client, make_user):
    user, _ = make_user()
    bearer = {"Authorization": f"Bearer {_legacy_access_token(str(user.id))}"}
    assert client.get("/api/auth/me", headers=bearer).status_code == 401


def test_refresh_issues_a_working_access_token(client, make_user):
    user, _ = make_user()
    res = client.post("/api/auth/refresh", json={"refresh_token": create_refresh_token(str(user.id))})
    assert res.status_code == 200
    new_access = res.json()["access_token"]
    assert decode_access_token(new_access) == str(user.id)
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.status_code == 200
    assert me.json()["id"] == str(user.id)


def test_access_token_cannot_be_used_to_refresh(client, make_user):
    user, _ = make_user()
    res = client.post("/api/auth/refresh", json={"refresh_token": create_access_token(str(user.id))})
    assert res.status_code == 401


def test_untyped_legacy_token_cannot_be_used_to_refresh(client, make_user):
    user, _ = make_user()
    res = client.post("/api/auth/refresh", json={"refresh_token": _legacy_access_token(str(user.id))})
    assert res.status_code == 401


def test_legacy_access_token_recovers_through_refresh(client, make_user):
    """배포 직후 기존 로그인 사용자의 흐름 — 프론트 `apiFetch` 가 하는 일을 그대로 밟는다.

    type 없는 access 토큰 → 401 → 원래부터 `type: "refresh"` 인 refresh 토큰으로 갱신 → 재시도 200.
    """
    user, _ = make_user()
    uid = str(user.id)
    stale = {"Authorization": f"Bearer {_legacy_access_token(uid)}"}
    assert client.get("/api/auth/me", headers=stale).status_code == 401

    refreshed = client.post("/api/auth/refresh", json={"refresh_token": create_refresh_token(uid)})
    assert refreshed.status_code == 200
    fresh = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=fresh).status_code == 200


def test_refresh_requires_token_and_existing_user(client, make_user, db):
    assert client.post("/api/auth/refresh", json={}).status_code == 400
    user, _ = make_user()
    token = create_refresh_token(str(user.id))
    db.delete(user)
    db.commit()
    assert client.post("/api/auth/refresh", json={"refresh_token": token}).status_code == 401
