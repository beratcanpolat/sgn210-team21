import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

Locale = Literal["en", "tr"]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class RegisterInput(StrictInput):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    password_confirmation: str = Field(min_length=1, max_length=128)
    preferred_locale: Locale = "en"
    privacy_notice_id: uuid.UUID
    privacy_notice_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    privacy_notice_acknowledged: Literal[True]

    @model_validator(mode="after")
    def full_name_has_visible_content(self):
        if not self.full_name.strip():
            raise ValueError("full_name_required")
        return self

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.password_confirmation:
            raise ValueError("password_confirmation_mismatch")
        return self


class EmailCodeInput(StrictInput):
    email: EmailStr
    code: str = Field(pattern=r"^[0-9]{6}$")


class EmailOnlyInput(StrictInput):
    email: EmailStr


class LoginInput(StrictInput):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordResetInput(StrictInput):
    email: EmailStr
    reset_code: str = Field(min_length=32, max_length=200)
    new_password: str = Field(min_length=12, max_length=128)
    password_confirmation: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.password_confirmation:
            raise ValueError("password_confirmation_mismatch")
        return self


class LocaleInput(StrictInput):
    preferred_locale: Locale


class PrivacyRequestInput(StrictInput):
    request_type: Literal["access", "correction", "deletion", "account_closure", "other"]

