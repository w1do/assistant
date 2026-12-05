"""SMTP-отправка через aiosmtplib и заглушка для окружений без SMTP."""

import logging
from email.message import EmailMessage
from typing import Protocol

import aiosmtplib

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def send(self, message: EmailMessage) -> None:
        settings = self._settings
        password = settings.smtp_password.get_secret_value() if settings.smtp_password else None
        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username or None,
            password=password,
            start_tls=settings.smtp_use_tls,
            timeout=30,
        )


class NullEmailSender:
    """SMTP не задан: письмо не отправляется, токен в лог не попадает."""

    async def send(self, message: EmailMessage) -> None:
        logger.warning("SMTP не настроен, письмо «%s» не отправлено", message.get("Subject", ""))


def get_email_sender(settings: Settings | None = None) -> EmailSender:
    config = settings or get_settings()
    if config.smtp_host:
        return SmtpEmailSender(config)
    return NullEmailSender()
