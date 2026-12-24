from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Teko"
    environment: str = "development"

    database_url: str = "postgresql+psycopg2://teko:teko@localhost:5432/teko"

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    groq_api_key: str = ""
    gemini_api_key: str = ""
    email_api_key: str = ""
    email_from: str = "recovery@example.com"

    secret_key: str = "change-me"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
