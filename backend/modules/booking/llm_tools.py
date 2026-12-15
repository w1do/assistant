"""Инструменты записи для консультанта: свободные слоты, удержание времени и статус.

Ядро отдаёт эти инструменты модели, только когда модуль установлен на проект и
включён у ассистента (`registry.register_llm_tool`). Модель не создаёт запись сама и
не называет время забронированным: она вызывает инструмент, а переходы делает
`service.py` условными `UPDATE` по статусу слота. Ответ инструмента — словарь:
`reply` — готовая фраза клиенту о фактическом состоянии (её подставляет гард), а
`committed` — признак того, что время действительно удержано или запись существует
(его читает гард ответа, см. `registry.LLM_TOOL_COMMITTED_KEY`); служебные поля
(идентификаторы, ISO-время, реквизиты) нужны модели для следующего шага и клиенту
как есть не пересказываются.

Ошибки типизированы: `no_slots` — свободных окон нет, `day_outside_horizon` — день
вне горизонта записи, `day_off` — нерабочий день, `slot_argument_invalid` — не
передан или не разобран `slot_id`/`starts_at`, `slot_not_found` — такого слота нет
в расписании, `slot_unavailable` — время заняли или оно прошло,
`payment_not_configured` — реквизиты не заполнены, `tool_failed` — сбой внутри
модуля. Ошибка не подтверждает запись и не обещает брони.
"""

import logging
from datetime import date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import AppError
from app.core.modules.runtime import LLMToolContext
from app.shared.time import ensure_utc, utcnow

from . import grid, notify, service
from .models import ACTIVE_STATUSES, AppointmentStatus, BookingAppointment, BookingSlot, SlotStatus
from .receipt import format_money
from .schemas import PaymentInfo, Settings

logger = logging.getLogger(__name__)

# Сколько дней и времён инструмент показывает модели за один вызов.
MAX_FREE_DAYS = 5
MAX_TIMES_PER_DAY = 6
MAX_NAME_LENGTH = 255
MAX_CONTACT_LENGTH = 255
MAX_COMMENT_LENGTH = 2000

WEEKDAY_LABELS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MONTH_LABELS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

NO_SLOTS_REPLY = "Свободных окон на ближайшие дни нет — расписание обновляется каждый день."
PAST_DAY_REPLY = "Этот день уже прошёл — свободное время ищем начиная с {today}."
HORIZON_REPLY = "На этот день запись ещё не открыта: расписание видно до {last}."
DAY_OFF_REPLY = "{day} — нерабочий день, приёма нет. Выберите другую дату."
SLOT_UNAVAILABLE_REPLY = "Это время уже заняли. Давайте выберем другое."
SLOT_PAST_REPLY = "Это время уже прошло. Давайте выберем другое."
SLOT_ARGUMENT_INVALID_REPLY = "Не понял, какое время вы выбрали. Назовите дату и время ещё раз."
SLOT_NOT_FOUND_REPLY = "Не нашёл это время в расписании. Назовите, пожалуйста, другое время."
PAYMENT_NOT_CONFIGURED_REPLY = (
    "Оплата онлайн сейчас недоступна: реквизиты ещё не заполнены. "
    "Мы уже сообщили об этом — загляните чуть позже."
)
TOOL_FAILED_REPLY = "Не получилось проверить календарь — попробуйте ещё раз через минуту."
NO_APPOINTMENT_REPLY = "Активной записи у вас нет."

FREE_SLOTS_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "booking_free_slots",
        "description": (
            "Показывает свободные даты и время записи из календаря ассистента. Вызывай, "
            "когда клиент хочет записаться или спрашивает свободное время. В ответе только "
            "реальные свободные слоты: называй клиенту время из ответа инструмента, не "
            "придумывай окна сам и запоминай `slot_id` — его передаёт booking_hold."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "date": {
                    "type": "string",
                    "description": (
                        "День, который назвал клиент, в формате YYYY-MM-DD. Без него "
                        "инструмент вернёт ближайшие дни со свободными окнами."
                    ),
                }
            },
        },
    },
}

