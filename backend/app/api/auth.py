"""Merchant signup and login."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_merchant, signing_secret
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_token, hash_password, verify_password
from app.models import Merchant
from app.schemas.auth import Credentials, MerchantOut, Signup, Token

router = APIRouter(prefix="/auth", tags=["auth"])
# Checked when the email is unknown, so both kinds of failed login take about the same time
DUMMY_HASH = hash_password("not-a-real-password")


@router.post("/signup", response_model=Token, status_code=201)
def signup(data: Signup, db: Session = Depends(get_db)):
    if not settings.allow_signup:
        raise HTTPException(403, "New accounts are closed on this server")
    secret = signing_secret()
    merchant = Merchant(name=data.name.strip(), email=data.email, password_hash=hash_password(data.password))
    db.add(merchant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email already exists")
    return Token(access_token=create_token(merchant.id, secret))


@router.post("/login", response_model=Token)
def login(data: Credentials, db: Session = Depends(get_db)):
    secret = signing_secret()
    merchant = db.scalar(select(Merchant).where(Merchant.email == data.email))
    correct = verify_password(data.password, merchant.password_hash if merchant else DUMMY_HASH)
    if not (merchant and correct and merchant.is_active):
        raise HTTPException(401, "Wrong email or password")
    return Token(access_token=create_token(merchant.id, secret))


@router.get("/me", response_model=MerchantOut)
def me(merchant: Merchant = Depends(current_merchant)):
    return merchant
