from __future__ import annotations

from datetime import datetime, timedelta

from jose import JWTError, jwt
from sqlalchemy.orm import Session

from config import settings
from models.user import User


ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def create_access_token(user_id: str) -> str:
    expire = datetime.utcnow() + timedelta(minutes=settings.jwt_access_expire_minutes)
    return jwt.encode(
        {"sub": user_id, "exp": expire, "type": ACCESS_TOKEN_TYPE},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(user_id: str) -> str:
    expire = datetime.utcnow() + timedelta(days=settings.jwt_refresh_expire_days)
    return jwt.encode(
        {"sub": user_id, "exp": expire, "type": REFRESH_TOKEN_TYPE},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def _decode_token_of_type(token: str, expected_type: str) -> str | None:
    """서명·만료를 검증하고 `type` 클레임이 `expected_type` 일 때만 user_id(`sub`)를 돌려준다.

    type 을 보지 않으면 며칠짜리 refresh 토큰이 access 토큰으로, access 토큰이 refresh 로 통한다
    (`20261220-0900-jwt-token-type-not-checked`). type 이 **없는** 토큰(이 수정 전에 발급된 access
    토큰)도 거절한다 — 프론트 `apiFetch` 가 401 을 받으면 refresh 토큰(원래부터 `type: "refresh"`)으로
    새 access 토큰을 받아 재시도하므로 사용자는 끊기지 않는다.
    """
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    sub = payload.get("sub")
    return sub if isinstance(sub, str) and sub else None


def decode_access_token(token: str) -> str | None:
    """`Authorization: Bearer` 용. access 토큰이 아니거나 무효·만료면 None."""
    return _decode_token_of_type(token, ACCESS_TOKEN_TYPE)


def decode_refresh_token(token: str) -> str | None:
    """`/api/auth/refresh` 용. refresh 토큰이 아니거나 무효·만료면 None."""
    return _decode_token_of_type(token, REFRESH_TOKEN_TYPE)


def get_or_create_user(
    db: Session, email: str, provider: str, provider_id: str, nickname: str
) -> User:
    """소셜 로그인 시 유저 조회 또는 생성."""
    user = db.query(User).filter_by(provider=provider, provider_id=provider_id).first()
    if not user:
        user = User(email=email, provider=provider, provider_id=provider_id, nickname=nickname)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user
