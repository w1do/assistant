"""Инструменты записи для консультанта: свободные окна, удержание слота и статус.

Сценарий из спеки: клиент просит записаться → модель смотрит свободное время →
согласует его → удерживает слот до оплаты и получает реквизиты. Проверяем, что
данные берутся только из схемы `booking_*`, повтор удержания идемпотентен, ошибки
типизированы, а выключенный модуль не оставляет ни инструментов, ни подсказки.
"""

import importlib
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.modules import loader
from app.core.modules import runtime as module_runtime
from app.core.modules.models import AssistantModule
from app.modules.assistants.models import Assistant
from app.modules.chat.pipeline import ChatPipeline
from app.modules.workspaces.models import Workspace
from app.shared.enums import Channel
from app.shared.llm.base import ToolCall
from app.shared.time import utcnow
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    TZ,
    auth,
    cards_to,
    panel_url,
    parse,
    prepayment_body,
    public_slots,
    public_url,
    put_settings,
    seed_booking,
    telegram_booking_fixture,
    today,
)
from tests.conftest import FakeChat, FakeEmbedder, FakeVectorStore
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    assistant_module_row,
    install_module_row,
    make_account_rows,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
)

pytestmark = pytest.mark.parametrize("modules_env", [{"local_dir": MODULES_DIR}], indirect=True)

BOOKING_KEY = "booking"
OTHER_CLIENT = "777005"


@pytest.fixture(autouse=True)
def loaded_booking_module(modules_env):
    """Пакет модуля в реестре: без него `ext_modules.booking.llm_tools` не импортируется."""
    loader.ensure_modules_loaded()


def tools_module():
    return importlib.import_module("ext_modules.booking.llm_tools")


def service_module():
    return importlib.import_module("ext_modules.booking.service")


def models_module():
    return importlib.import_module("ext_modules.booking.models")


async def context_for(
    session,
    workspace_id,
    assistant_id,
    *,
    channel: Channel = Channel.TELEGRAM,
    external_user_id: str = str(CLIENT_TG_ID),
) -> SimpleNamespace:
    """Контекст вызова инструмента: сессия, ассистент, проект и клиент диалога."""
    assistant = await session.get(Assistant, assistant_id)
    workspace = await session.get(Workspace, workspace_id)
    return module_runtime.LLMToolContext(
        session=session,
        assistant=assistant,
        workspace=workspace,
        channel=channel,
        external_user_id=external_user_id,
    )


async def held_at(context, starts_at: str, **overrides) -> dict:
    """Вызов удержания с обязательными аргументами и переопределениями."""
    arguments = {
        "starts_at": starts_at,
        "client_name": "Анна",
        "client_contact": "+7 999 000-00-00",
    }
    arguments.update(overrides)
    return await tools_module().hold(context, arguments)


async def appointments(modules_client, token, workspace_id, assistant_id) -> list[dict]:
    response = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def slot_statuses(modules_client, token, workspace_id, assistant_id, day) -> dict:
    response = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={day}&date_to={day}"),
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return {item["id"]: item["status"] for item in response.json()["items"]}


async def schedule(modules_client, owner, workspace_id, assistant_id, day, **overrides):
    """Расписание одного дня 09:00–11:00 плюс переопределения (предоплата и прочее)."""
    body = {"work_days": [day.weekday()], "work_start": "09:00", "work_end": "11:00"}
    body.update(overrides)
    return await put_settings(modules_client, owner["token"], workspace_id, assistant_id, **body)


async def test_free_slots_are_real_and_lose_taken_time(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)
    # Первый слот занимает другой клиент: его в ответе инструмента быть не должно.
    taken = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "telegram",
            "external_user_id": OTHER_CLIENT,
            "client_name": "Борис",
            "client_contact": "@boris",
        },
        headers=auth(api_key),
    )
    assert taken.status_code == 200, taken.text

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await tools_module().free_slots(context, {})

    assert result["timezone"] == "Europe/Moscow"
    # Горизонт 14 дней при одном рабочем дне недели: видно и этот день, и следующий.
    assert len(result["days"]) >= 1
    day = result["days"][0]
    assert day["date"] == target.isoformat()
    assert [slot["time"] for slot in day["slots"]] == ["10:00"]
    assert parse(day["slots"][0]["starts_at"]) == parse(slots["items"][1]["starts_at"])
    assert parse(day["slots"][0]["starts_at"]) != parse(slots["items"][0]["starts_at"])
    assert "10:00" in result["reply"]
    # Служебные поля клиенту не пересказываются: в фразе только дата и время.
    assert "starts_at" not in result["reply"]
    assert str(slots["items"][0]["id"]) not in result["reply"]


