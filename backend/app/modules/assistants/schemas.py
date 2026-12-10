"""Схемы ассистента."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.shared.enums import AssistantLanguage, AssistantTone, WebhookStatus
from app.shared.schemas import APIModel

MAX_TOPIC_SCOPE = 500
MAX_BLOCKED_TOPICS = 20
MAX_BLOCKED_TOPIC_LENGTH = 64
MAX_SYSTEM_PROMPT = 10000


def clean_blocked_topics(value: list[str] | None) -> list[str] | None:
    """Запретные темы без пустых значений и повторов; порядок сохраняется."""
    if value is None:
        return None
    cleaned: list[str] = []
    for topic in value:
        topic = topic.strip()
        if not topic:
            raise ValueError("Запретная тема не может быть пустой")
        if len(topic) > MAX_BLOCKED_TOPIC_LENGTH:
            raise ValueError(f"Запретная тема длиннее {MAX_BLOCKED_TOPIC_LENGTH} символов")
        if topic not in cleaned:
            cleaned.append(topic)
    if len(cleaned) > MAX_BLOCKED_TOPICS:
        raise ValueError(f"Запретных тем не больше {MAX_BLOCKED_TOPICS}")
    return cleaned


class AssistantCreate(APIModel):
    name: str = Field(min_length=1, max_length=255)
    system_prompt: str = Field(default="", max_length=MAX_SYSTEM_PROMPT)
    tone: AssistantTone = AssistantTone.NEUTRAL
    language: AssistantLanguage = AssistantLanguage.AUTO
    admin_ids: list[int] = Field(default_factory=list, max_length=100)
    bot_token: str | None = Field(default=None, max_length=200)
    reactivation_enabled: bool = False
    reactivation_days: int = Field(default=14, ge=1, le=365)
    reactivation_text: str | None = Field(default=None, max_length=4000)
    strict_mode: bool = True
    topic_scope: str | None = Field(default=None, max_length=MAX_TOPIC_SCOPE)
    blocked_topics: list[str] = Field(default_factory=list, max_length=MAX_BLOCKED_TOPICS)

    @field_validator("topic_scope")
    @classmethod
    def _strip_topic_scope(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("blocked_topics")
    @classmethod
    def _clean_blocked_topics(cls, value: list[str]) -> list[str]:
        return clean_blocked_topics(value) or []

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
    system_prompt: str | None = Field(default=None, max_length=MAX_SYSTEM_PROMPT)
    tone: AssistantTone | None = None
    language: AssistantLanguage | None = None
    admin_ids: list[int] | None = Field(default=None, max_length=100)
    bot_token: str | None = Field(default=None, max_length=200)
    api_enabled: bool | None = None
    reactivation_enabled: bool | None = None
    reactivation_days: int | None = Field(default=None, ge=1, le=365)
    reactivation_text: str | None = Field(default=None, max_length=4000)
    strict_mode: bool | None = None
    topic_scope: str | None = Field(default=None, max_length=MAX_TOPIC_SCOPE)
    blocked_topics: list[str] | None = Field(default=None, max_length=MAX_BLOCKED_TOPICS)

    @field_validator("topic_scope")
    @classmethod
    def _strip_topic_scope(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("blocked_topics")
    @classmethod
    def _clean_blocked_topics(cls, value: list[str] | None) -> list[str] | None:
        return clean_blocked_topics(value)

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
    strict_mode: bool = True
    topic_scope: str | None = None
    blocked_topics: list[str] = Field(default_factory=list)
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
