"""Сборка писем приглашения и подтверждения email."""

from email.message import EmailMessage

from app.core.config import Settings


def invite_link(settings: Settings, token: str) -> str:
    return f"{settings.frontend_base_url}/invite/{token}"


def confirmation_link(settings: Settings, token: str) -> str:
    return f"{settings.frontend_base_url}/confirm-email/{token}"


def build_invite_email(
    *,
    to: str,
    workspace_name: str,
    role: str,
    link: str,
    settings: Settings,
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = f"Приглашение в Workspace «{workspace_name}»"
    message["From"] = settings.smtp_from_email
    message["To"] = to
    message.set_content(
        f"Здравствуйте!\n\n"
        f"Вас пригласили в Workspace «{workspace_name}» с ролью {role}.\n"
        f"Принять приглашение: {link}\n\n"
        f"Если вы не ожидали приглашение, просто проигнорируйте письмо."
    )
    return message


def build_confirmation_email(
    *,
    to: str,
    full_name: str,
    link: str,
    settings: Settings,
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = "Подтвердите email"
    message["From"] = settings.smtp_from_email
    message["To"] = to
    message.set_content(
        f"Здравствуйте, {full_name}!\n\n"
        f"Подтвердите адрес электронной почты: {link}\n\n"
        f"Ссылка действует {settings.email_confirmation_ttl_hours} ч."
    )
    return message
