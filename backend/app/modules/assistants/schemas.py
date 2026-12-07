"""Схемы ассистента."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.shared.enums import AssistantLanguage, AssistantTone, WebhookStatus
from app.shared.schemas import APIModel


class AssistantCreate(APIModel):
    name: str = Field(min_length=1, max_length=255)
    system_prompt: str = Field(default="", max_length=20000)
    tone: AssistantTone = AssistantTone.NEUTRAL
    language: AssistantLanguage = AssistantLanguage.AUTO
    admin_ids: list[int] = Field(default_factory=list, max_length=100)
    bot_token: str | None = Field(default=None, max_length=200)
    reactivation_enabled: bool = False
    reactivation_days: int = Field(default=14, ge=1, le=365)
    reactivation_text: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Имя не может быть пустым")
        return value

    @field_validator("admin_ids")
    @classmethod
    def _check_admin_ids(cls, value: list[int]) -> list[int]:
        if any(admin_id <= 0 for admin_id in value):
            raise ValueError("ID администраторов должны быть положительными")
        return sorted(set(value))


class AssistantUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    system_prompt: str | None = Field(default=None, max_length=20000)
    tone: AssistantTone | None = None
    language: AssistantLanguage | None = None
    admin_ids: list[int] | None = Field(default=None, max_length=100)
    bot_token: str | None = Field(default=None, max_length=200)
    api_enabled: bool | None = None
    reactivation_enabled: bool | None = None
    reactivation_days: int | None = Field(default=None, ge=1, le=365)
    reactivation_text: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Имя не может быть пустым")
        return value

    @field_validator("admin_ids")
    @classmethod
    def _check_admin_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(admin_id <= 0 for admin_id in value):
            raise ValueError("ID администраторов должны быть положительными")
        return sorted(set(value))


class AssistantRead(APIModel):
    id: UUID
    workspace_id: UUID
    name: str
    avatar_url: str | None = None
    bot_username: str | None = None
    telegram_bot_id: int | None = None
    bot_token_masked: str | None = None
    admin_ids: list[int] = Field(default_factory=list)
    system_prompt: str
    tone: AssistantTone
    language: AssistantLanguage
    is_active: bool
    api_enabled: bool
    webhook_status: WebhookStatus
    webhook_error: str | None = None
    reactivation_enabled: bool
    reactivation_days: int
    reactivation_text: str | None = None
    documents_count: int = 0
    created_at: datetime
    updated_at: datetime


class ValidateBotTokenRequest(APIModel):
    bot_token: str = Field(min_length=10, max_length=200)


class ValidateBotTokenResponse(APIModel):
    ok: bool
    bot_username: str | None = None
    bot_id: int | None = None
    error: str | None = None
