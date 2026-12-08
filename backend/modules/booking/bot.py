"""Бот модуля «Записи»: нода сценария, кнопки и шаги диалога записи.

Ядро отдаёт модулю нажатия кнопок `mod:booking:...` и входящие сообщения (текст и
контакт), поэтому диалог ведётся шагами в `booking_dialogs`: дата → время → имя →
телефон → пожелание. Слот не резервируется, пока клиент не оставил имя и телефон:
заявка создаётся атомарно на подтверждении, а если слот уже заняли — клиент получает
кнопки других дат.

Имя по умолчанию берётся из профиля Telegram, телефон приходит кнопкой
`request_contact` или текстом. Нода показывает клавиатуру дат вместе со своим
заголовком: готовые callback_data передаются через `NodeExecution.direct_buttons`.
"""

import logging
from datetime import UTC, date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ConflictError
from app.core.modules.registry import NodeExecution
from app.shared.enums import Channel

from . import notify, service
from .models import AppointmentStatus, BookingSlot, DialogStep, EventActor, SlotStatus

logger = logging.getLogger(__name__)

NODE_TYPE = "booking"
DEFAULT_TITLE = "Запись на приём"
DATES_PROMPT = "Выберите дату записи:"
TIMES_PROMPT = "Выберите время:"
NAME_PROMPT = "Как вас зовут? Напишите имя или нажмите кнопку ниже."
PHONE_PROMPT = "Отправьте телефон кнопкой ниже или напишите номер в формате +7 999 000-00-00."
PHONE_INVALID = (
    "Не похоже на номер телефона. Напишите в формате +7 999 000-00-00 "
    "или отправьте контакт кнопкой."
)
PHONE_SAVED = "Спасибо! Записали телефон."
COMMENT_PROMPT = "Добавьте пожелание к записи текстом или нажмите «Пропустить»."
NO_SLOTS_TEXT = "Свободных слотов пока нет — загляните позже или напишите администратору."
NO_RECORDS_TEXT = "У вас пока нет активных записей."
NOT_ADMIN_TEXT = "Решение по заявке принимает администратор."
SUCCESS_TEXT = "Заявка отправлена. Ждите подтверждения администратора."
SAVED_TEXT = "Заявка сохранена, администратор увидит её в панели и свяжется с вами."
RESCHEDULE_SENT_TEXT = "Запрос на перенос отправлен администратору. Ждите подтверждения."
RESCHEDULE_SAVED_TEXT = (
    "Запрос на перенос сохранён, администратор увидит его в панели и подтвердит время."
)
SLOT_TAKEN_TEXT = "Это время уже заняли. Выберите другое, пожалуйста."
DIALOG_CANCELLED_TEXT = "Запись отменена. Если передумаете — начните заново."
CANCEL_WORDS = {"отмена", "cancel", "/cancel", "/отмена"}
BOOKING_COMMANDS = {"/bookings", "/записи", "/мои_записи"}
# Заявки, которые клиент ещё может отменить или перенести.
CLIENT_STATUSES = (
    AppointmentStatus.PENDING,
    AppointmentStatus.CONFIRMED,
    AppointmentStatus.RESCHEDULE_PENDING,
)
STATUS_LABELS = {
    AppointmentStatus.PENDING: "ждёт подтверждения",
    AppointmentStatus.CONFIRMED: "подтверждена",
    AppointmentStatus.RESCHEDULE_PENDING: "перенос ждёт подтверждения",
}
# Текст успеха и запрос пожелания задаются данными ноды, а кнопка приходит без них.
DIALOG_CACHE_TTL_SECONDS = 3600
MAX_NAME_LENGTH = 255
MAX_COMMENT_LENGTH = 2000


