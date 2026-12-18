"""Схемы публичного API ассистента и управления ключами."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.modules.orchestrator.dto import AssistantReplyDTO
from app.modules.public_api.scopes import normalize_scopes
from app.shared.enums import RequestStatus
from app.shared.schemas import APIModel

PublicChannel = Literal["api", "avito", "max"]


class PublicQueryRequest(APIModel):
    """Запрос к ассистенту: ключ первичен, assistant_id только подтверждает адресата."""

    assistant_id: UUID
    message: str = Field(min_length=1, max_length=4000)
    external_user_id: str = Field(min_length=1, max_length=255)
    channel: PublicChannel = "api"

    model_config = APIModel.model_config | {
        "json_schema_extra": {
            "examples": [
                {
                    "assistant_id": "3f1c2b9a-6d54-4f2b-9c31-0a1b2c3d4e5f",
                    "message": "Сколько идёт доставка в Казань?",
                    "external_user_id": "avito-user-42",
                    "channel": "avito",
                }
            ]
        }
    }

    @field_validator("message", "external_user_id")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Поле не может быть пустым")
        return value


class PublicTaskAccepted(APIModel):
    task_id: UUID
    status: RequestStatus


class PublicTaskError(APIModel):
    code: str
    message: str


class PublicTaskStatus(APIModel):
    task_id: UUID
    status: RequestStatus
    reply: AssistantReplyDTO | None = None
    error: PublicTaskError | None = None


class ApiKeyRead(APIModel):
    """Ключ в карточке ассистента: значение не возвращается, только маска."""

    id: UUID
    masked: str
    prefix: str
    last4: str
    scopes: list[str]
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class ApiKeyCreated(ApiKeyRead):
    """Полное значение ключа: показывается один раз при генерации или перевыпуске."""

    key: str


class ApiKeyCreate(APIModel):
    """Права нового ключа; без списка ключ получает полный набор."""

    scopes: list[str] | None = None

    @field_validator("scopes")
    @classmethod
    def _normalize_scopes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_scopes(value)


class ApiKeyRotate(ApiKeyCreate):
    """Права при перевыпуске; без списка остаются права текущего ключа."""
