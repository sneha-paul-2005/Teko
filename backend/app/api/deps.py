"""Who is calling? Every private route depends on current_merchant and filters by its ID."""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import read_token
from app.models import Merchant

bearer = HTTPBearer(auto_error=False)


def signing_secret() -> str:
    # With a weak or default secret anyone could forge a login, so refuse to work
    if len(settings.secret_key) < 32:
        raise HTTPException(503, "SECRET_KEY must be at least 32 characters")
    return settings.secret_key


def current_merchant(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> Merchant:
    merchant_id = read_token(credentials.credentials, signing_secret()) if credentials else None
    merchant = db.get(Merchant, merchant_id) if merchant_id else None
    if not merchant or not merchant.is_active:
        raise HTTPException(401, "Please log in", headers={"WWW-Authenticate": "Bearer"})
    return merchant