class BookingNodeData(BaseModel):
    """Данные ноды «booking».

    `ask_contact` теперь значит «спрашивать пожелание»: имя и телефон обязательны
    всегда, а флаг решает, спрашивать ли комментарий после телефона.
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    ask_contact: bool = True
    success_text: str | None = Field(default=None, max_length=1024)


def _cache_key(kind: str, assistant_id, chat_id: int) -> str:
    return f"booking:{kind}:{assistant_id}:{chat_id}"


def _factory(context):
    """Фабрика клиентов для уведомлений: у кнопки уже есть клиент бота."""
    return lambda token: context.client


def _external_id(context) -> str:
    return str(context.bot_user.telegram_user_id)


def _profile_name(context) -> str:
    parts = [part for part in (context.bot_user.first_name, context.bot_user.last_name) if part]
    name = " ".join(parts).strip()
    if name:
        return name[:MAX_NAME_LENGTH]
    if context.bot_user.username:
        return f"@{context.bot_user.username}"[:MAX_NAME_LENGTH]
    return ""


def _client_contact(context) -> str:
    if context.bot_user.username:
        return f"@{context.bot_user.username}"[:255]
    return f"tg://user?id={context.bot_user.telegram_user_id}"[:255]


def _is_admin(context) -> bool:
    admin_ids = {int(item) for item in (context.assistant.admin_ids or [])}
    return int(context.bot_user.telegram_user_id) in admin_ids or int(context.chat_id) in admin_ids


def _slot_at_epoch(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


async def _free_days(context, settings) -> list[date]:
    return await service.free_days(
        context.session, context.assistant.id, settings, limit=notify.MAX_DATE_BUTTONS
    )


async def _send_dates(context, *, appointment_id: UUID | None = None) -> None:
    """Показывает ближайшие дни со свободными слотами."""
    settings = await service.load_settings(context.session, context.assistant.id)
    days = await _free_days(context, settings)
    if not days:
        await context.client.send_message(
            context.chat_id, NO_SLOTS_TEXT, reply_markup=notify.remove_keyboard()
        )
        return
    prompt = DATES_PROMPT if appointment_id is None else "Выберите новую дату:"
    buttons = notify.date_buttons(days, appointment_id=appointment_id)
    await context.client.send_message(
        context.chat_id,
        prompt,
        reply_markup=notify.inline_markup(buttons, size=notify.DATE_BUTTONS_PER_ROW),
    )


async def _ask_name(context) -> None:
    profile = _profile_name(context)
    buttons: list[tuple[str, str]] = []
    if profile:
        buttons.append(
            (
                f"Использовать «{profile}»",
                f"{notify.CALLBACK_PREFIX}:{notify.CALLBACK_PROFILE_NAME}:profile",
            )
        )
    buttons.append(("Отмена", f"{notify.CALLBACK_PREFIX}:{notify.CALLBACK_CANCEL}:0"))
    await context.client.send_message(
        context.chat_id, NAME_PROMPT, reply_markup=notify.inline_markup(buttons, size=1)
    )


async def _ask_phone(context) -> None:
    await context.client.send_message(
        context.chat_id, PHONE_PROMPT, reply_markup=notify.contact_keyboard()
    )


async def _ask_comment(context) -> None:
    buttons = [
        ("Пропустить", f"{notify.CALLBACK_PREFIX}:{notify.CALLBACK_SKIP}:0"),
        ("Отмена", f"{notify.CALLBACK_PREFIX}:{notify.CALLBACK_CANCEL}:0"),
    ]
    await context.client.send_message(
        context.chat_id,
        COMMENT_PROMPT,
        reply_markup=notify.inline_markup(buttons, size=1),
    )


async def execute_node(context, node) -> NodeExecution:
    """Нода «booking»: заголовок и клавиатура дат одним сообщением."""
    data = BookingNodeData.model_validate(node.data or {})
    title = (data.title or DEFAULT_TITLE).strip() or DEFAULT_TITLE
    if context.chat_id is None:
        # Не Telegram: запись клиент оформляет через публичный API.
        return NodeExecution(text=title)
    await context.cache.set(
        _cache_key("ask", context.assistant.id, context.chat_id),
        "1" if data.ask_contact else "0",
        DIALOG_CACHE_TTL_SECONDS,
    )
    if data.success_text:
        await context.cache.set(
            _cache_key("success", context.assistant.id, context.chat_id),
            data.success_text,
            DIALOG_CACHE_TTL_SECONDS,
        )
    settings = await service.load_settings(context.session, context.assistant.id)
    days = await _free_days(context, settings)
    if not days:
        return NodeExecution(text=f"{title}\n{NO_SLOTS_TEXT}")
    buttons = tuple(notify.date_buttons(days)) + tuple(notify.records_button())
    return NodeExecution(text=f"{title}\n{DATES_PROMPT}", direct_buttons=buttons)


async def _choose_date(context, arg: str) -> None:
    try:
        day = datetime.strptime(arg, notify.DATE_FORMAT).date()
    except ValueError:
        return
    settings = await service.load_settings(context.session, context.assistant.id)
    slots = await service.free_slots_of_day(context.session, context.assistant.id, settings, day)
    if not slots:
        await context.client.send_message(context.chat_id, "На этот день слотов не осталось.")
        await _send_dates(context)
        return
    tz = await notify.timezone_for(context.session, context.assistant.id)
    buttons = notify.time_buttons(slots, tz)
    await context.client.send_message(
        context.chat_id,
        TIMES_PROMPT,
        reply_markup=notify.inline_markup(buttons, size=notify.TIME_BUTTONS_PER_ROW),
    )


async def _choose_time(context, arg: str) -> None:
    try:
        starts_at = _slot_at_epoch(int(arg))
    except ValueError:
        return
    slot = await service.slot_by_start(context.session, context.assistant.id, starts_at)
    if slot is None or slot.status is not SlotStatus.FREE:
        await context.client.send_message(context.chat_id, SLOT_TAKEN_TEXT)
        await _send_dates(context)
        return
    ask_raw = await context.cache.get(_cache_key("ask", context.assistant.id, context.chat_id))
    await service.start_dialog(
        context.session,
        context.assistant.id,
        channel=Channel.TELEGRAM,
        external_user_id=_external_id(context),
        chat_id=context.chat_id,
        slot_id=slot.id,
        ask_comment=ask_raw != "0",
    )
    await _ask_name(context)


async def _use_profile_name(context, arg: str) -> None:
    del arg
    dialog = await _dialog(context)
    if dialog is None or dialog.step is not DialogStep.NAME:
        return
    name = _profile_name(context)
    if not name:
        await _ask_name(context)
        return
    await service.save_dialog(context.session, dialog, client_name=name, step=DialogStep.PHONE)
    await _ask_phone(context)


async def _cancel_dialog(context, arg: str) -> None:
    del arg
    dialog = await _dialog(context)
    if dialog is None:
        return
    await service.clear_dialog(context.session, dialog)
    await context.client.send_message(
        context.chat_id, DIALOG_CANCELLED_TEXT, reply_markup=notify.remove_keyboard()
    )


async def _skip_comment(context, arg: str) -> None:
    del arg
    dialog = await _dialog(context)
    if dialog is None or dialog.step is not DialogStep.COMMENT:
        return
    await _finish(context, dialog, comment=None)


async def _dialog(context):
    return await service.get_dialog(
        context.session,
        context.assistant.id,
        Channel.TELEGRAM,
        _external_id(context),
    )


async def _finish(context, dialog, *, comment: str | None) -> None:
    """Резервирует слот атомарно: имя и телефон уже собраны, пожелание — по желанию."""
    slot = await context.session.get(BookingSlot, dialog.slot_id)
    name = dialog.client_name or _profile_name(context) or "Клиент Telegram"
    contact = dialog.client_contact or _client_contact(context)
    await service.clear_dialog(context.session, dialog)
    if slot is None or slot.status is not SlotStatus.FREE:
        await _offer_other_times(context)
        return
    try:
        appointment = await service.create_appointment(
            context.session,
            context.assistant,
            slot_id=slot.id,
            channel=Channel.TELEGRAM,
            external_user_id=_external_id(context),
            client_name=name,
            client_contact=contact,
            comment=comment,
            factory=_factory(context),
            # Карточку отправляем сами: её итог решает текст клиенту.
            notify_admins=False,
        )
    except ConflictError:
        await _offer_other_times(context)
        return
    outcome = await notify.notify_admins(
        context.session,
        context.assistant,
        appointment,
        kind="created",
        factory=_factory(context),
    )
    success = await context.cache.get(_cache_key("success", context.assistant.id, context.chat_id))
    # Свой текст ноды тоже не обещает отправку, если карточка не дошла ни одному админу.
    base_text = (success or SUCCESS_TEXT) if outcome.ok else SAVED_TEXT
    tz = await notify.timezone_for(context.session, context.assistant.id)
    await context.client.send_message(
        context.chat_id,
        f"{base_text}\nВремя: {notify.format_moment(slot.starts_at, tz)} ({tz.key})",
        # Вход в «Мои записи»: reply-клавиатура телефона уже снята на шаге контакта.
        reply_markup=notify.inline_markup(notify.records_button(), size=1),
    )


async def _offer_other_times(context) -> None:
    markup = await service.other_times_markup(context.session, context.assistant.id)
    await context.client.send_message(
        context.chat_id,
        SLOT_TAKEN_TEXT,
        reply_markup=markup or notify.remove_keyboard(),
    )


async def handle_message(context, message: dict) -> bool:
    """Шаги диалога, команда «Мои записи» и контакт; `False` — сообщение не наше."""
    text = str(message.get("text") or "").strip()
    if text.casefold() in BOOKING_COMMANDS:
        # /bookings — вход в «Мои записи»; остальные команды остаются ядру.
        await _records(context, "")
        return True
    dialog = await _dialog(context)
    if dialog is None:
        return False
    contact = message.get("contact")
    if text.startswith("/") and text.casefold() not in CANCEL_WORDS:
        # Команды (/start и прочие) остаются ядру: диалог их не перехватывает.
        return False
    if text.casefold() in CANCEL_WORDS:
        await service.clear_dialog(context.session, dialog)
        await context.client.send_message(
            context.chat_id, DIALOG_CANCELLED_TEXT, reply_markup=notify.remove_keyboard()
        )
        return True
    if dialog.step is DialogStep.NAME:
        if not text:
            await _ask_name(context)
            return True
        await service.save_dialog(
            context.session,
            dialog,
            client_name=text[:MAX_NAME_LENGTH],
            step=DialogStep.PHONE,
        )
        await _ask_phone(context)
        return True
    if dialog.step is DialogStep.PHONE:
        phone = service.normalize_phone(
            contact.get("phone_number") if isinstance(contact, dict) else text
        )
        if phone is None:
            await context.client.send_message(
                context.chat_id, PHONE_INVALID, reply_markup=notify.contact_keyboard()
            )
            return True
        await service.save_dialog(
            context.session, dialog, client_contact=phone, step=DialogStep.COMMENT
        )
        await context.client.send_message(
            context.chat_id, PHONE_SAVED, reply_markup=notify.remove_keyboard()
        )
        if dialog.ask_comment:
            await _ask_comment(context)
        else:
            await _finish(context, dialog, comment=None)
        return True
    if dialog.step is DialogStep.COMMENT:
        await _finish(context, dialog, comment=(text[:MAX_COMMENT_LENGTH] or None))
        return True
    return False


async def _records(context, arg: str) -> None:
    """«Мои записи»: активные заявки клиента с кнопками отмены и переноса."""
    del arg
    settings = await service.load_settings(context.session, context.assistant.id)
    views = await service.list_appointments(
        context.session,
        context.assistant.id,
        settings,
        channel=Channel.TELEGRAM,
        external_user_id=_external_id(context),
    )
    active = [view for view in views if view.status in CLIENT_STATUSES]
    if not active:
        await context.client.send_message(context.chat_id, NO_RECORDS_TEXT)
        return
    tz = await notify.timezone_for(context.session, context.assistant.id)
    lines = ["📋 Ваши записи:"]
    buttons: list[tuple[str, str]] = []
    for view in active:
        moments = view.pending_slot or view.slot
        lines.append(
            f"{notify.format_moment(view.slot.starts_at, tz)} — "
            f"{STATUS_LABELS.get(view.status, view.status)}"
        )
        stamp = notify.format_moment(moments.starts_at, tz)
        buttons.append((f"❌ {stamp}", f"{notify.CALLBACK_PREFIX}:cn:{view.id}"))
        if view.status is not AppointmentStatus.RESCHEDULE_PENDING:
            buttons.append((f"🔁 {stamp}", f"{notify.CALLBACK_PREFIX}:md:{view.id}"))
    await context.client.send_message(
        context.chat_id, "\n".join(lines), reply_markup=notify.inline_markup(buttons, size=1)
    )


async def _cancel_own(context, arg: str) -> None:
    try:
        appointment_id = UUID(arg)
    except ValueError:
        return
    await service.cancel_appointment(
        context.session,
        context.assistant,
        appointment_id,
        actor=EventActor.CLIENT,
        channel=Channel.TELEGRAM,
        external_user_id=_external_id(context),
        factory=_factory(context),
    )
    await context.client.send_message(context.chat_id, "Запись отменена, слот снова свободен.")


async def _reschedule_start(context, arg: str) -> None:
    try:
        appointment_id = UUID(arg)
    except ValueError:
        return
    settings = await service.load_settings(context.session, context.assistant.id)
    views = await service.list_appointments(
        context.session,
        context.assistant.id,
        settings,
        channel=Channel.TELEGRAM,
        external_user_id=_external_id(context),
    )
    if not any(view.id == appointment_id for view in views):
        await context.client.send_message(context.chat_id, "Запись не найдена.")
        return
    await _send_dates(context, appointment_id=appointment_id)


async def _reschedule_date(context, arg: str) -> None:
    appointment_part, _, day_part = arg.partition(":")
    try:
        appointment_id = UUID(appointment_part)
        day = datetime.strptime(day_part, notify.DATE_FORMAT).date()
    except ValueError:
        return
    settings = await service.load_settings(context.session, context.assistant.id)
    slots = await service.free_slots_of_day(context.session, context.assistant.id, settings, day)
    if not slots:
        await context.client.send_message(context.chat_id, "На этот день слотов не осталось.")
        await _send_dates(context, appointment_id=appointment_id)
        return
    tz = await notify.timezone_for(context.session, context.assistant.id)
    buttons = notify.time_buttons(slots, tz, appointment_id=appointment_id)
    await context.client.send_message(
        context.chat_id,
        TIMES_PROMPT,
        reply_markup=notify.inline_markup(buttons, size=notify.TIME_BUTTONS_PER_ROW),
    )


async def _reschedule_time(context, arg: str) -> None:
    appointment_part, _, epoch_part = arg.partition(":")
    try:
        appointment_id = UUID(appointment_part)
        starts_at = _slot_at_epoch(int(epoch_part))
    except ValueError:
        return
    slot = await service.slot_by_start(context.session, context.assistant.id, starts_at)
    if slot is None or slot.status is not SlotStatus.FREE:
        await context.client.send_message(context.chat_id, SLOT_TAKEN_TEXT)
        return
    appointment = await service.request_reschedule(
        context.session,
        context.assistant,
        appointment_id,
        slot_id=slot.id,
        channel=Channel.TELEGRAM,
        external_user_id=_external_id(context),
        factory=_factory(context),
        notify_admins=False,
    )
    outcome = await notify.notify_admins(
        context.session,
        context.assistant,
        appointment,
        kind="reschedule",
        factory=_factory(context),
    )
    await context.client.send_message(
        context.chat_id, RESCHEDULE_SENT_TEXT if outcome.ok else RESCHEDULE_SAVED_TEXT
    )


async def _decision(context, arg: str, *, approved: bool) -> None:
    if not _is_admin(context):
        await context.client.send_message(context.chat_id, NOT_ADMIN_TEXT)
        return
    try:
        appointment_id = UUID(arg)
    except ValueError:
        return
    if approved:
        appointment = await service.confirm_appointment(
            context.session,
            context.assistant,
            appointment_id,
            actor=EventActor.ADMIN,
            factory=_factory(context),
        )
    else:
        appointment = await service.decline_appointment(
            context.session,
            context.assistant,
            appointment_id,
            actor=EventActor.ADMIN,
            factory=_factory(context),
        )
    tz = await notify.timezone_for(context.session, context.assistant.id)
    slot = await context.session.get(BookingSlot, appointment.slot_id)
    text = notify.decision_text(appointment, slot=slot, tz=tz, approved=approved)
    # Карточка правится на месте: кнопки пропадают, решение остаётся в тексте.
    if not await notify.edit_card(context.client, context.chat_id, context.message_id, text):
        await context.client.send_message(context.chat_id, text)


async def _admin_confirm(context, arg: str) -> None:
    await _decision(context, arg, approved=True)


async def _admin_decline(context, arg: str) -> None:
    await _decision(context, arg, approved=False)


_HANDLERS = {
    "dt": _choose_date,
    "t": _choose_time,
    "nm": _use_profile_name,
    "cx": _cancel_dialog,
    "sk": _skip_comment,
    "rec": _records,
    "cn": _cancel_own,
    "md": _reschedule_start,
    "mdt": _reschedule_date,
    "mtt": _reschedule_time,
    "appr": _admin_confirm,
    "decl": _admin_decline,
}


async def handle_callback(context, payload: str) -> bool:
    """Точка входа кнопок `mod:booking:<action>:<arg>`."""
    action, _, arg = payload.partition(":")
    handler = _HANDLERS.get(action)
    if handler is None:
        return False
    try:
        await handler(context, arg)
    except Exception:  # кнопка не должна ронять обработку обновления Telegram
        logger.exception("Записи: кнопка «%s» не обработана", payload)
        return True
    return True
