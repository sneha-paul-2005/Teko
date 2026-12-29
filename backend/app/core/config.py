from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Teko"
    environment: str = "development"

    database_url: str = "postgresql+psycopg2://teko:teko@localhost:5432/teko"

    @field_validator("database_url")
    @classmethod
    def use_installed_driver(cls, url: str) -> str:
        # Hosts give "postgresql://..."; newer SQLAlchemy would then look for a driver we do not install
        url = url.strip()
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg2://" + url[len(prefix):]
        return url

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    groq_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    email_api_key: str = ""
    email_from: str = "recovery@example.com"
    email_mode: str = "simulate"  # simulate, test or live
    email_app_password: str = ""
    email_test_to: str = ""
    email_daily_limit: int = 10
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    public_url: str = "http://localhost:8000"

    secret_key: str = "change-me"

    scheduler_enabled: bool = True
    allow_signup: bool = True  # turn off on a public demo so strangers cannot use your email account
    scheduler_minutes: int = 5

    model_config = SettingsConfigDict(env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"), extra="ignore")


settings = Settings()
