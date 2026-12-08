"""Автоосвобождение слотов модуля «Записи»: завершившиеся слоты и статус completed."""

import importlib
from types import SimpleNamespace

import pytest

from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    CLIENT_TG_ID,
    MODULES_DIR,
    auth,
    finish_slot,
    panel_url,
    public_slots,
    public_url,
    put_settings,
    seed_booking,
    seed_slots,
    telegram_booking_fixture,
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


def cron_ctx(session_factory, telegram) -> dict:
    return {
        "deps": SimpleNamespace(session_factory=session_factory, telegram_factory=telegram.factory)
    }


async def _confirmed_slot(modules_client, owner, workspace_id, assistant_id, api_key, target):
    """Слот с подтверждённой заявкой: возвращает (слот, заявка)."""
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="11:00",
    )
    slots = await public_slots(modules_client, api_key, target)
    created = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Анна",
            "client_contact": "@anna",
        },
        headers=auth(api_key),
    )
    assert created.status_code == 200, created.text
    appointment = created.json()
    confirmed = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/confirm"),
        headers=auth(owner["token"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    return slots["items"][0], appointment["id"]


async def test_auto_release_frees_finished_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    slot, appointment_id = await _confirmed_slot(
        modules_client, owner, workspace_id, assistant_id, api_key, target
    )
    await finish_slot(modules_db, slot["id"])

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(slot_item for slot_item in day.json()["items"] if slot_item["id"] == slot["id"])
    assert item["status"] == "free"
    # Заявка completed больше не занимает слот.
    assert item["appointment"] is None

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "completed"
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert "completed" in kinds
    completed_event = next(
        event for event in detail.json()["events"] if event["kind"] == "completed"
    )
    assert completed_event["actor"] == "system"

    completed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments?status=completed"),
        headers=auth(owner["token"]),
    )
    assert [item["id"] for item in completed.json()["items"]] == [appointment_id]

    public_list = await modules_client.get(
        public_url(f"/appointments?channel=telegram&external_user_id={CLIENT_TG_ID}"),
        headers=auth(api_key),
    )
    assert [item["status"] for item in public_list.json()["items"]] == ["completed"]


async def test_auto_release_never_touches_closed_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="11:00"
    )
    closed_id = str(slot_ids[0])
    closed = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/slots/{closed_id}/close"),
        headers=auth(owner["token"]),
    )
    assert closed.json()["status"] == "closed"
    await finish_slot(modules_db, closed_id)

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(slot_item for slot_item in day.json()["items"] if slot_item["id"] == closed_id)
    assert item["status"] == "closed"


async def test_auto_release_respects_disabled_setting(
    modules_client, modules_db, telegram_booking
) -> None:
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    slot, appointment_id = await _confirmed_slot(
        modules_client, owner, workspace_id, assistant_id, api_key, target
    )
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="11:00",
        auto_release_enabled=False,
    )
    await finish_slot(modules_db, slot["id"])

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(slot_item for slot_item in day.json()["items"] if slot_item["id"] == slot["id"])
    assert item["status"] == "busy"
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "confirmed"


async def test_auto_release_keeps_pending_and_reschedule(
    modules_client, modules_db, telegram_booking
) -> None:
    """Авто-истечения нет: заявки, ждущие решения админа, остаются на слотах."""
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    slot, appointment_id = await _confirmed_slot(
        modules_client, owner, workspace_id, assistant_id, api_key, target
    )
    # Перенос: старый слот держится заявкой reschedule_pending.
    free = await public_slots(modules_client, api_key, target)
    new_slot = next(item for item in free["items"] if item["id"] != slot["id"])
    requested = await modules_client.post(
        public_url(f"/appointments/{appointment_id}/reschedule"),
        json={
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "slot_id": new_slot["id"],
        },
        headers=auth(api_key),
    )
    assert requested.status_code == 200, requested.text
    await finish_slot(modules_db, slot["id"])

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(slot_item for slot_item in day.json()["items"] if slot_item["id"] == slot["id"])
    assert item["status"] == "busy"
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "reschedule_pending"


async def test_auto_release_keeps_pending_appointment(
    modules_client, modules_db, telegram_booking
) -> None:
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="10:00",
    )
    slots = await public_slots(modules_client, api_key, target)
    created = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Ольга",
            "client_contact": "@olga",
        },
        headers=auth(api_key),
    )
    await finish_slot(modules_db, slots["items"][0]["id"])

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = day.json()["items"][0]
    assert item["status"] == "pending"
    assert item["appointment"]["id"] == created.json()["id"]


async def test_auto_release_is_idempotent(modules_client, modules_db, telegram_booking) -> None:
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    slot, appointment_id = await _confirmed_slot(
        modules_client, owner, workspace_id, assistant_id, api_key, target
    )
    await finish_slot(modules_db, slot["id"])

    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))
    await scheduled.release_finished_slots(cron_ctx(modules_db, telegram_booking))

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert kinds.count("completed") == 1
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(slot_item for slot_item in day.json()["items"] if slot_item["id"] == slot["id"])
    assert item["status"] == "free"
