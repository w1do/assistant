"""Панель модуля «Записи»: настройки, ручные слоты, закрытие и освобождение, права."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.public_api.keys import new_api_key
from app.modules.public_api.models import ApiKey
from app.shared.enums import Role
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    TZ_NAME,
    at,
    auth,
    panel_url,
    parse,
    prepayment_body,
    public_slots,
    public_url,
    put_settings,
    seed_booking,
    settings_body,
    slots_of_day,
    telegram_booking_fixture,
    today,
)
from tests.conftest import register_and_login
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    add_membership,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
)

pytestmark = pytest.mark.parametrize("modules_env", [{"local_dir": MODULES_DIR}], indirect=True)


async def test_settings_defaults_and_validation(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)

    response = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/settings"), headers=auth(owner["token"])
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "timezone": TZ_NAME,
        "slot_duration_minutes": 60,
        "work_days": [0, 1, 2, 3, 4],
        "work_start": "09:00",
        "work_end": "18:00",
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

    bad_timezone = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(timezone="Mars/Base"),
        headers=auth(owner["token"]),
    )
    assert bad_timezone.status_code == 422, bad_timezone.text
    assert bad_timezone.json()["error"]["code"] == "validation_failed"

    bad_hours = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(work_start="18:00", work_end="09:00"),
        headers=auth(owner["token"]),
    )
    assert bad_hours.status_code == 422, bad_hours.text

    bad_duration = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(slot_duration_minutes=4),
        headers=auth(owner["token"]),
    )
    assert bad_duration.status_code == 422, bad_duration.text


async def test_prepayment_settings_validation(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)

    saved = await put_settings(
        modules_client, owner["token"], workspace_id, assistant_id, **prepayment_body()
    )
    assert saved["prepayment_enabled"] is True
    assert saved["prepayment_amount"] == 7500
    assert saved["payment_recipient"] == "Иванов Иван Иванович"

    no_amount = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(**prepayment_body(prepayment_amount=0)),
        headers=auth(owner["token"]),
    )
    no_recipient = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(**prepayment_body(payment_recipient="")),
        headers=auth(owner["token"]),
    )
    # Без реквизитов клиент не сможет оплатить: заглушку вместо них бот не присылает.
    no_details = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(**prepayment_body(payment_details="")),
        headers=auth(owner["token"]),
    )
    bad_hold = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(**prepayment_body(payment_hold_minutes=5)),
        headers=auth(owner["token"]),
    )

    assert no_amount.status_code == 422, no_amount.text
    assert no_recipient.status_code == 422, no_recipient.text
    assert no_details.status_code == 422, no_details.text
    assert "реквизиты" in no_details.text
    assert bad_hold.status_code == 422, bad_hold.text


async def test_close_and_release_slot(modules_client, modules_db, telegram_booking) -> None:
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
    data = await slots_of_day(modules_client, owner["token"], workspace_id, assistant_id, target)
    free_slot, booked_slot = data["items"]

    closed = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/slots/{free_slot['id']}/close"),
        headers=auth(owner["token"]),
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"

    again = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/slots/{free_slot['id']}/close"),
        headers=auth(owner["token"]),
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "slot_not_free"

    released = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/slots/{free_slot['id']}/release"),
        headers=auth(owner["token"]),
    )
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "free"

    appointment = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": booked_slot["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Мария",
            "client_contact": "+79991112233",
        },
        headers=auth(api_key),
    )
    assert appointment.status_code == 200, appointment.text

    busy_release = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/slots/{booked_slot['id']}/release"),
        headers=auth(owner["token"]),
    )
    assert busy_release.status_code == 200, busy_release.text
    assert busy_release.json()["status"] == "free"

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment.json()['id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "cancelled"
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert "released" in kinds
    assert any("слот освобождён" in text for text in telegram_booking.messages_to(CLIENT_TG_ID))


async def test_editor_reads_calendar_but_cannot_change(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    editor = await register_and_login(modules_client, email="booking-editor@example.com")
    await add_membership(modules_db, workspace_id, editor["id"], Role.EDITOR)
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
    appointment = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "api",
            "external_user_id": "avito-42",
            "client_name": "Клиент",
            "client_contact": "+79990001122",
        },
        headers=auth(api_key),
    )
    assert appointment.status_code == 200, appointment.text

    settings = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/settings"), headers=auth(editor["token"])
    )
    calendar = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(editor["token"]),
    )
    assert settings.status_code == 200, settings.text
    assert calendar.status_code == 200, calendar.text

    update = await modules_client.put(
        panel_url(workspace_id, assistant_id, "/settings"),
        json=settings_body(),
        headers=auth(editor["token"]),
    )
    manual = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json={"starts_at": at(target, "15:00").isoformat()},
        headers=auth(editor["token"]),
    )
    cancel = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment.json()['id']}/cancel"),
        headers=auth(editor["token"]),
    )
    assert update.status_code == 403, update.text
    assert manual.status_code == 403, manual.text
    assert cancel.status_code == 403, cancel.text


async def test_module_disabled_hides_routes_and_keeps_data(
    modules_client, modules_db, telegram_booking
) -> None:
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
    assert created.status_code == 200, created.text

    toggle = f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/modules/booking"
    disabled = await modules_client.put(
        toggle, json={"enabled": False}, headers=auth(owner["token"])
    )
    assert disabled.status_code == 200, disabled.text

    hidden = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    assert hidden.status_code == 404, hidden.text
    assert hidden.json()["error"]["code"] == "module_disabled"

    enabled = await modules_client.put(toggle, json={"enabled": True}, headers=auth(owner["token"]))
    assert enabled.status_code == 200, enabled.text

    visible = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments?status=booked"),
        headers=auth(owner["token"]),
    )
    assert visible.status_code == 200, visible.text
    assert [item["client_name"] for item in visible.json()["items"]] == ["Ольга"]


async def test_period_filter_uses_assistant_timezone(modules_client, modules_db) -> None:
    """Период задан локальными днями ассистента, а не датами UTC."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    tokyo = ZoneInfo("Asia/Tokyo")
    target = (datetime.now(tokyo) + timedelta(days=1)).date()

    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        timezone="Asia/Tokyo",
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="10:00",
    )

    slots = await public_slots(modules_client, api_key, target)
    assert len(slots["items"]) == 1
    started = parse(slots["items"][0]["starts_at"])
    # 09:00 по Токио — это 00:00 UTC того же дня.
    assert started.hour == 0

    inside = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    assert [parse(item["starts_at"]) for item in inside.json()["items"]] == [started]

    before = target - timedelta(days=1)
    outside = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={before}&date_to={before}"),
        headers=auth(owner["token"]),
    )
    assert outside.json()["items"] == []


