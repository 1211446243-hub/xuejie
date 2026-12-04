from __future__ import annotations

from sqlalchemy.orm import Session

from xuejie.models import QuotaAccount
from xuejie.security import utcnow


class QuotaError(Exception):
    def __init__(self, message: str):
        self.message = message


def get_remaining(db: Session, user_id: int) -> int:
    account = db.get(QuotaAccount, user_id)
    if account is None:
        return 0
    return account.remaining


def add_credits(db: Session, user_id: int, credits: int) -> int:
    account = db.get(QuotaAccount, user_id)
    if account is None:
        account = QuotaAccount(user_id=user_id, remaining=0, updated_at=utcnow())
        db.add(account)
    account.remaining += credits
    account.updated_at = utcnow()
    return account.remaining


def consume(db: Session, user_id: int) -> int:
    account = db.get(QuotaAccount, user_id)
    if account is None or account.remaining <= 0:
        raise QuotaError("模拟额度已用完。请在设置中填写自己的密钥，或在商店再次模拟购买。")
    account.remaining -= 1
    account.updated_at = utcnow()
    return account.remaining
