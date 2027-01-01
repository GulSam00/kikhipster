from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database import get_db
from models.user import User
from services.auth import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def _user_from_credentials(credentials: HTTPAuthorizationCredentials, db: Session) -> User:
    """토큰을 실어 보낸 요청의 유저. 무효·만료·없는 유저면 401."""
    user_id = decode_access_token(credentials.credentials)
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="유효하지 않은 토큰입니다")
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="존재하지 않는 유저입니다")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """로그인 필수 의존성. 미인증 시 401."""
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="인증이 필요합니다")
    return _user_from_credentials(credentials, db)


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """로그인 선택 의존성. Authorization 헤더가 **없을 때만** None(비로그인).

    헤더가 있는데 무효·만료·없는 유저면 `get_current_user` 와 똑같이 401 을 낸다.
    예전엔 None 으로 넘겨서 만료 토큰의 로그인 사용자가 게스트로 취급됐다 — 댓글이 게스트 댓글로
    저장돼 되돌릴 수 없었고, 401 에만 반응하는 프론트 자동 갱신도 걸리지 않았다
    (`20261215-1527-optional-auth-expired-token-silent`).
    """
    if not credentials:
        return None
    return _user_from_credentials(credentials, db)
