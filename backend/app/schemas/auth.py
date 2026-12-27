import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        name, _, domain = value.partition("@")
        if not name or "." not in domain or " " in value:
            raise ValueError("Enter a valid email address")
        return value


class Signup(Credentials):
    name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MerchantOut(BaseModel):
    """What a merchant may see about their own account. Never the password hash or secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    policy: dict
