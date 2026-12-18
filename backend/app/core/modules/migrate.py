"""Миграции модулей: свой script dir и своя таблица версий alembic_version_<key>.

Модуль везёт каталог миграций в пакете, ядро применяет его программно при установке
и обновлении (один раз на базу, идемпотентно) и командой
`python -m app.core.modules.migrate`. Изоляция версий — отдельная таблица на модуль,
поэтому откат ядра не задевает схемы модулей.
"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import pool, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import normalize_async_database_url
from app.core.errors import AppError, ModuleIncompatibleError, ModuleMigrationError
from app.core.modules.loader import discover_module_roots
from app.core.modules.manifest import load_manifest

logger = logging.getLogger(__name__)

VERSION_TABLE_PREFIX = "alembic_version_"
MIGRATION_LOCK_TIMEOUT_SECONDS = 30.0
_sqlite_locks: dict[str, asyncio.Lock] = {}


def version_table_for(module_key: str) -> str:
    """Имя таблицы версий модуля: изоляция миграций от alembic_version ядра."""
    return f"{VERSION_TABLE_PREFIX}{module_key}"


def module_alembic_config(
    module_key: str, migrations_dir: Path, database_url: str | None = None
) -> Config:
    """Конфиг Alembic модуля: адрес базы и таблица версий передаются через опции."""
    if not migrations_dir.is_dir():
        raise ModuleIncompatibleError(
            f"Каталог миграций модуля «{module_key}» не найден: {migrations_dir}"
        )
    config = Config()
    config.set_main_option("script_location", str(migrations_dir))
    config.set_main_option(
        "sqlalchemy.url",
        normalize_async_database_url(database_url or get_settings().database_url),
    )
    config.set_main_option("module_version_table", version_table_for(module_key))
    return config


def apply_module_migrations(
    module_key: str, migrations_dir: Path, database_url: str | None = None
) -> None:
    """Применяет миграции модуля до head; повторный вызов ничего не меняет."""
    config = module_alembic_config(module_key, migrations_dir, database_url)
    try:
        command.upgrade(config, "head")
    except Exception as exc:
        raise ModuleMigrationError(_migration_error_message(module_key, exc)) from exc


def _migration_error_message(module_key: str, exc: Exception) -> str:
    return f"Не удалось применить миграции модуля «{module_key}»: {exc}"


def _backend_name(database_url: str) -> str:
    return make_url(normalize_async_database_url(database_url)).get_backend_name()


def _sqlite_lock(module_key: str) -> asyncio.Lock:
    lock = _sqlite_locks.get(module_key)
    if lock is None:
        lock = asyncio.Lock()
        _sqlite_locks[module_key] = lock
    return lock


def _advisory_lock_key(module_key: str) -> int:
    digest = hashlib.sha256(module_key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@asynccontextmanager
async def _postgres_advisory_lock(module_key: str, database_url: str) -> AsyncIterator[None]:
    engine = create_async_engine(database_url, poolclass=pool.NullPool)
    key = _advisory_lock_key(module_key)
    timeout_ms = int(MIGRATION_LOCK_TIMEOUT_SECONDS * 1000)
    try:
        async with engine.connect() as connection:
            await connection.execute(
                text("SELECT set_config('lock_timeout', :timeout, false)"),
                {"timeout": f"{timeout_ms}ms"},
            )
            try:
                await connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
            except SQLAlchemyError as exc:
                raise ModuleMigrationError(
                    f"Не удалось дождаться блокировки миграций модуля «{module_key}»"
                    f" за {int(MIGRATION_LOCK_TIMEOUT_SECONDS)} с: повторите установку позже",
                    status_code=503,
                ) from exc
            await connection.commit()
            try:
                yield
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                await connection.commit()
    finally:
        await engine.dispose()


async def _upgrade_module(module_key: str, migrations_dir: Path, database_url: str) -> None:
    try:
        await asyncio.to_thread(apply_module_migrations, module_key, migrations_dir, database_url)
    except AppError:
        raise
    except Exception as exc:
        raise ModuleMigrationError(_migration_error_message(module_key, exc)) from exc


async def apply_module_migrations_async(
    module_key: str, migrations_dir: Path, database_url: str | None = None
) -> None:
    """Async-обёртка: Alembic сам поднимает цикл событий, поэтому уходим в поток.

    Применение сериализуется по ключу модуля: на SQLite — блокировкой процесса,
    на PostgreSQL — advisory lock на отдельном соединении на время upgrade.
    """
    url = normalize_async_database_url(database_url or get_settings().database_url)
    if _backend_name(url) == "sqlite":
        async with _sqlite_lock(module_key):
            await _upgrade_module(module_key, migrations_dir, url)
        return
    async with _postgres_advisory_lock(module_key, url):
        await _upgrade_module(module_key, migrations_dir, url)


def run_module_env() -> None:
    """Точка входа env.py модуля: общий раннер с изолированной таблицей версий.

    Каталог миграций модуля содержит только env.py и versions/: env.py вызывает эту
    функцию, чтобы модуль не дублировал настройку движка и таблицы версий.
    """
    from alembic import context
    from sqlalchemy import pool
    from sqlalchemy.ext.asyncio import create_async_engine

    config = context.config
    version_table = config.get_main_option("module_version_table")
    url = config.get_main_option("sqlalchemy.url")
    if url is None:
        raise RuntimeError("Не задан sqlalchemy.url для миграций модуля")

    def do_run_migrations(connection) -> None:
        context.configure(
            connection=connection,
            target_metadata=None,
            version_table=version_table,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()

    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, version_table=version_table)
        with context.begin_transaction():
            context.run_migrations()
        return

    async def run_async_migrations() -> None:
        connectable = create_async_engine(url, poolclass=pool.NullPool)
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
        await connectable.dispose()

    asyncio.run(run_async_migrations())


def apply_known_modules(
    roots: dict[str, Path] | None = None, database_url: str | None = None
) -> list[tuple[str, str]]:
    """Применяет миграции всех известных пакетов; возвращает (ключ, версия)."""
    applied: list[tuple[str, str]] = []
    for key, root in (roots if roots is not None else discover_module_roots()).items():
        try:
            manifest = load_manifest(root, expected_key=key)
        except ModuleIncompatibleError as exc:
            logger.warning("Модуль %s пропущен: %s", key, exc.message)
            continue
        migrations_dir = manifest.migrations_path(root)
        if migrations_dir is None:
            continue
        apply_module_migrations(manifest.key, migrations_dir, database_url)
        applied.append((manifest.key, manifest.version))
    return applied


def main() -> None:
    """`python -m app.core.modules.migrate`: миграции всех локальных и кэшированных модулей."""
    applied = apply_known_modules()
    if not applied:
        print("Модули с миграциями не найдены")
        return
    for key, version in applied:
        print(f"Модуль {key} {version}: миграции применены")


if __name__ == "__main__":
    main()
