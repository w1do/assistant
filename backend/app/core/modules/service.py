"""Сервис модульной системы: каталог, установка на проект и тумблеры ассистента.

Установка идёт на проект целиком: строка installed_modules фиксирует версию, источник
и статус. Включение — отдельная строка assistant_modules у каждого ассистента.
Выключение и удаление статуса данные модуля не трогают: таблицы модуля остаются.
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ModuleMigrationError, ModuleNotInstalledError
from app.core.modules import loader, migrate, sources
from app.core.modules.manifest import ModuleManifest, load_manifest
from app.core.modules.models import AssistantModule, InstalledModule
from app.core.modules.registry import InstallContext, RegisteredModule, module_store
from app.modules.assistants.models import Assistant
from app.modules.audit.service import record_audit
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import ModuleStatus
from app.shared.time import utcnow

logger = logging.getLogger(__name__)


async def installed_modules(
    session: AsyncSession, workspace_id: UUID
) -> dict[str, InstalledModule]:
    """Установленные модули проекта по ключу."""
    rows = await session.scalars(
        select(InstalledModule).where(InstalledModule.workspace_id == workspace_id)
    )
    return {row.module_key: row for row in rows}


async def installed_or_raise(
    session: AsyncSession, workspace_id: UUID, module_key: str
) -> InstalledModule:
    """Установленный модуль проекта; иначе 409 module_not_installed."""
    installed = await session.scalar(
        select(InstalledModule).where(
            InstalledModule.workspace_id == workspace_id,
            InstalledModule.module_key == module_key,
        )
    )
    if installed is None or installed.status is not ModuleStatus.INSTALLED:
        raise ModuleNotInstalledError(f"Модуль «{module_key}» не установлен на проект")
    return installed


def manifest_for(module_key: str, settings: Settings | None = None) -> ModuleManifest | None:
    """Манифест известного модуля: из реестра процесса или из пакета на диске."""
    registered = module_store.get(module_key)
    if registered is not None:
        return registered.manifest
    return loader.known_manifests(settings).get(module_key)


async def catalog_cards(
    session: AsyncSession,
    workspace: Workspace,
    *,
    settings: Settings | None = None,
    client=None,
) -> list[tuple[sources.CatalogEntry, InstalledModule | None]]:
    """Каталог источников вместе с состоянием установки на проект."""
    entries = await sources.available_catalog(settings, client)
    installed = await installed_modules(session, workspace.id)
    return [(entry, installed.get(entry.key)) for entry in entries]


async def module_card(
    session: AsyncSession,
    workspace: Workspace,
    module_key: str,
    *,
    settings: Settings | None = None,
    client=None,
) -> tuple[sources.CatalogEntry, InstalledModule | None]:
    """Карточка одного модуля каталога; неизвестный ключ даёт module_not_found."""
    cards = await catalog_cards(session, workspace, settings=settings, client=client)
    entry = next((item for item, _ in cards if item.key == module_key), None)
    if entry is None:
        entry = await sources.resolve_entry(module_key, settings=settings, client=client)
    installed = await installed_modules(session, workspace.id)
    return entry, installed.get(module_key)


async def install_module(
    session: AsyncSession,
    workspace: Workspace,
    module_key: str,
    *,
    version: str | None = None,
    settings: Settings | None = None,
    client=None,
    actor: User | None = None,
) -> InstalledModule:
    """Устанавливает или обновляет модуль на проект.

    Повторная установка той же версии идемпотентна, новая версия проходит миграции
    модуля. Ошибка установки фиксируется в статусе failed с текстом ошибки.
    """
    settings = settings or get_settings()
    entry = await sources.resolve_entry(
        module_key, version=version, settings=settings, client=client
    )
    root = await sources.download_artifact(entry, settings=settings, client=client)
    manifest = load_manifest(root, expected_key=module_key)
    manifest.ensure_compatible()

    installed = await session.scalar(
        select(InstalledModule).where(
            InstalledModule.workspace_id == workspace.id,
            InstalledModule.module_key == module_key,
        )
    )
    previous_version = (
        installed.version
        if installed is not None and installed.status is ModuleStatus.INSTALLED
        else None
    )
    if installed is not None and installed.version == manifest.version:
        if installed.status is ModuleStatus.INSTALLED:
            return installed

    if installed is None:
        installed = InstalledModule(workspace_id=workspace.id, module_key=module_key)
        session.add(installed)
    installed.version = manifest.version
    installed.source = entry.source
    installed.status = ModuleStatus.INSTALLING
    installed.error = None
    await session.commit()

    try:
        registered = loader.load_module(root, expected_key=module_key, manifest=manifest)
        migrations_dir = manifest.migrations_path(root)
        if migrations_dir is not None:
            try:
                await migrate.apply_module_migrations_async(module_key, migrations_dir)
            except AppError:
                raise
            except Exception as exc:
                raise ModuleMigrationError(
                    f"Не удалось применить миграции модуля «{module_key}»: {exc}"
                ) from exc
        await _run_install_hook(
            registered,
            session,
            workspace,
            version=manifest.version,
            previous_version=previous_version,
        )
    except Exception as exc:
        installed.status = ModuleStatus.FAILED
        installed.error = str(exc)[:500]
        await session.commit()
        logger.exception("Установка модуля «%s» не удалась", module_key)
        raise

    installed.status = ModuleStatus.INSTALLED
    installed.installed_at = utcnow()
    installed.error = None
    record_audit(
        session,
        actor=actor,
        workspace_id=workspace.id,
        action="module.installed",
        target_type="module",
        target_id=module_key,
        details={
            "module_key": module_key,
            "version": manifest.version,
            "previous_version": previous_version,
        },
    )
    await session.commit()
    logger.info("Модуль «%s» %s установлен в проект %s", module_key, manifest.version, workspace.id)
    return installed


async def _run_install_hook(
    registered: RegisteredModule,
    session: AsyncSession,
    workspace: Workspace,
    *,
    version: str,
    previous_version: str | None,
) -> None:
    hook = registered.on_install
    if hook is None:
        return
    await hook(
        InstallContext(
            session=session,
            workspace=workspace,
            module_key=registered.key,
            version=version,
            previous_version=previous_version,
        )
    )


async def uninstall_module(
    session: AsyncSession,
    workspace: Workspace,
    module_key: str,
    *,
    actor: User | None = None,
) -> InstalledModule:
    """Снимает модуль с проекта: статус uninstalled, данные и таблицы остаются."""
    installed = await installed_or_raise(session, workspace.id, module_key)
    installed.status = ModuleStatus.UNINSTALLED
    installed.error = None
    record_audit(
        session,
        actor=actor,
        workspace_id=workspace.id,
        action="module.uninstalled",
        target_type="module",
        target_id=module_key,
        details={"module_key": module_key, "version": installed.version},
    )
    await session.commit()
    return installed


async def assistant_modules(
    session: AsyncSession, assistant: Assistant
) -> list[tuple[str, bool, dict]]:
    """Установленные на проект модули и их состояние у ассистента.

    Модуль без строки assistant_modules показывается выключенным: панель включает
    его тумблером, строка создаётся при первом переключении.
    """
    installed = await installed_modules(session, assistant.workspace_id)
    rows = await session.scalars(
        select(AssistantModule).where(AssistantModule.assistant_id == assistant.id)
    )
    states = {row.module_key: row for row in rows}
    result: list[tuple[str, bool, dict]] = []
    for key in sorted(installed):
        if installed[key].status is not ModuleStatus.INSTALLED:
            continue
        row = states.get(key)
        result.append(
            (
                key,
                bool(row.enabled) if row is not None else False,
                dict(row.settings or {}) if row is not None else {},
            )
        )
    return result


async def set_assistant_module(
    session: AsyncSession,
    workspace: Workspace,
    assistant: Assistant,
    module_key: str,
    *,
    enabled: bool,
    settings: dict | None = None,
    actor: User | None = None,
) -> AssistantModule:
    """Тумблер модуля у ассистента: включение, выключение и настройки модуля."""
    await installed_or_raise(session, workspace.id, module_key)
    row = await session.scalar(
        select(AssistantModule).where(
            AssistantModule.assistant_id == assistant.id,
            AssistantModule.module_key == module_key,
        )
    )
    if row is None:
        row = AssistantModule(assistant_id=assistant.id, module_key=module_key, settings={})
        session.add(row)
    row.enabled = enabled
    if settings is not None:
        row.settings = settings
    record_audit(
        session,
        actor=actor,
        workspace_id=workspace.id,
        action="module.assistant_settings_updated",
        target_type="assistant_module",
        target_id=module_key,
        details={
            "assistant_id": str(assistant.id),
            "enabled": enabled,
            "module_key": module_key,
        },
    )
    await session.commit()
    return row
