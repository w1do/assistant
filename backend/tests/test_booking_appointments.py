"""Заявки модуля «Записи»: публичный API, карточки админам, перенос и напоминания."""

import importlib
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.shared.enums import Role
from app.shared.time import utcnow
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    at,
    auth,
    cards_to,
    panel_url,
    parse,
    public_slots,
    public_url,
    put_settings,
    seed_booking,
    slots_of_day,
    telegram_booking_fixture,
    texts_to,
    today,
)
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
)

pytestmark = pytest.mark.parametrize("modules_env", [{"local_dir": MODULES_DIR}], indirect=True)


async def _schedule_day(modules_client, owner, workspace_id, assistant_id, day, **overrides):
    """Расписание на один день: 09:00–11:00, два слота по часу."""
    body = {"work_days": [day.weekday()], "work_start": "09:00", "work_end": "11:00"}
    body.update(overrides)
    return await put_settings(modules_client, owner["token"], workspace_id, assistant_id, **body)


async def _book(
    client, api_key: str, slot_id: str, *, external_id: str = str(CLIENT_TG_ID)
) -> dict:
    response = await client.post(
        public_url("/appointments"),
        json={
            "slot_id": slot_id,
            "channel": "telegram",
            "external_user_id": external_id,
            "client_name": "Анна",
            "client_contact": "@anna",
            "comment": "Хочу короткую стрижку",
        },
        headers=auth(api_key),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_public_booking_sends_card_and_confirm_marks_slot_busy(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)

    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])

    assert appointment["status"] == "pending"
    assert appointment["slot"]["id"] == slots["items"][0]["id"]
    assert appointment["client_contact"] == "@anna"
    cards = cards_to(telegram_booking, ADMIN_TG_ID)
    assert len(cards) == 1
    assert "Новая заявка на запись" in cards[0]["text"]
    assert "mod:booking:appr:" in str(cards[0]["reply_markup"])
    assert "mod:booking:decl:" in str(cards[0]["reply_markup"])

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.status_code == 200, detail.text
    assert [event["kind"] for event in detail.json()["events"]] == ["created"]
    assert detail.json()["events"][0]["actor"] == "client"

    confirmed = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    slot = next(item for item in day["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "busy"
    assert slot["appointment"]["status"] == "confirmed"
    assert any("Запись подтверждена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))


async def test_decline_frees_slot_and_records_reason(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])

    declined = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/decline"),
        json={"reason": "мастер занят"},
        headers=auth(owner["token"]),
    )

    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == "declined"
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    slot = next(item for item in day["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "free"
    assert slot["appointment"] is None

    again = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "invalid_status"


async def test_second_client_gets_409_for_taken_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    await _book(modules_client, api_key, slots["items"][0]["id"])

    second = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "api",
            "external_user_id": "avito-7",
            "client_name": "Второй клиент",
            "client_contact": "+79995554433",
        },
        headers=auth(api_key),
    )

    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] == "slot_unavailable"
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert len(listed.json()["items"]) == 1