async def test_free_slots_for_named_day_and_no_slots_error(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(2)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        tools = tools_module()
        named = await tools.free_slots(context, {"date": target.isoformat()})
        empty = await tools.free_slots(context, {"date": today(3).isoformat()})

    assert [slot["time"] for slot in named["days"][0]["slots"]] == ["09:00", "10:00"]
    assert empty["error"]["code"] == "no_slots"
    assert "Свободных окон" in empty["reply"]


async def test_hold_claims_slot_and_returns_payment_details(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)
    starts_at = slots["items"][0]["starts_at"]

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(
            context,
            starts_at,
            comment="Хочу короткую стрижку",
        )

    assert result["status"] == "awaiting_payment"
    assert result["amount"] == 7500
    assert "2202 2000 0000 1234" in result["details"]
    assert result["recipient"] == "Иванов Иван Иванович"
    # Срок удержания — по коду: теперь плюс payment_hold_minutes, но не позже слота.
    deadline = result["deadline"]
    assert deadline is not None
    assert "Предоплата — 7 500 ₽" in result["reply"]
    assert "2202 2000 0000 1234" in result["reply"]

    items = await appointments(modules_client, owner["token"], workspace_id, assistant_id)
    assert len(items) == 1
    assert items[0]["id"] == result["appointment_id"]
    assert items[0]["status"] == "awaiting_payment"
    assert items[0]["client_contact"] == "+79990000000"
    assert items[0]["comment"] == "Хочу короткую стрижку"
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, target
    )
    assert statuses[slots["items"][0]["id"]] == "held"
    assert statuses[slots["items"][1]["id"]] == "free"


async def test_hold_repeat_returns_same_appointment_without_new_hold(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        first = await held_at(context, slots["items"][0]["starts_at"])
    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        tools = tools_module()
        # Повтор с тем же слотом: та же запись и тот же срок, продления нет.
        same = await held_at(context, slots["items"][0]["starts_at"])
        # Другой слот при уже удержанном времени: второй слот не занимается.
        other = await held_at(context, slots["items"][1]["starts_at"])

    assert same["appointment_id"] == first["appointment_id"]
    assert same["deadline"] == first["deadline"]
    assert "срок оплаты не меняется" in same["reply"]
    assert other["appointment_id"] == first["appointment_id"]
    assert "второе время не удерживаю" in other["reply"]
    assert len(await appointments(modules_client, owner["token"], workspace_id, assistant_id)) == 1
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, target
    )
    assert statuses[slots["items"][1]["id"]] == "free"
    assert tools.TOOLS  # инструменты объявлены модулем, а не ядром


async def test_hold_of_taken_slot_creates_nothing(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)
    taken = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][0]["id"],
            "channel": "telegram",
            "external_user_id": OTHER_CLIENT,
            "client_name": "Борис",
            "client_contact": "@boris",
        },
        headers=auth(api_key),
    )
    assert taken.status_code == 200, taken.text

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(context, slots["items"][0]["starts_at"])

    assert result["error"]["code"] == "slot_unavailable"
    assert "заняли" in result["reply"]
    items = await appointments(modules_client, owner["token"], workspace_id, assistant_id)
    assert [item["client_name"] for item in items] == ["Борис"]


async def test_hold_without_payment_details_is_typed_error_and_admin_card(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)
    # Ассистент настроен раньше: реквизиты пусты, а предоплата включена.
    booking_models = models_module()
    async with modules_db() as session:
        row = await session.scalar(
            select(booking_models.BookingSettings).where(
                booking_models.BookingSettings.assistant_id == UUID(str(assistant_id))
            )
        )
        row.payment_details = ""
        await session.commit()

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(context, slots["items"][0]["starts_at"])

    assert result["error"]["code"] == "payment_not_configured"
    assert "Оплата" in result["reply"]
    assert await appointments(modules_client, owner["token"], workspace_id, assistant_id) == []
    admin_cards = cards_to(telegram_booking, ADMIN_TG_ID)
    assert any("Заполните реквизиты" in card["text"] for card in admin_cards)


async def test_hold_failure_is_typed_error_and_creates_nothing(
    modules_client, modules_db, telegram_booking, monkeypatch
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)

    async def boom(*args, **kwargs):
        raise RuntimeError("база недоступна")

    monkeypatch.setattr(service_module(), "create_appointment", boom)

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(context, slots["items"][0]["starts_at"])

    assert result["error"]["code"] == "tool_failed"
    assert "попробуйте" in result["reply"]
    assert await appointments(modules_client, owner["token"], workspace_id, assistant_id) == []
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, target
    )
    assert statuses[slots["items"][0]["id"]] == "free"


async def test_status_shows_only_own_appointment(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        tools = tools_module()
        empty = await tools.status(context, {})
        await held_at(context, slots["items"][0]["starts_at"])
        own = await tools.status(context, {})
    async with modules_db() as session:
        stranger = await context_for(
            session, workspace_id, assistant_id, external_user_id=OTHER_CLIENT
        )
        foreign = await tools_module().status(stranger, {})

    assert empty["status"] == "none"
    assert own["status"] == "awaiting_payment"
    assert own["amount"] == 7500
    assert own["receipt_review"] is False
    assert "2202 2000 0000 1234" in own["reply"]
    assert foreign["status"] == "none"


async def test_hold_without_prepayment_books_immediately(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target)
    slots = await public_slots(modules_client, api_key, target)

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(context, slots["items"][0]["starts_at"])

    assert result["status"] == "booked"
    assert "Вы записаны" in result["reply"]
    items = await appointments(modules_client, owner["token"], workspace_id, assistant_id)
    assert items[0]["status"] == "booked"
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, target
    )
    assert statuses[slots["items"][0]["id"]] == "busy"


