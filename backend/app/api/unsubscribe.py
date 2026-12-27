"""Opt-out link used in every email. Opening it only shows a button, because mail scanners open links."""
import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import AuditLog, Customer
from app.models.enums import AuditActor, AuditStage
from app.services.email import unsubscribe_token

router = APIRouter(prefix="/unsubscribe", tags=["unsubscribe"])


def _customer(db: Session, customer_id: uuid.UUID, token: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if not hmac.compare_digest(token.encode(), unsubscribe_token(customer_id).encode()) or not customer:
        raise HTTPException(404, "This link is not valid")
    return customer


@router.get("/{customer_id}/{token}", response_class=HTMLResponse)
def confirm_page(customer_id: uuid.UUID, token: str, db: Session = Depends(get_db)):
    _customer(db, customer_id, token)
    return '<p>Stop payment reminders?</p><form method="post"><button>Yes, stop them</button></form>'


@router.post("/{customer_id}/{token}", response_class=HTMLResponse)
def opt_out(customer_id: uuid.UUID, token: str, db: Session = Depends(get_db)):
    customer = _customer(db, customer_id, token)
    if not customer.opted_out:
        customer.opted_out = True
        db.add(AuditLog(merchant_id=customer.merchant_id, stage=AuditStage.human, actor=AuditActor.human,
                        decision="opted_out", reason="Customer used the unsubscribe link",
                        details={"customer_id": str(customer.id)}))
        db.commit()
    return "<p>Done. You will not get any more reminders.</p>"
