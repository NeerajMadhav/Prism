"""Auth request/response schemas."""

import re
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


def _validate_password(v: str) -> str:
    # bcrypt ignores everything after 72 bytes, so a longer password would be weaker than it looks.
    if len(v.encode()) > 72:
        raise ValueError("Password must be at most 72 bytes long")
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters")
    if not re.search(r"[A-Z]", v):
        raise ValueError("Password must contain an uppercase letter")
    if not re.search(r"\d", v):
        raise ValueError("Password must contain a number")
    if not re.search(r"[^A-Za-z0-9]", v):
        raise ValueError("Password must contain a special character")
    return v


class SignupRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str
    org_name: str = Field(min_length=1, max_length=200)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class VerifyEmailRequest(BaseModel):
    user_id: UUID
    token: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=1024)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class ResetPasswordRequest(BaseModel):
    user_id: UUID
    token: str = Field(min_length=1, max_length=256)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)


class UpdateProfileRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    avatar_url: str | None = Field(default=None, max_length=2048, pattern=r"^https://")


class ResendVerificationRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str


class MessageResponse(BaseModel):
    message: str
