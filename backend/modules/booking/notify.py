"""Уведомления и клавиатуры модуля «Записи».

Карточки заявок уходят администраторам (`assistant.admin_ids`) личными сообщениями
бота ассистента — тем же списком адресатов, что у эскалации чата. Ошибки Telegram не
поднимаются: заявка уже сохранена, а сбой доставки только логируется, иначе падали бы
и HTTP-ответ, и задача планировщика.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.modules.assistants.models import Assistant
from app.modules.telegram.client import TelegramClient
from app.modules.telegram.deps import BotClientFactory, TelegramClientFactory
from app.shared.enums import Channel

from .models import DEFAULT_TIMEZONE, BookingAppointment, BookingSettings, BookingSlot

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "mod:booking"
CALLBACK_APPROVE = "appr"
CALLBACK_DECLINE = "decl"
CALLBACK_CANCEL = "cx"
CALLBACK_SKIP = "sk"
CALLBACK_PROFILE_NAME = "nm"
CALLBACK_RECORDS = "rec"
RECORDS_LABEL = "📋 Мои записи"
CONFIRM_LABEL = "✅ Подтвердить"
DECLINE_LABEL = "❌ Отклонить"
MOMENT_FORMAT = "%d.%m.%Y %H:%M"
DATE_FORMAT = "%Y%m%d"
DATE_LABEL = "%d.%m"
TIME_LABEL = "%H:%M"
MAX_DATE_BUTTONS = 10
DATE_BUTTONS_PER_ROW = 5
TIME_BUTTONS_PER_ROW = 4
MAX_ERROR_LENGTH = 300

NO_ADMINS_ERROR = "у ассистента не заданы администраторы"
NO_TOKEN_ERROR = "у ассистента нет токена бота"


@dataclass
class NotifyOutcome:
    """Кому из администраторов ушла карточка и что ответил Telegram."""

    delivered: list[int] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.delivered)


CARD_TITLES = {
    "created": "🆕 Новая заявка на запись",
    "reschedule": "🔁 Запрос переноса записи",
    "reminder": "⏰ Заявка ждёт подтверждения",
    "cancelled": "❌ Клиент отменил запись",
    "released": "🗓 Слот освобождён администратором",
}
CHANNEL_LABELS = {
    Channel.TELEGRAM: "Telegram",
    Channel.API: "API",
    Channel.AVITO: "Авито",
    Channel.MAX: "MAX",
}


def default_factory() -> TelegramClientFactory:
    """Фабрика клиентов бота для HTTP-запросов; в тестах подменяется."""
    return BotClientFactory(get_settings())


def client_for(
    assistant: Assistant, factory: TelegramClientFactory | None = None
) -> TelegramClient | None:
    """Клиент бота ассистента; без токена отправлять некому — `None`."""
    token = get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
    if not token:
        logger.warning("Записи: у ассистента %s нет токена бота", assistant.id)
        return None
    return (factory or default_factory())(token)


async def timezone_for(session: AsyncSession, assistant_id: UUID) -> ZoneInfo:
    """Таймзона ассистента для подписей в карточках; без настроек — по умолчанию."""
    name = await session.scalar(
        select(BookingSettings.timezone).where(BookingSettings.assistant_id == assistant_id)
    )
    name = name or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(name)
    except Exception:  # настройки могли сохранить кривое имя до валидации схемы
        return ZoneInfo(DEFAULT_TIMEZONE)


def format_moment(moment: datetime, tz: ZoneInfo) -> str:
    return moment.astimezone(tz).strftime(MOMENT_FORMAT)


def inline_markup(
    buttons: list[tuple[str, str]] | tuple[tuple[str, str], ...], *, size: int = 3
) -> dict:
    """Inline-клавиатура из пар (подпись, готовые callback_data)."""
    items = list(buttons)
    return {
        "inline_keyboard": [
            [{"text": label, "callback_data": data} for label, data in items[index : index + size]]
            for index in range(0, len(items), size)
        ]
    }


def date_buttons(days: list[date], *, appointment_id: UUID | None = None) -> list[tuple[str, str]]:
    """Кнопки дат: `dt:` для новой записи, `mdt:` для переноса."""
    buttons: list[tuple[str, str]] = []
    for day in days[:MAX_DATE_BUTTONS]:
        if appointment_id is None:
            data = f"{CALLBACK_PREFIX}:dt:{day.strftime(DATE_FORMAT)}"
        else:
            data = f"{CALLBACK_PREFIX}:mdt:{appointment_id}:{day.strftime(DATE_FORMAT)}"
        buttons.append((day.strftime(DATE_LABEL), data))
    return buttons


def time_buttons(
    slots: list[BookingSlot], tz: ZoneInfo, *, appointment_id: UUID | None = None
) -> list[tuple[str, str]]:
    """Кнопки времени: `t:` для новой записи, `mtt:` для переноса."""
    buttons: list[tuple[str, str]] = []
    for slot in slots:
        epoch = int(slot.starts_at.timestamp())
        label = slot.starts_at.astimezone(tz).strftime(TIME_LABEL)
        if appointment_id is None:
            data = f"{CALLBACK_PREFIX}:t:{epoch}"
        else:
            data = f"{CALLBACK_PREFIX}:mtt:{appointment_id}:{epoch}"
        buttons.append((label, data))
    return buttons


def records_button() -> list[tuple[str, str]]:
    """Вход в «Мои записи»: одна кнопка в любой клавиатуре клиента."""
    return [(RECORDS_LABEL, f"{CALLBACK_PREFIX}:{CALLBACK_RECORDS}:0")]


def dates_and_records_markup(days: list[date]) -> dict:
    """Даты по пять в ряд плюс отдельная строка «Мои записи»."""
    buttons = date_buttons(days)
    rows = [
        [{"text": label, "callback_data": data} for label, data in buttons[index : index + 5]]
        for index in range(0, len(buttons), 5)
    ]
    rows.append([{"text": label, "callback_data": data} for label, data in records_button()])
    return {"inline_keyboard": rows}


def contact_keyboard() -> dict:
    """Reply-клавиатура запроса телефона: кнопка контакта и отмена диалога."""
    return {
        "keyboard": [
            [{"text": "📱 Отправить телефон", "request_contact": True}],
            [{"text": "Отмена"}],
        ],
        "resize_keyboard": True,
        "one_time_keyboard": True,
    }


def remove_keyboard() -> dict:
    return {"remove_keyboard": True}


def card_text(
    assistant: Assistant,
    appointment: BookingAppointment,
    *,
    kind: str,
    slot: BookingSlot | None,
    pending_slot: BookingSlot | None,
    tz: ZoneInfo,
    reason: str | None = None,
) -> str:
    """Карточка заявки для администраторов: клиент, контакт, время и пожелание."""
    lines = [
        CARD_TITLES.get(kind, CARD_TITLES["created"]),
        f"Ассистент: {assistant.name}",
        f"Клиент: {appointment.client_name}",
        f"Контакт: {appointment.client_contact or 'не указан'}",
        f"Канал: {CHANNEL_LABELS.get(appointment.client_channel, appointment.client_channel)}",
    ]
    if pending_slot is not None:
        lines.append(f"Новое время: {format_moment(pending_slot.starts_at, tz)} ({tz.key})")
        if slot is not None:
            lines.append(f"Текущее время: {format_moment(slot.starts_at, tz)} ({tz.key})")
    elif slot is not None:
        lines.append(f"Время: {format_moment(slot.starts_at, tz)} ({tz.key})")
    if appointment.comment:
        lines.append(f"Пожелание: {appointment.comment[:1000]}")
    if reason:
        lines.append(f"Причина: {reason[:500]}")
    return "\n".join(lines)


def decision_text(
    appointment: BookingAppointment,
    *,
    slot: BookingSlot | None,
    tz: ZoneInfo,
    approved: bool,
    reason: str | None = None,
) -> str:
    """Итог решения для правки карточки: кнопки убираются, статус остаётся в тексте."""
    title = "✅ Принято" if approved else "❌ Отклонено"
    lines = [
        f"{title}: {appointment.client_name}",
        f"Контакт: {appointment.client_contact or 'не указан'}",
    ]
    if slot is not None:
        lines.append(f"Время: {format_moment(slot.starts_at, tz)} ({tz.key})")
    if reason:
        lines.append(f"Причина: {reason[:500]}")
    return "\n".join(lines)


def card_keyboard(appointment: BookingAppointment) -> dict:
    """Кнопки решения по заявке: перенос решается теми же двумя кнопками."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": CONFIRM_LABEL,
                    "callback_data": f"{CALLBACK_PREFIX}:{CALLBACK_APPROVE}:{appointment.id}",
                },
                {
                    "text": DECLINE_LABEL,
                    "callback_data": f"{CALLBACK_PREFIX}:{CALLBACK_DECLINE}:{appointment.id}",
                },
            ]
        ]
    }


