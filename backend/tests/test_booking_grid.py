"""Сетка слотов модуля «Записи»: рабочие дни, перерывы, DST, горизонт и правки."""

import importlib
import sqlite3
from datetime import date

import pytest

from app.core.errors import ConflictError
from app.shared.enums import Channel
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    TZ,
    TZ_NAME,
    at,
    auth,
    panel_url,
    parse,
    public_slots,
    public_url,
    put_settings,
    seed_booking,
    slots_of_day,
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


async def test_grid_generates_slots_by_work_hours_and_breaks(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)

    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="12:00",
        breaks=[{"start": "10:00", "end": "11:00"}],
    )

    data = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)

    assert data["timezone"] == TZ_NAME
    assert [parse(item["starts_at"]) for item in data["items"]] == [
        at(target, "09:00"),
        at(target, "11:00"),
    ]
    assert [parse(item["ends_at"]) for item in data["items"]] == [
        at(target, "10:00"),
        at(target, "12:00"),
    ]
    assert {item["status"] for item in data["items"]} == {"free"}
    assert {item["source"] for item in data["items"]} == {"grid"}

    # День с другим днём недели сетка не заполняет.
    rest_day = today(2)
    rest = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, rest_day)
    assert rest["items"] == []


async def test_regeneration_keeps_manual_and_occupied_slots(
    modules_client, modules_db, telegram_booking
) -> None:
    del telegram_booking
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
        work_end="12:00",
    )
    manual = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json={"starts_at": at(target, "15:00").isoformat()},
        headers=auth(owner["token"]),
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["source"] == "manual"

    slots = await public_slots(modules_client, api_key, target)
    busy_slot = next(
        item for item in slots["items"] if parse(item["starts_at"]) == at(target, "11:00")
    )
    created = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": busy_slot["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Анна",
            "client_contact": "@anna",
        },
        headers=auth(api_key),
    )
    assert created.status_code == 200, created.text

    # График сжали до 09:00–10:00: свободный слот 10:00 удаляется, занятый и ручной живут.
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="10:00",
    )
    data = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    by_start = {parse(item["starts_at"]): item for item in data["items"]}

    assert sorted(by_start) == sorted(
        [at(target, "09:00"), at(target, "11:00"), at(target, "15:00")]
    )
    assert by_start[at(target, "11:00")]["status"] == "pending"
    assert by_start[at(target, "11:00")]["appointment"]["client_name"] == "Анна"
    assert by_start[at(target, "15:00")]["source"] == "manual"
    assert by_start[at(target, "15:00")]["status"] == "free"


async def test_removing_work_day_drops_only_free_grid_slots(
    modules_client, modules_db, telegram_booking
) -> None:
    del telegram_booking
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
        work_end="11:00",
    )
    slots = await public_slots(modules_client, api_key, target)
    created = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Иван",
            "client_contact": "+79990000000",
        },
        headers=auth(api_key),
    )
    assert created.status_code == 200, created.text

    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[(target.weekday() + 1) % 7],
        work_start="09:00",
        work_end="11:00",
    )
    data = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)

    assert [parse(item["starts_at"]) for item in data["items"]] == [at(target, "09:00")]
    assert data["items"][0]["status"] == "pending"


async def test_horizon_limits_grid(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)

    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        horizon_days=2,
        work_start="09:00",
        work_end="10:00",
    )

    near = await slots_of_day(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        today(1),
        date_to=today(1),
    )
    assert len(near["items"]) == 1
    far = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, today(6))
    assert far["items"] == []


async def test_dst_shifts_slot_bounds_in_utc(modules_db) -> None:
    """Переход на летнее время: стенки сетки заданы локальным временем ассистента."""
    grid = importlib.import_module("ext_modules.booking.grid")
    schemas = importlib.import_module("ext_modules.booking.schemas")
    settings = schemas.Settings(
        timezone="Europe/Berlin",
        work_start="09:00",
        work_end="11:00",
        work_days=[0, 1, 2, 3, 4, 5, 6],
    )
    tz = grid.zone(settings)

    winter = grid.day_slots(settings, date(2027, 3, 27), tz)
    summer = grid.day_slots(settings, date(2027, 3, 28), tz)

    assert [starts.isoformat() for starts, _ in winter] == [
        "2027-03-27T08:00:00+00:00",
        "2027-03-27T09:00:00+00:00",
    ]
    assert [starts.isoformat() for starts, _ in summer] == [
        "2027-03-28T07:00:00+00:00",
        "2027-03-28T08:00:00+00:00",
    ]


async def test_manual_slot_conflict_is_409(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    body = {"starts_at": at(target, "15:00").isoformat()}

    first = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json=body,
        headers=auth(owner["token"]),
    )

    assert first.status_code == 200, first.text
    assert parse(first.json()["ends_at"]) == at(target, "16:00")

    same = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json=body,
        headers=auth(owner["token"]),
    )
    assert same.status_code == 409, same.text
    assert same.json()["error"]["code"] == "slot_conflict"

    overlap = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json={"starts_at": at(target, "15:30").isoformat()},
        headers=auth(owner["token"]),
    )
    assert overlap.status_code == 409, overlap.text


async def test_slot_claim_rejects_second_attempt(modules_db) -> None:
    """Условный UPDATE по статусу: второй претендент на слот получает 409."""
    service = importlib.import_module("ext_modules.booking.service")
    from tests.booking_support import seed_slots

    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    del workspace_id
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    from app.modules.assistants.models import Assistant

    async with modules_db() as first_session:
        assistant = await first_session.get(Assistant, assistant_id)
        await service.create_appointment(
            first_session,
            assistant,
            slot_id=slot_ids[0],
            channel=Channel.API,
            external_user_id="client-1",
            client_name="Первый",
            client_contact="+70000000001",
        )
    async with modules_db() as second_session:
        assistant = await second_session.get(Assistant, assistant_id)
        with pytest.raises(ConflictError) as error:
            await service.create_appointment(
                second_session,
                assistant,
                slot_id=slot_ids[0],
                channel=Channel.API,
                external_user_id="client-2",
                client_name="Второй",
                client_contact="+70000000002",
            )

    assert error.value.code == "slot_unavailable"


async def test_install_applies_module_migrations(modules_client, tmp_path) -> None:
    """Установка с проекта применяет миграции модуля в его таблице версий."""
    owner = await owner_session(modules_client)
    created = await modules_client.post(
        "/api/v1/workspaces", json={"name": "Проект записей"}, headers=auth(owner["token"])
    )
    workspace_id = created.json()["id"]

    response = await modules_client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/booking/install",
        json={},
        headers=auth(owner["token"]),
    )

    assert response.status_code == 200, response.text
    card = response.json()
    assert card["key"] == "booking"
    assert card["name"] == "Записи"
    assert card["installed"]["version"] == "1.0.0"
    assert card["scenario_nodes"] == ["booking"]
    assert card["frontend"] == "booking"
    connection = sqlite3.connect(tmp_path / "modules.sqlite3")
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        versions = connection.execute("SELECT version_num FROM alembic_version_booking").fetchall()
    finally:
        connection.close()
    assert {
        "booking_settings",
        "booking_slots",
        "booking_appointments",
        "booking_appointment_events",
        "booking_dialogs",
    } <= tables
    assert versions == [("0003_booking_auto_release",)]
