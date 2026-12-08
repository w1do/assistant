"""Миграции модулей: свой script dir и своя таблица версий alembic_version_<key>.

Модуль везёт каталог миграций в пакете, ядро применяет его программно при установке
и обновлении (один раз на базу, идемпотентно) и командой
`python -m app.core.modules.migrate`. Изоляция версий — отдельная таблица на модуль,
поэтому откат ядра не задевает схемы модулей.
"""

import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import get_settings
from app.core.db import normalize_async_database_url
from app.core.errors import ModuleIncompatibleError
from app.core.modules.loader import discover_module_roots
from app.core.modules.manifest import load_manifest

logger = logging.getLogger(__name__)

VERSION_TABLE_PREFIX = "alembic_version_"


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
    command.upgrade(config, "head")


async def apply_module_migrations_async(
    module_key: str, migrations_dir: Path, database_url: str | None = None
) -> None:
    """Async-обёртка: Alembic сам поднимает цикл событий, поэтому уходим в поток."""
    await asyncio.to_thread(apply_module_migrations, module_key, migrations_dir, database_url)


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