async def _slots(
    session: AsyncSession, appointment: BookingAppointment
) -> tuple[BookingSlot | None, BookingSlot | None]:
    slot = await session.get(BookingSlot, appointment.slot_id)
    pending_slot = (
        await session.get(BookingSlot, appointment.pending_slot_id)
        if appointment.pending_slot_id is not None
        else None
    )
    return slot, pending_slot


async def notify_admins(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    *,
    kind: str = "created",
    factory: TelegramClientFactory | None = None,
    reason: str | None = None,
) -> NotifyOutcome:
    """Отправляет карточку всем `admin_ids`; сбой одного не мешает остальным."""
    outcome = NotifyOutcome()
    if not assistant.admin_ids:
        logger.warning("Записи: у ассистента %s не заданы admin_ids", assistant.id)
        outcome.failed.append({"chat_id": None, "error": NO_ADMINS_ERROR})
        return outcome
    client = client_for(assistant, factory)
    if client is None:
        outcome.failed.append({"chat_id": None, "error": NO_TOKEN_ERROR})
        return outcome
    slot, pending_slot = await _slots(session, appointment)
    text = card_text(
        assistant,
        appointment,
        kind=kind,
        slot=slot,
        pending_slot=pending_slot,
        tz=await timezone_for(session, assistant.id),
        reason=reason,
    )
    markup = card_keyboard(appointment) if kind in {"created", "reschedule", "reminder"} else None
    for admin_id in assistant.admin_ids:
        try:
            await client.send_message(int(admin_id), text, reply_markup=markup)
        except Exception as exc:  # Telegram не должен ронять заявку и задачу планировщика
            logger.warning(
                "Записи: администратор %s не получил карточку заявки %s (ассистент %s): %s",
                admin_id,
                appointment.id,
                assistant.id,
                exc,
                exc_info=True,
            )
            outcome.failed.append(
                {"chat_id": _chat_id(admin_id), "error": str(exc)[:MAX_ERROR_LENGTH]}
            )
            continue
        outcome.delivered.append(int(admin_id))
    return outcome


