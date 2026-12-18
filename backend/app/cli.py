"""CLI-команды backend.

Запуск: ``python -m app.cli seed-superadmin`` (идемпотентно).
"""

import argparse
import asyncio
import logging
import sys

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.modules.users import repository
from app.shared.unit_of_work import UnitOfWork

logger = logging.getLogger("app.cli")


async def seed_superadmin() -> int:
    """Создаёт super-admin из SUPERADMIN_EMAIL/SUPERADMIN_PASSWORD или обновляет флаги."""
    settings = get_settings()
    if not settings.superadmin_email or not settings.superadmin_password:
        logger.error("SUPERADMIN_EMAIL и SUPERADMIN_PASSWORD должны быть заданы в окружении")
        return 1
    email = str(settings.superadmin_email)
    password = settings.superadmin_password.get_secret_value()
    if len(password) < 8:
        logger.error("SUPERADMIN_PASSWORD короче 8 символов")
        return 1

    async with get_sessionmaker()() as session:
        user = await repository.get_by_email(session, email)
        if user is not None:
            async with UnitOfWork(session):
                user.is_superadmin = True
                user.is_email_confirmed = True
                user.is_active = True
                await session.flush()
            logger.info("Super-admin %s уже существует, флаги обновлены", email)
            return 0
        async with UnitOfWork(session):
            await repository.create_user(
                session,
                email=email,
                password_hash=hash_password(password),
                full_name="Super Admin",
                is_superadmin=True,
                is_email_confirmed=True,
            )
        logger.info("Super-admin %s создан", email)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.cli", description="Команды backend")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("seed-superadmin", help="создать super-admin из переменных окружения")
    return parser


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(
        logging.getLevelNamesMapping()[settings.log_level],
        settings.log_format,
    )
    args = build_parser().parse_args(argv)
    if args.command == "seed-superadmin":
        return asyncio.run(seed_superadmin())
    return 1


if __name__ == "__main__":
    sys.exit(main())
