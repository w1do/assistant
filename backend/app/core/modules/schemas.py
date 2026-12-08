"""Схемы API модульной системы."""

from datetime import datetime
from typing import Any

from pydantic import Field

from app.shared.enums import ModuleSource, ModuleStatus
from app.shared.schemas import APIModel


class InstalledModuleRead(APIModel):
    """Состояние установки модуля на проект."""

    version: str
    status: ModuleStatus
    error: str | None = None
    installed_at: datetime
    updated_at: datetime


class ModuleCatalogRead(APIModel):
    """Карточка модуля в каталоге панели."""

    key: str
    name: str
    description: str
    source: ModuleSource
    available_version: str
    core_api: int
    frontend: str | None = None
    scenario_nodes: list[str] = Field(default_factory=list)
    installed: InstalledModuleRead | None = None


class ModuleInstallRequest(APIModel):
    """Установка модуля: без версии берётся последняя из каталога."""

    version: str | None = Field(default=None, max_length=32)


class AssistantModuleRead(APIModel):
    """Модуль в карточке ассистента: тумблер включения и настройки."""

    key: str
    name: str
    enabled: bool
    settings: dict[str, Any] = Field(default_factory=dict)
    frontend: str | None = None
    scenario_nodes: list[str] = Field(default_factory=list)


class AssistantModuleUpdate(APIModel):
    """Тумблер и настройки модуля у ассистента."""

    enabled: bool
    settings: dict[str, Any] | None = None