def _chat_id(admin_id) -> int | None:
    try:
        return int(admin_id)
    except (TypeError, ValueError):
        return None


async def edit_card(
    client: TelegramClient, chat_id: int, message_id: int | None, text: str
) -> bool:
    """Правит карточку на месте и убирает кнопки; при сбое — `False` для фоллбэка."""
    if message_id is None:
        return False
    try:
        # Пустая inline-клавиатура убирает кнопки: без поля Telegram их сохраняет.
        await client.edit_message_text(
            chat_id, message_id, text, reply_markup={"inline_keyboard": []}
        )
    except Exception:
        logger.warning(
            "Записи: карточка %s в чате %s не отредактирована", message_id, chat_id, exc_info=True
        )
        return False
    return True


def client_chat_id(appointment: BookingAppointment) -> int | None:
    """Чат клиента в Telegram: внешний ID заявки — это id пользователя Telegram."""
    if appointment.client_channel is not Channel.TELEGRAM:
        return None
    try:
        return int(appointment.client_external_id)
    except ValueError:
        return None


async def notify_client(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    text: str,
    *,
    factory: TelegramClientFactory | None = None,
    reply_markup: dict | None = None,
) -> bool:
    """Сообщение клиенту в его канале: в Telegram — через бот, иначе только событие."""
    chat_id = client_chat_id(appointment)
    if chat_id is None:
        # Другие каналы забирают изменение статуса из заявки и её событий.
        return False
    client = client_for(assistant, factory)
    if client is None:
        return False
    try:
        await client.send_message(chat_id, text, reply_markup=reply_markup)
    except Exception:
        logger.warning(
            "Записи: клиент заявки %s не получил сообщение",
            appointment.id,
            exc_info=True,
        )
        return False
    return True
