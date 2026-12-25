"""Creates (or finds) a demo merchant and prints its ID. Run: python -m app.scripts.create_demo_merchant"""
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Merchant

with SessionLocal() as db:
    merchant = db.scalar(select(Merchant).where(Merchant.email == "demo@teko.local"))
    if not merchant:
        # "!" is not a real password hash, so nobody can log in with this account.
        merchant = Merchant(name="Demo Store", email="demo@teko.local", password_hash="!")
        db.add(merchant)
        db.commit()
    print(f"Merchant ID: {merchant.id}")
