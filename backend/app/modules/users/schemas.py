"""Схемы пользователя."""

from uuid import UUID

from pydantic import EmailStr

from app.shared.schemas import APIModel


class UserRead(APIModel):
    id: UUID
    email: EmailStr
    full_name: str
    is_superadmin: bool
    is_email_confirmed: bool