HOLD_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "booking_hold",
        "description": (
            "Занимает выбранное клиентом время в календаре до оплаты предоплаты. Вызывай "
            "только после того, как клиент согласился на конкретное время из ответа "
            "booking_free_slots, и передай `slot_id` этого окна — это тот же слот, дату и "
            "время сам не пересчитывай. В ответе сумма, реквизиты, получатель и срок "
            "оплаты — назови их клиенту целиком и попроси прислать чек. Если инструмент "
            "вернул ошибку, время не занято: предложи другое окно, не обещая брони."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "slot_id": {
                    "type": "string",
                    "description": (
                        "Идентификатор слота `slot_id` из ответа booking_free_slots — "
                        "предпочтительный аргумент"
                    ),
                },
                "starts_at": {
                    "type": "string",
                    "description": (
                        "Начало выбранного слота в ISO-8601 со смещением, как в ответе "
                        "свободных окон; нужен, только если `slot_id` не передан"
                    ),
                },
                "client_name": {
                    "type": "string",
                    "description": "Имя клиента, как он представился",
                },
                "client_contact": {
                    "type": "string",
                    "description": "Телефон или @username для связи по записи",
                },
                "comment": {
                    "type": "string",
                    "description": "Пожелание клиента к записи, если он его назвал",
                },
            },
            "required": ["client_name", "client_contact"],
        },
    },
}

STATUS_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "booking_status",
        "description": (
            "Показывает текущую запись этого клиента: время, статус, а при ожидании оплаты — "
            "сумму, реквизиты и срок. Вызывай, когда клиент спрашивает про свою запись, "
            "просит реквизиты ещё раз или не понимает, записан ли он. Чужие записи "
            "инструмент не показывает."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}


def tool_error(code: str, message: str, reply: str | None = None) -> dict[str, Any]:
    """Ошибка инструмента для модели: структура плюс честная фраза клиенту."""
    error: dict[str, Any] = {"error": {"code": code, "message": message}}
    if reply:
        error["reply"] = reply
    return error


def day_label(day: date) -> str:
    """«пн, 12 января 2026»: подписи с годом, чтобы модель не угадывала дату."""
    month = MONTH_LABELS[day.month - 1]
    return f"{WEEKDAY_LABELS[day.weekday()]}, {day.day} {month} {day.year}"


def moment_label(moment: datetime, tz: ZoneInfo) -> str:
    """Время в таймзоне ассистента — то, что видит клиент."""
    return notify.format_moment(moment, tz)


def slot_payload(slot: BookingSlot, tz: ZoneInfo) -> dict[str, Any]:
    """Слот для модели: идентификатор для удержания, ISO-время и время в таймзоне."""
    local = slot.starts_at.astimezone(tz)
    return {
        "slot_id": str(slot.id),
        "starts_at": ensure_utc(slot.starts_at).isoformat(),
        "date": local.date().isoformat(),
        "label": day_label(local.date()),
        "time": local.strftime(notify.TIME_LABEL),
    }


def free_days_reply(settings: Settings, days: list[tuple[date, list[BookingSlot]]]) -> str:
    """Фраза клиенту со свободными окнами: только даты и время."""
    if not days:
        return NO_SLOTS_REPLY
    tz = grid.zone(settings)
    parts: list[str] = []
    for day, slots in days:
        times = ", ".join(
            slot.starts_at.astimezone(tz).strftime(notify.TIME_LABEL) for slot in slots
        )
        parts.append(f"{day_label(day)} — {times}")
    return "Свободное время: " + "; ".join(parts) + ". Какое окно вам удобнее?"


def payment_reply(payment: PaymentInfo, settings: Settings) -> str:
    """Фраза клиенту: сумма, реквизиты, получатель и срок оплаты из настроек."""
    tz = grid.zone(settings)
    return (
        f"Время удержано за вами и ждёт оплаты до {moment_label(payment.deadline, tz)} "
        f"({tz.key}).\n"
        f"Предоплата — {format_money(payment.amount)} ₽.\n"
        f"Реквизиты: {payment.details}\n"
        f"Получатель: {payment.recipient}\n"
        "Пришлите сюда чек об оплате — скриншот или PDF."
    )


def booked_reply(appointment: BookingAppointment, slot: BookingSlot, settings: Settings) -> str:
    """Фраза клиенту о боевой записи без предоплаты."""
    tz = grid.zone(settings)
    return f"Вы записаны на {moment_label(slot.starts_at, tz)} ({tz.key}). Ждём вас!"


