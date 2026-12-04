from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from xuejie.account_view import account_view
from xuejie.deps import current_user, get_db, get_settings
from xuejie.model_proxy.client import ModelError
from xuejie.model_proxy import client as model_client
from xuejie.models import Credential, User
from xuejie.providers import PROVIDER_MAP, PROVIDERS
from xuejie.security import decrypt_secret, encrypt_secret, secret_hint, utcnow
from cryptography.fernet import InvalidToken

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsIn(BaseModel):
    provider: str
    base_url: str = ""
    model: str = ""
    api_key: str = ""


def _endpoint(provider: str, base_url: str, model: str) -> tuple[str, str]:
    preset = PROVIDER_MAP.get(provider)
    if preset is None:
        raise HTTPException(status_code=400, detail="不支持这个接口提供商。")
    resolved_url = base_url.strip() or preset["base_url"]
    resolved_model = model.strip() or preset["model"]
    if not resolved_url or not resolved_model:
        raise HTTPException(status_code=400, detail="请填写 Base URL 和模型名。")
    if len(resolved_model) > 120 or any(char in resolved_model for char in "\r\n\t"):
        raise HTTPException(status_code=400, detail="模型名不正确。")
    if len(resolved_url) > 500:
        raise HTTPException(status_code=400, detail="Base URL 过长。")
    parsed = urlparse(resolved_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Base URL 需要是 http 或 https 地址。")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="请不要把密钥写进 Base URL。")
    return resolved_url, resolved_model


def _saved_key(db: Session, settings, user: User) -> str:
    credential = db.get(Credential, user.id)
    if credential is None or not credential.secret_encrypted:
        raise HTTPException(status_code=400, detail="请先填写 API 密钥。")
    try:
        return decrypt_secret(credential.secret_encrypted, settings.secret_key).strip()
    except InvalidToken as exc:
        raise HTTPException(status_code=400, detail="已保存的密钥无法读取，请重新填写。") from exc


@router.get("")
def read_settings(user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    payload = account_view(db, settings, user)
    payload["providers"] = PROVIDERS
    return payload


@router.put("")
def save_settings(
    body: SettingsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    base_url, model = _endpoint(body.provider, body.base_url, body.model)
    typed = body.api_key.strip()
    existing = db.get(Credential, user.id)
    if typed:
        if len(typed) < 8:
            raise HTTPException(status_code=400, detail="API 密钥看起来太短。")
        if len(typed) > 500:
            raise HTTPException(status_code=400, detail="API 密钥过长。")
        encrypted = encrypt_secret(typed, settings.secret_key)
        hint = secret_hint(typed)
    else:
        if existing is None or not existing.secret_encrypted:
            raise HTTPException(status_code=400, detail="请填写 API 密钥。")
        encrypted = existing.secret_encrypted
        hint = existing.secret_hint
    if existing is None:
        existing = Credential(user_id=user.id)
        db.add(existing)
    existing.provider = body.provider
    existing.base_url = base_url
    existing.model = model
    existing.secret_encrypted = encrypted
    existing.secret_hint = hint
    existing.updated_at = utcnow()
    db.commit()
    return {"ok": True, "detail": "密钥已保存在本机。之后出题会优先使用它，浏览器不会再看到完整密钥。"}


@router.delete("/key")
def clear_key(user: User = Depends(current_user), db: Session = Depends(get_db)):
    credential = db.get(Credential, user.id)
    if credential is not None:
        db.delete(credential)
        db.commit()
    return {"ok": True, "detail": "已清除本机保存的密钥。如果没有剩余的模拟额度，将不能出题。"}


@router.post("/test")
async def test_connection(
    body: SettingsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    base_url, model = _endpoint(body.provider, body.base_url, body.model)
    api_key = body.api_key.strip() or _saved_key(db, settings, user)
    try:
        await model_client.request_completion(
            base_url,
            api_key,
            model,
            [{"role": "user", "content": "请只回复：好"}],
            purpose="test",
            temperature=0,
            max_tokens=16,
            timeout=45,
        )
    except ModelError as exc:
        return {"ok": False, "detail": exc.message}
    return {"ok": True, "detail": "连接成功，当前接口可以用于出题。"}
