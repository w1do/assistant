"""Загрузка пакетов модулей из локального каталога и кэша артефактов.

Код модуля импортируется по пути пакета в собственное пространство имён
`ext_modules.<key>`: модули не добавляются в `sys.path`, поэтому две версии одного
пакета не конфликтуют файлами, а имена модулей ядра остаются свободными.
"""

import importlib.util
import logging
import sys
import types
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.errors import ModuleIncompatibleError
from app.core.modules.manifest import MANIFEST_FILENAME, ModuleManifest, load_manifest
from app.core.modules.registry import (
    MODULE_NAMESPACE,
    ModuleRegistry,
    RegisteredModule,
    module_store,
)

logger = logging.getLogger(__name__)


def local_modules_dir(settings: Settings | None = None) -> Path:
    """Каталог локальных пакетов модулей (по умолчанию backend/modules)."""
    return Path((settings or get_settings()).modules_local_dir)


def modules_cache_dir(settings: Settings | None = None) -> Path:
    """Каталог распакованных артефактов GitLab: <cache>/<key>/<version>/."""
    return Path((settings or get_settings()).modules_cache_dir)


def discover_local_modules(settings: Settings | None = None) -> dict[str, Path]:
    """Ключ → корень локального пакета; пакеты без манифеста пропускаются."""
    root = local_modules_dir(settings)
    discovered: dict[str, Path] = {}
    if not root.is_dir():
        return discovered
    for child in sorted(root.iterdir()):
        if not child.is_dir() or not (child / MANIFEST_FILENAME).is_file():
            continue
        try:
            manifest = load_manifest(child, expected_key=child.name)
        except ModuleIncompatibleError as exc:
            logger.warning("Локальный модуль %s пропущен: %s", child.name, exc.message)
            continue
        discovered[manifest.key] = child
    return discovered


def _version_key(version: str) -> tuple[int, ...]:
    """Грубая сортировка версий для выбора самой новой в кэше."""
    parts: list[int] = []
    for chunk in version.split("."):
        digits = "".join(char for char in chunk if char.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def discover_cached_modules(settings: Settings | None = None) -> dict[str, Path]:
    """Ключ → корень самой новой версии модуля из кэша артефактов."""
    root = modules_cache_dir(settings)
    discovered: dict[str, Path] = {}
    if not root.is_dir():
        return discovered
    for key_dir in sorted(root.iterdir()):
        if not key_dir.is_dir():
            continue
        versions = [
            child
            for child in key_dir.iterdir()
            if child.is_dir() and (child / MANIFEST_FILENAME).is_file()
        ]
        if not versions:
            continue
        latest = max(versions, key=lambda path: _version_key(path.name))
        discovered[key_dir.name] = latest
    return discovered


def discover_module_roots(settings: Settings | None = None) -> dict[str, Path]:
    """Все известные пакеты: локальные приоритетнее кэшированных версий."""
    discovered = discover_cached_modules(settings)
    discovered.update(discover_local_modules(settings))
    return discovered


def known_manifests(settings: Settings | None = None) -> dict[str, ModuleManifest]:
    """Манифесты известных пакетов без импорта кода — для описания каталога."""
    manifests: dict[str, ModuleManifest] = {}
    for key, root in discover_module_roots(settings).items():
        try:
            manifests[key] = load_manifest(root, expected_key=key)
        except ModuleIncompatibleError as exc:
            logger.warning("Манифест модуля %s пропущен: %s", key, exc.message)
    return manifests


def import_module_code(manifest: ModuleManifest, root: Path) -> types.ModuleType:
    """Импортирует точку входа модуля как пакет `ext_modules.<key>`."""
    entry = manifest.backend_path(root)
    if not entry.is_file():
        raise ModuleIncompatibleError(
            f"Точка входа backend «{manifest.backend}» не найдена в пакете модуля"
        )
    _ensure_namespace_package()
    module_name = f"{MODULE_NAMESPACE}.{manifest.key}"
    spec = importlib.util.spec_from_file_location(
        module_name,
        entry,
        submodule_search_locations=[str(root)],
    )
    if spec is None or spec.loader is None:
        raise ModuleIncompatibleError(f"Не удалось загрузить модуль «{manifest.key}»")
    module = importlib.util.module_from_spec(spec)
    module.__package__ = module_name
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def _ensure_namespace_package() -> None:
    """Готовит пустое пространство имён `ext_modules` для пакетов модулей."""
    if MODULE_NAMESPACE in sys.modules:
        return
    namespace = types.ModuleType(MODULE_NAMESPACE)
    namespace.__path__ = []  # type: ignore[attr-defined]
    namespace.__doc__ = "Пространство имён внешних модулей assistent"
    sys.modules[MODULE_NAMESPACE] = namespace


def load_module(
    root: Path,
    *,
    expected_key: str | None = None,
    manifest: ModuleManifest | None = None,
    replace: bool = False,
) -> RegisteredModule:
    """Загружает пакет и вызывает его register(registry).

    Повторная загрузка того же ключа возвращает уже зарегистрированный модуль:
    маршруты монтируются при старте процесса, дубли в FastAPI недопустимы.
    """
    manifest = manifest or load_manifest(root, expected_key=expected_key)
    manifest.ensure_compatible()
    existing = module_store.get(manifest.key)
    if existing is not None and not replace:
        return existing
    module = import_module_code(manifest, root)
    register = getattr(module, "register", None)
    if not callable(register):
        raise ModuleIncompatibleError("В точке входа модуля нет функции register(registry)")
    registry = ModuleRegistry(manifest, root)
    register(registry)
    registered = registry.to_module()
    if replace:
        module_store.replace(registered)
    elif not module_store.add(registered):
        return module_store.get(manifest.key) or registered
    logger.info("Модуль «%s» %s загружен из %s", manifest.key, manifest.version, root)
    return registered


def ensure_modules_loaded() -> None:
    """Загружает все известные локально и в кэше модули (идемпотентно)."""
    roots = discover_module_roots()
    for key, root in roots.items():
        try:
            load_module(root, expected_key=key)
        except Exception:  # битый пакет не должен ронять приложение целиком
            logger.exception("Модуль «%s» не загружен", key)
