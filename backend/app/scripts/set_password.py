"""Sets a merchant's password, for example for the demo merchant that has none.
Run: python -m app.scripts.set_password demo@teko.local
"""
import getpass
import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Merchant

if len(sys.argv) != 2:
    sys.exit("Usage: python -m app.scripts.set_password <email>")
with SessionLocal() as db:
    merchant = db.scalar(select(Merchant).where(Merchant.email == sys.argv[1].lower()))
    if not merchant:
        sys.exit("No merchant with that email")
    password = getpass.getpass("New password (at least 8 characters, hidden while typing): ")
    if len(password) < 8:
        sys.exit("Too short")
    merchant.password_hash = hash_password(password)
    db.commit()
print("Password saved")