async def _slot_of(context: LLMToolContext, appointment: BookingAppointment) -> BookingSlot:
    """Слот заявки: он существует, пока существует заявка."""
    slot = await context.session.get(BookingSlot, appointment.slot_id)
    if slot is None:  # pragma: no cover - слот удаляется вместе с заявкой
        raise AppError("Слот заявки не найден")
    return slot


async def _free_days_with_slots(
    context: LLMToolContext, settings: Settings
) -> list[tuple[date, list[BookingSlot]]]:
    """Ближайшие дни со свободными слотами — не больше MAX_FREE_DAYS дней."""
    days = await service.free_days(
        context.session, context.assistant.id, settings, limit=MAX_FREE_DAYS
    )
    result: list[tuple[date, list[BookingSlot]]] = []
    for day in days:
        slots = await service.free_slots_of_day(
            context.session, context.assistant.id, settings, day
        )
        if slots:
            result.append((day, slots[:MAX_TIMES_PER_DAY]))
    return result


def _parse_day(value: Any) -> date | None:
    """День из аргумента модели; мусор и пустое значение — «не назван»."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _reject_day(settings: Settings, day: date) -> dict[str, Any] | None:
    """Ответ вместо окон, если день вне горизонта записи или нерабочий."""
    current = utcnow().astimezone(grid.zone(settings)).date()
    if day < current:
        reply = PAST_DAY_REPLY.format(today=day_label(current))
        return tool_error("day_outside_horizon", reply, reply)
    last_day = service.horizon_end(settings, current)
    if day > last_day:
        reply = HORIZON_REPLY.format(last=day_label(last_day))
        return tool_error("day_outside_horizon", reply, reply)
    if day.weekday() not in settings.work_days:
        reply = DAY_OFF_REPLY.format(day=day_label(day))
        return tool_error("day_off", reply, reply)
    return None


def _parse_slot_id(value: Any) -> UUID | None:
    """Идентификатор слота из аргумента модели; мусор и пустое значение — «не назван»."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return UUID(value.strip())
    except ValueError:
        return None


