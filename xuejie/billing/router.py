from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from xuejie.billing.service import simulate_purchase, store_view
from xuejie.deps import current_user, get_db, get_settings
from xuejie.models import User

router = APIRouter(prefix="/api/store", tags=["billing"])


class PurchaseIn(BaseModel):
    plan_id: str


@router.get("")
def store(user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    return store_view(db, settings, user)


@router.post("/simulate")
def simulate(body: PurchaseIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    try:
        return simulate_purchase(db, settings, user, body.plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
