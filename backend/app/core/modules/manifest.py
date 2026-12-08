"""Манифест модуля: контракт пакета и проверка совместимости с ядром.

Манифест — единственная точка, по которой ядро узнаёт о модуле до загрузки кода:
имя, версия, версия контракта `core_api`, точки входа backend/frontend, каталог
миграций и типы нод сценария. Незнакомая версия контракта или путь за пределы
пакета отклоняются до импорта кода модуля.
"""

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.errors import ModuleIncompatibleError

MANIFEST_FILENAME = "manifest.json"
# Версия контракта ядра: модуль требует `core_api` не выше этой.
CORE_API_VERSION = 1

MODULE_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
NODE_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
MAX_DESCRIPTION_LENGTH = 1000


class ModuleManifest(BaseModel):
    """Описание пакета модуля; все пути относительны корня пакета."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=MAX_DESCRIPTION_LENGTH)
    version: str = Field(min_length=5, max_length=32)
    core_api: int = Field(default=CORE_API_VERSION, ge=1)
    # Файл Python с функцией register(registry), например "backend/module.py".
    backend: str = Field(min_length=1, max_length=255)
    # Каталог Alembic модуля относительно корня пакета.
    migrations: str | None = Field(default=None, max_length=255)
    scenario_nodes: list[str] = Field(default_factory=list)
    # Ключ фронтенд-части: frontend/src/modules/<key>.
    frontend: str | None = Field(default=None, max_length=64)
    permissions: list[str] = Field(default_factory=list)

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        if not MODULE_KEY_PATTERN.match(value):
            raise ValueError("Ключ модуля: латиница в нижнем регистре, цифры и «_»")
        return value

    @field_validator("version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        if not SEMVER_PATTERN.match(value):
            raise ValueError("Версия модуля должна быть в формате semver, например 1.0.0")
        return value

    @field_validator("backend", "migrations")
    @classmethod
    def _check_relative_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _safe_relative_path(value)

    @field_validator("scenario_nodes")
    @classmethod
    def _check_node_types(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        for node_type in value:
            if not NODE_TYPE_PATTERN.match(node_type):
                raise ValueError(f"Тип ноды «{node_type}»: латиница в нижнем регистре, цифры и «_»")
            if node_type in seen:
                raise ValueError(f"Тип ноды «{node_type}» указан дважды")
            seen.add(node_type)
        return value

    def ensure_compatible(self) -> None:
        """Отклоняет модуль, требующий более нового контракта ядра."""
        if self.core_api > CORE_API_VERSION:
            raise ModuleIncompatibleError(
                f"Модуль «{self.key}» требует core_api {self.core_api}, "
                f"ядро поддерживает {CORE_API_VERSION}"
            )

    def backend_path(self, root: Path) -> Path:
        return root / PurePosixPath(self.backend)

    def migrations_path(self, root: Path) -> Path | None:
        if self.migrations is None:
            return None
        return root / PurePosixPath(self.migrations)


def _safe_relative_path(value: str) -> str:
    """Путь внутри пакета: без абсолютных путей, «..» и обратных слешей."""
    if not value.strip() or value.startswith(("/", "\\")) or "\\" in value:
        raise ValueError(f"Путь «{value}» должен быть относительным путём пакета")
    parts = PurePosixPath(value).parts
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"Путь «{value}» выходит за пределы пакета модуля")
    return value


def parse_manifest(payload: Any, *, expected_key: str | None = None) -> ModuleManifest:
    """Разбирает манифест и сверяет ключ с ожидаемым (имя проекта или каталога)."""
    if not isinstance(payload, dict):
        raise ModuleIncompatibleError("Манифест модуля должен быть JSON-объектом")
    try:
        manifest = ModuleManifest.model_validate(payload)
    except ValidationError as exc:
        raise ModuleIncompatibleError(
            "Манифест модуля не прошёл проверку", details=exc.errors(include_url=False)
        ) from exc
    if expected_key is not None and manifest.key != expected_key:
        raise ModuleIncompatibleError(
            f"Ключ манифеста «{manifest.key}» не совпадает с ожидаемым «{expected_key}»"
        )
    return manifest


def load_manifest(root: Path, *, expected_key: str | None = None) -> ModuleManifest:
    """Читает manifest.json из корня пакета модуля."""
    path = root / MANIFEST_FILENAME
    if not path.is_file():
        raise ModuleIncompatibleError(f"В пакете модуля нет {MANIFEST_FILENAME}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ModuleIncompatibleError(f"{MANIFEST_FILENAME} не читается: {exc}") from exc
    return parse_manifest(payload, expected_key=expected_key)