async def test_range_limit_and_reversed_period(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    start = today(1)
    far = start + timedelta(days=70)

    too_long = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={start}&date_to={far}"),
        headers=auth(owner["token"]),
    )
    assert too_long.status_code == 422, too_long.text

    reversed_period = await modules_client.get(
        panel_url(
            workspace_id,
            assistant_id,
            f"/slots?date_from={start + timedelta(days=1)}&date_to={start}",
        ),
        headers=auth(owner["token"]),
    )
    assert reversed_period.status_code == 422, reversed_period.text


async def test_no_manual_confirmation_routes(modules_app) -> None:
    """Решения администратора по записи нет: единственное действие — приём чека."""
    paths = set(modules_app.openapi()["paths"])
    booking = {path for path in paths if "/modules/booking/" in path}

    assert not [path for path in booking if path.endswith(("/confirm", "/decline"))]
    assert any(path.endswith("/appointments/{appointment_id}/receipt/accept") for path in booking)


async def test_public_routes_rate_limited_per_api_key(
    modules_client, modules_app, modules_db, cache, monkeypatch
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    modules_app.state.cache = cache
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
    monkeypatch.setenv("PUBLIC_API_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    url = public_url(f"/slots?date_from={target}&date_to={target}")

    for _ in range(2):
        allowed = await modules_client.get(url, headers=auth(api_key))
        assert allowed.status_code == 200, allowed.text
    limited = await modules_client.get(url, headers=auth(api_key))
    assert limited.status_code == 429, limited.text
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.json()["error"]["details"] == {"retry_after": 60, "limit": 2}

    _other_workspace, _other_assistant, other_key = await seed_booking(modules_db)
    other = await modules_client.get(url, headers=auth(other_key))
    assert other.status_code == 200, other.text


async def test_public_routes_require_modules_scope(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, default_key = await seed_booking(modules_db)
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
    url = public_url(f"/slots?date_from={target}&date_to={target}")
    assert (await modules_client.get(url, headers=auth(default_key))).status_code == 200

    async with modules_db() as session:
        for key in (
            await session.scalars(
                select(ApiKey).where(
                    ApiKey.assistant_id == assistant_id, ApiKey.is_active.is_(True)
                )
            )
        ).all():
            key.is_active = False
        restricted_model, restricted_key = new_api_key(assistant_id, scopes=["query"])
        session.add(restricted_model)
        await session.commit()

    denied_slots = await modules_client.get(url, headers=auth(restricted_key))
    assert denied_slots.status_code == 403, denied_slots.text
    assert denied_slots.json()["error"]["code"] == "insufficient_scope"
    assert denied_slots.json()["error"]["details"] == {"required_scope": "modules"}

    denied_list = await modules_client.get(
        public_url("/appointments?channel=api&external_user_id=client-1"),
        headers=auth(restricted_key),
    )
    assert denied_list.status_code == 403, denied_list.text
    assert denied_list.json()["error"]["details"] == {"required_scope": "modules"}

    async with modules_db() as session:
        for key in (
            await session.scalars(
                select(ApiKey).where(
                    ApiKey.assistant_id == assistant_id, ApiKey.is_active.is_(True)
                )
            )
        ).all():
            key.is_active = False
        modules_model, modules_key = new_api_key(assistant_id, scopes=["modules"])
        session.add(modules_model)
        await session.commit()

    allowed = await modules_client.get(url, headers=auth(modules_key))
    assert allowed.status_code == 200, allowed.text
