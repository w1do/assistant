"""Схемы запросов и ответов Workspace."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import EmailStr, Field, field_validator

from app.shared.enums import Role
from app.shared.schemas import APIModel


class WorkspaceCreate(APIModel):
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Название не может быть пустым")
        return value


class WorkspaceUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    llm_api_key: str | None = Field(default=None, max_length=500)
    llm_chat_base_url: str | None = Field(default=None, max_length=500)
    llm_chat_model: str | None = Field(default=None, max_length=200)
    llm_chat_api_key: str | None = Field(default=None, max_length=500)
    llm_embedding_provider: Literal["openai", "ollama"] | None = None
    llm_embedding_base_url: str | None = Field(default=None, max_length=500)
    llm_embedding_model: str | None = Field(default=None, max_length=200)
    llm_embedding_api_key: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _strip_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Название не может быть пустым")
        return value


class WorkspaceListItem(APIModel):
    id: UUID
    name: str
    slug: str
    role: Role
    created_at: datetime


class LLMDefaultsRead(APIModel):
    """Эффективные глобальные значения LLM без переопределений Workspace (read-only)."""

    chat_base_url: str
    chat_model: str
    embedding_provider: str
    embedding_base_url: str
    embedding_model: str


class WorkspaceDetail(APIModel):
    id: UUID
    name: str
    slug: str
    role: Role
    llm_api_key_masked: str | None = None
    llm_chat_base_url: str | None = None
    llm_chat_model: str | None = None
    llm_chat_api_key_masked: str | None = None
    llm_embedding_provider: str | None = None
    llm_embedding_base_url: str | None = None
    llm_embedding_model: str | None = None
    llm_embedding_api_key_masked: str | None = None
    llm_defaults: LLMDefaultsRead
    embedding_index_model: str | None = None
    embedding_index_dim: int | None = None
    embedding_reindex_required: bool = False
    created_at: datetime
    updated_at: datetime


class MemberItem(APIModel):
    user_id: UUID
    email: EmailStr
    full_name: str
    role: Role
    created_at: datetime


class InviteCreate(APIModel):
    email: EmailStr
    role: Role

    @field_validator("role")
    @classmethod
    def _check_role(cls, value: Role) -> Role:
        if value not in (Role.ADMIN, Role.EDITOR):
            raise ValueError("Пригласить можно только с ролью admin или editor")
        return value


class InviteRead(APIModel):
    id: UUID
    email: EmailStr
    role: Role
    expires_at: datetime


class InviteCreated(InviteRead):
    """Токен возвращается при создании, чтобы приглашение работало и без SMTP."""

    token: str


class InvitePublic(APIModel):
    """Публичная карточка приглашения для экрана принятия."""

    workspace_name: str
    email: EmailStr
    role: Role
    expires_at: datetime
    status: Literal["pending", "accepted", "expired"]


class InviteAcceptRead(APIModel):
    workspace_id: UUID
    role: Role
