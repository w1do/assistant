"""Окружение Alembic: асинхронный движок и метаданные моделей."""

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.core.db import Base, normalize_async_database_url
from app.core.modules.models import (  # noqa: F401
    AssistantModule,
    InstalledModule,
)
from app.modules.assistants.models import Assistant  # noqa: F401
from app.modules.audit.models import AuditLog  # noqa: F401

# Импорт моделей обязателен: он наполняет Base.metadata
from app.modules.auth.models import (
    EmailConfirmationToken,  # noqa: F401
    RefreshToken,  # noqa: F401
)
from app.modules.billing.models import (  # noqa: F401
    BalanceTransaction,
    BillingSetting,
    PromoCode,
    PromoRedemption,
)
from app.modules.chat.models import Conversation, GuardEvent, Message, RequestLog  # noqa: F401
from app.modules.engagement.models import (  # noqa: F401
    BotUser,
    Broadcast,
    BroadcastRecipient,
)
from app.modules.knowledge.models import Document  # noqa: F401
from app.modules.public_api.models import ApiKey  # noqa: F401
from app.modules.scenarios.models import (  # noqa: F401
    IntentLog,
    Scenario,
    ScenarioActivation,
    ScenarioDialogState,
    ScenarioGeneration,
    ScenarioVersion,
)
from app.modules.telegram.models import ProcessedUpdate  # noqa: F401
from app.modules.users.models import User  # noqa: F401
from app.modules.workspaces.models import Invite, Membership, Workspace  # noqa: F401

config = context.config

if config.config_file_name is not None:
    # Миграции запускаются и внутри процесса (тесты, служебные команды): чужие логгеры
    # при этом глушить нельзя, иначе логи приложения перестают писаться после прогона.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

database_url = os.getenv("ALEMBIC_DATABASE_URL") or get_settings().database_url
config.set_main_option("sqlalchemy.url", normalize_async_database_url(database_url))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
