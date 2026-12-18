"""Схемы аутентификации."""

from uuid import UUID

from pydantic import EmailStr, Field

from app.modules.users.schemas import UserRead
from app.shared.enums import Role
from app.shared.schemas import APIModel


class RegisterRequest(APIModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)


class LoginRequest(APIModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False


class ConfirmEmailRequest(APIModel):
    token: str = Field(min_length=8, max_length=200)


class ConfirmEmailResponse(APIModel):
    email: EmailStr
    is_email_confirmed: bool = True


class ResendConfirmationRequest(APIModel):
    email: EmailStr


class ResendConfirmationResponse(APIModel):
    status: str = "sent"
    email: EmailStr


class TokenResponse(APIModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead


class MembershipInfo(APIModel):
    workspace_id: UUID
    workspace_name: str
    role: Role


class CurrentUserRead(UserRead):
    memberships: list[MembershipInfo] = Field(default_factory=list)
