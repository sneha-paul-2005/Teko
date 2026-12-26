from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Teko"
    environment: str = "development"

    database_url: str = "postgresql+psycopg2://teko:teko@localhost:5432/teko"

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    groq_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    email_api_key: str = ""
    email_from: str = "recovery@example.com"

    secret_key: str = "change-me"

    scheduler_enabled: bool = True
    scheduler_minutes: int = 5

    model_config = SettingsConfigDict(env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"), extra="ignore")


settings = Settings()
