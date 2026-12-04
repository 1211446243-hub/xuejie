from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from xuejie.config import Settings
from xuejie.models import SimulatedOrder, User
from xuejie.quota.service import add_credits, get_remaining
from xuejie.security import utcnow

PLANS = [
    {
        "id": "starter",
        "name": "体验次数包",
        "credits": 10,
        "summary": "10 次模型调用",
        "description": "适合先试几套题。成功出题计 1 次；试卷里有简答题且完成了模型评分时，再计 1 次。",
    },
    {
        "id": "standard",
        "name": "练习次数包",
        "credits": 40,
        "summary": "40 次模型调用",
        "description": "适合连续练习。计次规则与体验次数包相同。额度用完后可以再次模拟购买，或改用自己的密钥。",
    },
]

PLAN_MAP = {item["id"]: item for item in PLANS}


def list_orders(db: Session, user_id: int) -> list[dict]:
    rows = db.scalars(
        select(SimulatedOrder).where(SimulatedOrder.user_id == user_id).order_by(SimulatedOrder.id.desc())
    ).all()
    return [
        {
            "id": row.id,
            "plan_id": row.plan_id,
            "plan_name": row.plan_name,
            "credits": row.credits,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def simulate_purchase(db: Session, settings: Settings, user: User, plan_id: str) -> dict:
    plan = PLAN_MAP.get(plan_id)
    if plan is None:
        raise ValueError("没有这个额度方案。")
    ready, message = settings.platform_status()
    if not ready:
        raise PermissionError(message)
    remaining = add_credits(db, user.id, plan["credits"])
    db.add(
        SimulatedOrder(
            user_id=user.id,
            plan_id=plan["id"],
            plan_name=plan["name"],
            credits=plan["credits"],
            created_at=utcnow(),
        )
    )
    db.commit()
    return {
        "ok": True,
        "plan_name": plan["name"],
        "credits": plan["credits"],
        "remaining": remaining,
        "detail": "模拟开通已完成，没有产生真实扣款。之后出题由本机后端使用平台接口，浏览器不会拿到平台密钥。",
    }


def store_view(db: Session, settings: Settings, user: User) -> dict:
    ready, message = settings.platform_status()
    return {
        "platform_configured": ready,
        "platform_message": "" if ready else message,
        "remaining": get_remaining(db, user.id),
        "plans": PLANS,
        "orders": list_orders(db, user.id),
    }