async def test_client_cancel_and_foreign_appointment(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])

    foreign = await modules_client.post(
        public_url(f"/appointments/{appointment['id']}/cancel"),
        json={"channel": "telegram", "external_user_id": "999999"},
        headers=auth(api_key),
    )
    assert foreign.status_code == 404, foreign.text

    cancelled = await modules_client.post(
        public_url(f"/appointments/{appointment['id']}/cancel"),
        json={"channel": "telegram", "external_user_id": str(CLIENT_TG_ID)},
        headers=auth(api_key),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    # Клиент API видит журнал: push-уведомлений в его канале нет.
    assert [event["kind"] for event in cancelled.json()["events"]] == ["created", "cancelled"]
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    slot = next(item for item in day["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "free"

    repeated = await modules_client.post(
        public_url(f"/appointments/{appointment['id']}/cancel"),
        json={"channel": "telegram", "external_user_id": str(CLIENT_TG_ID)},
        headers=auth(api_key),
    )
    assert repeated.status_code == 409, repeated.text
    assert repeated.json()["error"]["code"] == "invalid_status"


async def test_reschedule_waits_for_admin_and_moves_slots(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    old_slot, new_slot = slots["items"]
    appointment = await _book(modules_client, api_key, old_slot["id"])
    await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )

    requested = await modules_client.post(
        public_url(f"/appointments/{appointment['id']}/reschedule"),
        json={
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "slot_id": new_slot["id"],
        },
        headers=auth(api_key),
    )

    assert requested.status_code == 200, requested.text
    assert requested.json()["status"] == "reschedule_pending"
    assert requested.json()["pending_slot"]["id"] == new_slot["id"]
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    statuses = {item["id"]: item["status"] for item in day["items"]}
    assert statuses[old_slot["id"]] == "busy"
    assert statuses[new_slot["id"]] == "pending"
    assert any("Запрос переноса" in text for text in texts_to(telegram_booking, ADMIN_TG_ID))

    confirmed = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["slot"]["id"] == new_slot["id"]
    assert confirmed.json()["pending_slot"] is None
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    statuses = {item["id"]: item["status"] for item in day["items"]}
    assert statuses[old_slot["id"]] == "free"
    assert statuses[new_slot["id"]] == "busy"

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert "reschedule_requested" in kinds
    assert "reschedule_confirmed" in kinds


async def test_reschedule_declined_keeps_old_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    old_slot, new_slot = slots["items"]
    appointment = await _book(modules_client, api_key, old_slot["id"])
    await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )
    await modules_client.post(
        public_url(f"/appointments/{appointment['id']}/reschedule"),
        json={
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "slot_id": new_slot["id"],
        },
        headers=auth(api_key),
    )

    declined = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/decline"),
        json={"reason": "в это время занято"},
        headers=auth(owner["token"]),
    )

    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == "confirmed"
    assert declined.json()["slot"]["id"] == old_slot["id"]
    assert declined.json()["pending_slot"] is None
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    statuses = {item["id"]: item["status"] for item in day["items"]}
    assert statuses[old_slot["id"]] == "busy"
    assert statuses[new_slot["id"]] == "free"
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert "reschedule_declined" in [event["kind"] for event in detail.json()["events"]]


async def test_reminders_are_sent_once(modules_client, modules_db, telegram_booking) -> None:
    service = importlib.import_module("ext_modules.booking.service")
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(
        modules_client,
        owner,
        workspace_id,
        assistant_id,
        target,
        pending_reminder_minutes=30,
        client_reminder_hours=48,
    )
    slots = await public_slots(modules_client, api_key, target)
    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])
    # Заявка «висит» дольше порога напоминания админам.
    async with modules_db() as session:
        row = await service.get_appointment(session, assistant_id, UUID(appointment["id"]))
        row.created_at = utcnow() - timedelta(minutes=90)
        await session.commit()

    ctx = {
        "deps": SimpleNamespace(
            session_factory=modules_db, telegram_factory=telegram_booking.factory
        )
    }
    await scheduled.send_reminders(ctx)
    await scheduled.send_reminders(ctx)

    admin_texts = texts_to(telegram_booking, ADMIN_TG_ID)
    assert sum("Заявка ждёт подтверждения" in text for text in admin_texts) == 1

    await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )
    await scheduled.send_reminders(ctx)
    await scheduled.send_reminders(ctx)

    client_texts = texts_to(telegram_booking, CLIENT_TG_ID)
    assert sum("Напоминаем о записи" in text for text in client_texts) == 1
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert kinds.count("reminder_admin") == 1
    assert kinds.count("reminder_client") == 1


async def test_grid_refill_cron_creates_slots(modules_db) -> None:
    service = importlib.import_module("ext_modules.booking.service")
    schemas = importlib.import_module("ext_modules.booking.schemas")
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    del workspace_id
    target = today(2)
    async with modules_db() as session:
        await service.save_settings(
            session,
            assistant_id,
            schemas.Settings(work_days=[target.weekday()], work_start="09:00", work_end="10:00"),
        )

    ctx = {"deps": SimpleNamespace(session_factory=modules_db, telegram_factory=None)}
    await scheduled.refill_grid(ctx)

    async with modules_db() as session:
        settings = await service.load_settings(session, assistant_id)
        slots = await service.free_slots(session, assistant_id, settings, target, target)
    assert len(slots) == 1
    assert parse(slots[0].starts_at.isoformat()) == at(target, "09:00")


async def test_slot_statuses_follow_appointment_flow(modules_client, modules_db) -> None:
    """Роли: оператор читает заявку, но не решает по ней."""
    from tests.conftest import register_and_login
    from tests.modules_support import add_membership

    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    editor = await register_and_login(modules_client, email="booking-operator@example.com")
    await add_membership(modules_db, workspace_id, editor["id"], Role.EDITOR)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])

    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(editor["token"]),
    )
    declined = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/decline"),
        json={"reason": "оператор"},
        headers=auth(editor["token"]),
    )

    assert listed.status_code == 200, listed.text
    assert len(listed.json()["items"]) == 1
    assert declined.status_code == 403, declined.text


async def test_admin_cancel_frees_slot_and_notifies_client(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await _schedule_day(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)
    appointment = await _book(modules_client, api_key, slots["items"][0]["id"])

    cancelled = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/cancel"),
        json={"reason": "мастер заболел"},
        headers=auth(owner["token"]),
    )

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    day = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    slot = next(item for item in day["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "free"
    assert any(
        "отменена администратором" in text for text in texts_to(telegram_booking, CLIENT_TG_ID)
    )