def _parse_moment(value: Any, tz: ZoneInfo) -> datetime | None:
    """Начало слота из аргумента модели: ISO-8601, наивное время — по таймзоне."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment.replace(tzinfo=tz) if moment.tzinfo is None else moment


def _client_name(arguments: dict[str, Any]) -> str:
    name = str(arguments.get("client_name") or "").strip()
    return name[:MAX_NAME_LENGTH] if name else "Клиент"


def _client_contact(arguments: dict[str, Any]) -> str | None:
    raw = str(arguments.get("client_contact") or "").strip()
    if not raw:
        return None
    # Телефон нормализуется так же, как в диалоге бота; @username остаётся текстом.
    return (service.normalize_phone(raw) or raw)[:MAX_CONTACT_LENGTH]


def _comment(arguments: dict[str, Any]) -> str | None:
    comment = str(arguments.get("comment") or "").strip()
    return comment[:MAX_COMMENT_LENGTH] or None


async def _notify_payment_setup(context: LLMToolContext) -> None:
    """Карточка администратору: без реквизитов клиент не может оплатить запись."""
    await notify.notify_admins_message(
        context.session,
        context.assistant,
        notify.payment_setup_card(context.assistant),
    )


async def _active_appointment(context: LLMToolContext) -> BookingAppointment | None:
    """Текущая запись клиента по паре канал + внешний ID; чужие не возвращаются."""
    return await context.session.scalar(
        select(BookingAppointment)
        .where(
            BookingAppointment.assistant_id == context.assistant.id,
            BookingAppointment.client_channel == context.channel,
            BookingAppointment.client_external_id == context.external_user_id,
            BookingAppointment.status.in_(ACTIVE_STATUSES),
        )
        .order_by(BookingAppointment.created_at)
        .limit(1)
    )


SAME_SLOT_REPLY = "Время уже удержано за вами, срок оплаты не меняется."
OTHER_SLOT_REPLY = "У вас уже есть запись, которая ждёт оплаты, — второе время не удерживаю."


def _held_payload(
    appointment: BookingAppointment,
    slot: BookingSlot,
    settings: Settings,
    *,
    repeated: bool,
) -> dict[str, Any]:
    """Ответ удержания: та же запись и те же данные оплаты при повторе."""
    lead = SAME_SLOT_REPLY if repeated else OTHER_SLOT_REPLY
    payment = service.payment_info(service.appointment_view(appointment, slot), settings)
    return {
        "status": str(appointment.status),
        "committed": True,
        "appointment_id": str(appointment.id),
        "amount": payment.amount if payment is not None else None,
        "details": payment.details if payment is not None else None,
        "recipient": payment.recipient if payment is not None else None,
        "deadline": payment.deadline.isoformat() if payment is not None else None,
        "reply": f"{lead}\n{payment_reply(payment, settings)}" if payment else lead,
    }


async def _chosen_slot(
    context: LLMToolContext, arguments: dict[str, Any], settings: Settings
) -> tuple[BookingSlot | None, str | None]:
    """Слот по `slot_id` или `starts_at` и причина, если его найти не удалось."""
    raw_slot_id = arguments.get("slot_id")
    raw_starts_at = arguments.get("starts_at")
    slot_id = _parse_slot_id(raw_slot_id)
    starts_at = (
        _parse_moment(raw_starts_at, grid.zone(settings))
        if isinstance(raw_starts_at, str) and raw_starts_at.strip()
        else None
    )
    if slot_id is None and starts_at is None:
        return None, "invalid"
    slot = None
    if slot_id is not None:
        slot = await service.slot_by_id(context.session, context.assistant.id, slot_id)
    if slot is None and starts_at is not None:
        slot = await service.slot_by_start(context.session, context.assistant.id, starts_at)
    if slot is None:
        return None, "not_found"
    return slot, None


async def free_slots(context: LLMToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    """Свободные даты и время по настройкам: только статус `free` и горизонт."""
    try:
        settings = await service.load_settings(context.session, context.assistant.id)
        requested = _parse_day(arguments.get("date"))
        if requested is not None:
            rejected = _reject_day(settings, requested)
            if rejected is not None:
                return rejected
            slots = await service.free_slots_of_day(
                context.session, context.assistant.id, settings, requested
            )
            days = [(requested, slots[:MAX_TIMES_PER_DAY])] if slots else []
        else:
            days = await _free_days_with_slots(context, settings)
    except Exception:
        logger.warning("Записи: инструмент свободных слотов упал", exc_info=True)
        return tool_error("tool_failed", TOOL_FAILED_REPLY, TOOL_FAILED_REPLY)
    if not days:
        return tool_error("no_slots", NO_SLOTS_REPLY, NO_SLOTS_REPLY)
    tz = grid.zone(settings)
    return {
        "timezone": settings.timezone,
        "days": [
            {
                "date": day.isoformat(),
                "label": day_label(day),
                "slots": [slot_payload(slot, tz) for slot in slots],
            }
            for day, slots in days
        ],
        "reply": free_days_reply(settings, days),
    }


async def hold(context: LLMToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    """Удерживает слот до оплаты и отдаёт сумму, реквизиты, получателя и срок.

    Слот берётся по `slot_id` из ответа свободных окон, а по `starts_at` — только
    для совместимости с прежними вызовами.
    Повтор с тем же слотом для того же клиента идемпотентен: возвращается та же
    запись, тот же срок, вторая запись не создаётся. Если у клиента уже есть
    неоплаченная запись, второй слот не занимается — возвращается она же.
    """
    try:
        settings = await service.load_settings(context.session, context.assistant.id)
        slot, problem = await _chosen_slot(context, arguments, settings)
        # Идемпотентность проверяется до статуса слота: повтор с тем же временем видит
        # уже `held` слот и должен вернуть ту же запись, а не ошибку.
        existing = await service.awaiting_payment_appointment(
            context.session,
            context.assistant.id,
            channel=context.channel,
            external_user_id=context.external_user_id,
        )
        if existing is not None:
            existing_slot = await _slot_of(context, existing)
            repeated = slot is not None and existing.slot_id == slot.id
            return _held_payload(existing, existing_slot, settings, repeated=repeated)
        if slot is None:
            if problem == "invalid":
                return tool_error(
                    "slot_argument_invalid",
                    "Слот не разобран: передайте `slot_id` из ответа booking_free_slots",
                    SLOT_ARGUMENT_INVALID_REPLY,
                )
            return tool_error(
                "slot_not_found",
                "Слот не найден в расписании по переданному `slot_id`/`starts_at`",
                SLOT_NOT_FOUND_REPLY,
            )
        if ensure_utc(slot.starts_at) <= utcnow():
            return tool_error("slot_unavailable", "Слот уже прошёл", SLOT_PAST_REPLY)
        if slot.status is not SlotStatus.FREE:
            return tool_error("slot_unavailable", SLOT_UNAVAILABLE_REPLY, SLOT_UNAVAILABLE_REPLY)
        appointment = await service.create_appointment(
            context.session,
            context.assistant,
            slot_id=slot.id,
            channel=context.channel,
            external_user_id=context.external_user_id,
            client_name=_client_name(arguments),
            client_contact=_client_contact(arguments),
            comment=_comment(arguments),
        )
    except AppError as exc:
        if exc.code == "payment_not_configured":
            await _notify_payment_setup(context)
            return tool_error(
                "payment_not_configured",
                service.PAYMENT_NOT_CONFIGURED_TEXT,
                PAYMENT_NOT_CONFIGURED_REPLY,
            )
        if exc.code == "slot_unavailable":
            reply = SLOT_PAST_REPLY if "прошёл" in exc.message else SLOT_UNAVAILABLE_REPLY
            return tool_error("slot_unavailable", exc.message, reply)
        logger.warning("Записи: удержание слота не выполнено: %s", exc.message)
        return tool_error("tool_failed", TOOL_FAILED_REPLY, TOOL_FAILED_REPLY)
    except SQLAlchemyError:
        logger.warning("Записи: удержание слота упало на базе", exc_info=True)
        return tool_error("tool_failed", TOOL_FAILED_REPLY, TOOL_FAILED_REPLY)
    except Exception:
        logger.warning("Записи: удержание слота упало", exc_info=True)
        return tool_error("tool_failed", TOOL_FAILED_REPLY, TOOL_FAILED_REPLY)
    if appointment.status is AppointmentStatus.BOOKED:
        # Предоплата выключена: запись сразу боевая, шаг оплаты пропускается.
        return {
            "status": str(appointment.status),
            "committed": True,
            "appointment_id": str(appointment.id),
            "slot": slot_payload(slot, grid.zone(settings)),
            "reply": booked_reply(appointment, slot, settings),
        }
    return _held_payload(appointment, slot, settings, repeated=False)


async def status(context: LLMToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    """Состояние текущей записи клиента: только его пара канал + внешний ID."""
    del arguments
    try:
        settings = await service.load_settings(context.session, context.assistant.id)
        appointment = await _active_appointment(context)
        if appointment is None:
            return {"status": "none", "reply": NO_APPOINTMENT_REPLY}
        slot = await _slot_of(context, appointment)
    except Exception:
        logger.warning("Записи: инструмент статуса упал", exc_info=True)
        return tool_error("tool_failed", TOOL_FAILED_REPLY, TOOL_FAILED_REPLY)
    tz = grid.zone(settings)
    payload: dict[str, Any] = {
        "status": str(appointment.status),
        "committed": True,
        "slot": slot_payload(slot, tz),
        "receipt_review": appointment.receipt_review,
    }
    if appointment.status is AppointmentStatus.AWAITING_PAYMENT:
        payment = service.payment_info(service.appointment_view(appointment, slot), settings)
        payload["amount"] = payment.amount if payment is not None else None
        payload["details"] = payment.details if payment is not None else None
        payload["recipient"] = payment.recipient if payment is not None else None
        payload["deadline"] = payment.deadline.isoformat() if payment is not None else None
        payload["reply"] = (
            service.RECEIPT_REVIEW_SHORT_TEXT
            if payment is None or appointment.receipt_review
            else payment_reply(payment, settings)
        )
        return payload
    payload["reply"] = booked_reply(appointment, slot, settings)
    return payload


TOOLS: tuple[tuple[dict[str, Any], Any], ...] = (
    (FREE_SLOTS_SPEC, free_slots),
    (HOLD_SPEC, hold),
    (STATUS_SPEC, status),
)
