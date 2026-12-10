"""Помощники тестов модуля «Записи»: пакет, проект, ключ API и время."""

import importlib
import json
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest_asyncio

from app.modules.assistants.models import Assistant
from app.modules.public_api.keys import new_api_key
from app.shared.time import utcnow
from tests.modules_support import (
    assistant_module_row,
    install_module_row,
    make_account_rows,
)

BOOKING_KEY = "booking"
MODULES_DIR = Path(__file__).resolve().parents[1] / "modules"
BOT_TOKEN = "123456:VALID_TEST_TOKEN"
ADMIN_TG_ID = 555001
CLIENT_TG_ID = 777001
TZ_NAME = "Europe/Moscow"
TZ = ZoneInfo(TZ_NAME)


def today(offset: int = 0) -> date:
    """Локальный день ассистента со сдвигом от текущего момента."""
    return (datetime.now(TZ) + timedelta(days=offset)).date()


def at(day: date, hhmm: str) -> datetime:
    """Локальное время ассистента → aware UTC."""
    hours, minutes = (int(part) for part in hhmm.split(":"))
    return datetime.combine(day, clock_time(hours, minutes), tzinfo=TZ).astimezone(UTC)


def settings_body(**overrides) -> dict:
    """Тело PUT /settings: расписание по умолчанию плюс переопределения."""
    body = {
        "timezone": TZ_NAME,
        "slot_duration_minutes": 60,
        "work_days": [0, 1, 2, 3, 4, 5, 6],
        "work_start": "09:00",
        "work_end": "12:00",
        "breaks": [],
        "horizon_days": 14,
        "prepayment_enabled": False,
        "prepayment_amount": 0,
        "payment_details": "",
        "payment_recipient": "",
        "payment_hold_minutes": 30,
        "receipt_max_attempts": 3,
        "client_reminder_enabled": True,
        "client_reminder_hours": 24,
        "auto_release_enabled": True,
    }
    body.update(overrides)
    return body


def prepayment_body(**overrides) -> dict:
    """Тело PUT /settings с включённой предоплатой: сумма 7 500 ₽ и карта мастера."""
    body = {
        "prepayment_enabled": True,
        "prepayment_amount": 7500,
        "payment_details": "Сбербанк, карта 2202 2000 0000 1234, Иванов Иван Иванович",
        "payment_recipient": "Иванов Иван Иванович",
    }
    body.update(overrides)
    return body


def receipt_json(chat, **fields) -> str:
    """Ответ vision-модели на чек: поля по умолчанию — успешная оплата 7 500 ₽."""
    data = {
        "is_receipt": True,
        "status": "success",
        "amount": 7500,
        "currency": "RUB",
        "recipient_name": "Иванов Иван Иванович",
        "recipient_account_tail": "1234",
        "paid_at": utcnow().isoformat(),
    }
    data.update(fields)
    chat.vision_reply = json.dumps(data, ensure_ascii=False)
    return chat.vision_reply


async def seed_booking(
    session_factory, *, admin_ids: tuple[int, ...] = (ADMIN_TG_ID,)
) -> tuple[UUID, UUID, str]:
    """Проект, ассистент с админами, ключ API и включённый модуль «Записи»."""
    workspace_id, assistant_id = await make_account_rows(session_factory, bot_token=BOT_TOKEN)
    async with session_factory() as session:
        assistant = await session.get(Assistant, assistant_id)
        assistant.admin_ids = list(admin_ids)
        api_key, value = new_api_key(assistant_id)
        session.add(api_key)
        await session.commit()
    await install_module_row(session_factory, workspace_id, key=BOOKING_KEY)
    await assistant_module_row(session_factory, assistant_id, key=BOOKING_KEY, enabled=True)
    return workspace_id, assistant_id, value


def panel_url(workspace_id, assistant_id, path: str = "") -> str:
    return f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/modules/booking{path}"


def public_url(path: str) -> str:
    return f"/api/v1/public/modules/booking{path}"


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def put_settings(client, token: str, workspace_id, assistant_id, **overrides) -> dict:
    response = await client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(**overrides),
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def slots_of_day(
    client,
    token: str,
    workspace_id,
    assistant_id,
    day: date,
    *,
    date_to: date | None = None,
) -> dict:
    response = await client.get(
        panel_url(
            workspace_id,
            assistant_id,
            f"/slots?date_from={day}&date_to={date_to or day}",
        ),
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def public_slots(client, key: str, day: date, *, date_to: date | None = None) -> dict:
    response = await client.get(
        public_url(f"/slots?date_from={day}&date_to={date_to or day}"),
        headers=auth(key),
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest_asyncio.fixture(name="telegram_booking")
async def telegram_booking_fixture(modules_db, telegram, monkeypatch) -> object:
    """Карточки админам и сообщения клиентам уходят в мок Telegram."""
    notify = importlib.import_module("ext_modules.booking.notify")
    monkeypatch.setattr(notify, "default_factory", lambda: telegram.factory)
    return telegram


@pytest_asyncio.fixture(name="receipt_chat")
async def receipt_chat_fixture(chat, monkeypatch) -> object:
    """Разбор чека идёт фейковой моделью: платформенного ключа LLM в тестах нет."""
    receipt = importlib.import_module("ext_modules.booking.receipt")
    monkeypatch.setattr(receipt, "chat_model_for", lambda workspace: chat)
    return chat


def cards_to(telegram, chat_id: int) -> list[dict]:
    """Отправленные в чат сообщения вместе с разметкой кнопок."""
    return [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == chat_id
    ]


def texts_to(telegram, chat_id: int) -> list[str]:
    return [str(payload.get("text", "")) for payload in cards_to(telegram, chat_id)]


def parse(moment: str) -> datetime:
    return datetime.fromisoformat(moment)


async def finish_slot(session_factory, slot_id, *, minutes_ago: int = 10) -> None:
    """Время окончания слота в прошлом: слот завершился, но дата начала не меняется."""
    models = importlib.import_module("ext_modules.booking.models")
    async with session_factory() as session:
        slot = await session.get(models.BookingSlot, UUID(str(slot_id)))
        slot.ends_at = utcnow() - timedelta(minutes=minutes_ago)
        await session.commit()


async def seed_slots(
    session_factory,
    assistant_id: UUID,
    day: date,
    *,
    work_start: str = "09:00",
    work_end: str = "12:00",
) -> list[UUID]:
    """Расписание на день и сетка по нему: возвращает id свободных слотов."""
    service = importlib.import_module("ext_modules.booking.service")
    schemas = importlib.import_module("ext_modules.booking.schemas")
    async with session_factory() as session:
        settings = await service.save_settings(
            session,
            assistant_id,
            schemas.Settings(
                timezone=TZ_NAME,
                work_start=work_start,
                work_end=work_end,
                work_days=[day.weekday()],
            ),
        )
        await service.regenerate_grid(session, assistant_id, settings)
        slots = await service.free_slots(session, assistant_id, settings, day, day)
        return [slot.id for slot in slots]
