"""61 (47 E): the employee's assistant cards on their Home (services/my_cards.py).

  GET  /api/my-cards              the signed-in person's cards
  POST /api/my-cards/dismiss      {key}: "Not Now"
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.services import my_cards

router = APIRouter(prefix="/my-cards", tags=["My cards"])


@router.get("")
def list_cards(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"cards": my_cards.cards(db, user)}


class DismissIn(BaseModel):
    key: str = Field(min_length=3, max_length=80, pattern=r"^[a-z]+:[A-Za-z0-9_:\-]+$")


@router.post("/dismiss")
def dismiss_card(payload: DismissIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    my_cards.dismiss(db, user, payload.key)
    return {"ok": True}
