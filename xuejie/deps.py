from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from xuejie.config import Settings
from xuejie.models import SessionToken, User
from xuejie.security import COOKIE_NAME, as_utc, hash_token, utcnow


def get_db(request: Request):
    db = request.app.state.session_factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="请先登录")
    row = db.scalar(select(SessionToken).where(SessionToken.token_hash == hash_token(token)))
    if row is None or as_utc(row.expires_at) <= utcnow():
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录")
    return user
