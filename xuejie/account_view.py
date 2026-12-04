from __future__ import annotations

from sqlalchemy.orm import Session

from xuejie.config import Settings
from xuejie.models import Credential, User
from xuejie.quota.service import get_remaining


def account_view(db: Session, settings: Settings, user: User) -> dict:
    credential = db.get(Credential, user.id)
    ready, _message = settings.platform_status()
    return {
        "email": user.email,
        "has_key": bool(credential and credential.secret_encrypted),
        "key_hint": credential.secret_hint if credential else "",
        "provider": credential.provider if credential else "deepseek",
        "base_url": credential.base_url if credential else "",
        "model": credential.model if credential else "",
        "quota_remaining": get_remaining(db, user.id),
        "platform_configured": ready,
        "role": user.role or "",
    }
