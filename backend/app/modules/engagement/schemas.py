"""Схемы пользователей бота, тегов и рассылок."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.shared.enums import BroadcastStatus
from app.shared.schemas import APIModel

MAX_TAG_LENGTH = 32
MAX_MANUAL_TAGS = 20


def normalize_tags(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        for part in str(value).split(","):
            tag = part.strip().lower()[:MAX_TAG_LENGTH]
            if tag and tag not in result:
                result.append(tag)
    return result[:MAX_MANUAL_TAGS]


class BotUserRead(APIModel):
    id: UUID
    telegram_user_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    language_code: str | None = None
    tags: list[str] = Field(default_factory=list)
    tags_manual: list[str] = Field(default_factory=list)
    is_blocked: bool
    messages_count: int
    first_seen_at: datetime
    last_message_at: datetime | None = None
    last_reactivation_at: datetime | None = None


class BotUserList(APIModel):
    items: list[BotUserRead] = Field(default_factory=list)
    total: int


class BotUserTagsUpdate(APIModel):
    tags_manual: list[str] = Field(default_factory=list, max_length=MAX_MANUAL_TAGS)

    @field_validator("tags_manual")
    @classmethod
    def _normalize(cls, value: list[str]) -> list[str]:
        return normalize_tags(value)


class TagCount(APIModel):
    tag: str
    count: int


class BroadcastCreate(APIModel):
    tag: str | None = Field(default=None, max_length=64)
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("tag")
    @classmethod
    def _normalize_tag(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()[:64]
        return value or None


class BroadcastRead(APIModel):
    id: UUID
    assistant_id: UUID
    tag: str | None = None
    text: str
    status: BroadcastStatus
    total: int
    sent: int
    failed: int
    blocked: int
    created_by_id: UUID | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


def bot_user_read(bot_user) -> BotUserRead:
    return BotUserRead(
        id=bot_user.id,
        telegram_user_id=bot_user.telegram_user_id,
        username=bot_user.username,
        first_name=bot_user.first_name,
        last_name=bot_user.last_name,
        language_code=bot_user.language_code,
        tags=list(bot_user.tags or []),
        tags_manual=list(bot_user.tags_manual or []),
        is_blocked=bot_user.is_blocked,
        messages_count=bot_user.messages_count,
        first_seen_at=bot_user.first_seen_at,
        last_message_at=bot_user.last_message_at,
        last_reactivation_at=bot_user.last_reactivation_at,
    )


def broadcast_read(broadcast) -> BroadcastRead:
    return BroadcastRead(
        id=broadcast.id,
        assistant_id=broadcast.assistant_id,
        tag=broadcast.tag,
        text=broadcast.text,
        status=broadcast.status,
        total=broadcast.total,
        sent=broadcast.sent,
        failed=broadcast.failed,
        blocked=broadcast.blocked,
        created_by_id=broadcast.created_by_id,
        started_at=broadcast.started_at,
        finished_at=broadcast.finished_at,
        created_at=broadcast.created_at,
    )
