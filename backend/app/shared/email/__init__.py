"""Отправка писем: SMTP или безопасная заглушка без секретов в логах."""

from app.shared.email.messages import build_confirmation_email, build_invite_email
from app.shared.email.sender import EmailSender, NullEmailSender, SmtpEmailSender, get_email_sender

__all__ = [
    "EmailSender",
    "NullEmailSender",
    "SmtpEmailSender",
    "build_confirmation_email",
    "build_invite_email",
    "get_email_sender",
]