async def test_hold_deadline_is_capped_by_slot_start_and_expires_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    """Срок удержания — min(now + payment_hold_minutes, начало слота), и он истекает."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    await schedule(
        modules_client,
        owner,
        workspace_id,
        assistant_id,
        target,
        **prepayment_body(payment_hold_minutes=180),
    )
    # Ручной слот через полчаса: он ближе, чем срок удержания в три часа.
    starts_at = (utcnow() + timedelta(minutes=30)).replace(second=0, microsecond=0)
    created = await modules_client.post(
        panel_url(workspace_id, assistant_id, "/slots"),
        json={"starts_at": starts_at.isoformat()},
        headers=auth(owner["token"]),
    )
    assert created.status_code == 200, created.text
    slot_id = created.json()["id"]

    async with modules_db() as session:
        context = await context_for(session, workspace_id, assistant_id)
        result = await held_at(context, starts_at.isoformat())

    assert result["deadline"] is not None
    assert datetime.fromisoformat(result["deadline"]) == starts_at
    local_day = starts_at.astimezone(TZ).date()
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, local_day
    )
    assert statuses[slot_id] == "held"

    # Срок оплаты прошёл: планировщик истечения освобождает слот.
    scheduled = importlib.import_module("ext_modules.booking.scheduled")
    booking_models = models_module()
    async with modules_db() as session:
        row = await session.get(booking_models.BookingAppointment, UUID(result["appointment_id"]))
        row.payment_deadline = utcnow() - timedelta(minutes=1)
        await session.commit()
    cron_ctx = {
        "deps": SimpleNamespace(
            session_factory=modules_db, telegram_factory=telegram_booking.factory
        )
    }
    await scheduled.expire_unpaid(cron_ctx)

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{result['appointment_id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "expired"
    statuses = await slot_statuses(
        modules_client, owner["token"], workspace_id, assistant_id, local_day
    )
    assert statuses[slot_id] == "free"


async def test_tools_and_hint_disappear_when_module_disabled(modules_db) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id, key=BOOKING_KEY)
    await assistant_module_row(modules_db, assistant_id, key=BOOKING_KEY, enabled=False)

    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        assert await module_runtime.llm_tools(session, assistant) == []
        assert await module_runtime.prompt_hints(session, assistant) == []

    async with modules_db() as session:
        row = await session.scalar(
            select(AssistantModule).where(
                AssistantModule.assistant_id == UUID(str(assistant_id)),
                AssistantModule.module_key == BOOKING_KEY,
            )
        )
        row.enabled = True
        await session.commit()
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        names = [tool.name for tool in await module_runtime.llm_tools(session, assistant)]
        assert names == ["booking_free_slots", "booking_hold", "booking_status"]
        hints = await module_runtime.prompt_hints(session, assistant)
    assert any("booking_free_slots" in hint for hint in hints)


@pytest.fixture(name="llm_env")
def llm_env_fixture(monkeypatch):
    """Пайплайну нужен адрес шлюза: в тестах модель подменена фейком."""
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_pipeline_dispatches_booking_tool_to_module(
    modules_client, modules_db, telegram_booking, llm_env
) -> None:
    """Ядро передаёт вызов инструмента модулю и возвращает модели его результат."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await schedule(modules_client, owner, workspace_id, assistant_id, target, **prepayment_body())
    slots = await public_slots(modules_client, api_key, target)
    chat = FakeChat(answer="Свободно завтра в 09:00.")
    chat.tool_calls = [
        ToolCall(
            name="booking_free_slots",
            arguments={"date": target.isoformat()},
            id="call_1",
        )
    ]

    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        workspace = await session.get(Workspace, workspace_id)
        pipeline = ChatPipeline(
            settings=get_settings(),
            embedder_factory=lambda key: FakeEmbedder(),
            chat_factory=lambda credentials: chat,
            vector_store=FakeVectorStore(),
            session=session,
        )
        answer = await pipeline.answer(
            assistant=assistant,
            workspace=workspace,
            question="Хочу записаться на ботокс",
            external_user_id=str(CLIENT_TG_ID),
        )
        await session.commit()

    offered = [tool["function"]["name"] for tool in chat.tools[0]]
    assert offered == ["create_lead", "booking_free_slots", "booking_hold", "booking_status"]
    tool_message = next(item for item in chat.messages[-1] if item.get("role") == "tool")
    assert tool_message["tool_call_id"] == "call_1"
    assert target.isoformat() in tool_message["content"]
    assert parse(slots["items"][0]["starts_at"]).isoformat() in tool_message["content"]
    # Клиенту уходит текст модели, а не сырой ответ инструмента.
    assert answer.answer == "Свободно завтра в 09:00."
