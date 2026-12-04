from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from xuejie.account_view import account_view
from xuejie.deps import current_user, get_db, get_settings
from xuejie.models import SessionToken, User
from xuejie.security import (
    COOKIE_NAME,
    as_utc,
    hash_password,
    hash_token,
    normalize_email,
    session_expiry,
    utcnow,
    validate_email,
    validate_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: str
    password: str
    password_confirm: str


class LoginIn(BaseModel):
    email: str
    password: str


def write_session(response: Response, db: Session, user: User) -> None:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    for row in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)).all():
        if as_utc(row.expires_at) <= now:
            db.delete(row)
    db.add(
        SessionToken(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=session_expiry(),
            created_at=now,
        )
    )
    db.commit()
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=14 * 24 * 3600,
        httponly=True,
        samesite="lax",
        path="/",
    )


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = normalize_email(body.email)
    email_error = validate_email(email)
    if email_error:
        raise HTTPException(status_code=400, detail=email_error)
    if body.password != body.password_confirm:
        raise HTTPException(status_code=400, detail="两次输入的密码不一致。")
    password_error = validate_password(body.password)
    if password_error:
        raise HTTPException(status_code=400, detail=password_error)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail="该邮箱已注册。")
    user = User(email=email, password_hash=hash_password(body.password), created_at=utcnow())
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该邮箱已注册。") from exc
    return {"ok": True, "email": user.email}


@router.post("/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    email = normalize_email(body.email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="邮箱或密码不正确。")
    write_session(response, db, user)
    return {"ok": True, "email": user.email}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        row = db.scalar(select(SessionToken).where(SessionToken.token_hash == hash_token(token)))
        if row is not None:
            db.delete(row)
            db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    return account_view(db, settings, user)


class RoleIn(BaseModel):
    role: str


@router.put("/role")
def set_role(body: RoleIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    if body.role not in {"author", "examinee"}:
        raise HTTPException(status_code=400, detail="请选择出题人或做题人。")
    user.role = body.role
    db.commit()
    return account_view(db, settings, user)
