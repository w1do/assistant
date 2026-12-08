"""Бот модуля «Записи»: нода сценария, шаги диалога и кнопки в Telegram."""

import importlib
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.core.modules.registry import module_store
from app.modules.assistants.models import Assistant
from app.modules.orchestrator.dto import ReplyButton, ReplyPart
from app.modules.scenarios.engine import ScenarioEngine
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.scenarios.state import DialogKey, MemoryDialogStateStore
from app.modules.telegram import handler as telegram_handler
from app.modules.telegram.delivery import buttons_markup
from app.shared.enums import Channel
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    at,
    auth,
    cards_to,
    panel_url,
    parse,
    put_settings,
    seed_booking,
    seed_slots,
    telegram_booking_fixture,
    texts_to,
    today,
)
from tests.conftest import FakeCache
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
)

pytestmark = pytest.mark.parametrize("modules_env", [{"local_dir": MODULES_DIR}], indirect=True)


def booking_graph(data: dict | None = None, *, text: str = "") -> dict:
    return {
        "nodes": [
            {
                "id": "start",
                "type": "booking",
                "data": data if data is not None else {"title": "Запись в салон"},
                "text": text,
                "buttons": [],
                "action": {"kind": "none"},
                "position": {"x": 0, "y": 0},
            }
        ],
        "edges": [],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


def callback_update(
    data: str, *, user_id: int = CLIENT_TG_ID, update_id: int = 1, message_id: int = 500
) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"callback-{update_id}",
            "from": {
                "id": user_id,
                "is_bot": False,
                "username": f"user{user_id}",
                "first_name": "Анна" if user_id != ADMIN_TG_ID else "Админ",
            },
            "message": {"message_id": message_id, "chat": {"id": user_id, "type": "private"}},
            "data": data,
        },
    }


def message_update(
    text: str, *, user_id: int = CLIENT_TG_ID, update_id: int = 1, name: str = "Анна"
) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": 700 + update_id,
            "from": {
                "id": user_id,
                "is_bot": False,
                "username": f"user{user_id}",
                "first_name": name,
            },
            "chat": {"id": user_id, "type": "private"},
            "text": text,
        },
    }


def contact_update(
    phone: str = "+79990001122", *, user_id: int = CLIENT_TG_ID, update_id: int = 1
) -> dict:
    update = message_update("", user_id=user_id, update_id=update_id)
    update["message"].pop("text")
    update["message"]["contact"] = {
        "phone_number": phone,
        "user_id": user_id,
        "first_name": "Анна",
    }
    return update


def deps(session_factory, telegram, cache=None) -> SimpleNamespace:
    return SimpleNamespace(
        session_factory=session_factory,
        telegram_factory=telegram.factory,
        cache=cache or FakeCache(),
        job_queue=None,
    )


def dialog_key() -> DialogKey:
    return DialogKey(assistant_id=uuid4(), channel=Channel.TELEGRAM, external_user_id="42")


async def test_booking_node_is_valid_in_scenario(modules_db) -> None:
    graph = ScenarioGraph.model_validate(booking_graph())

    assert graph.nodes[0].type == "booking"
    assert graph.nodes[0].data == {"title": "Запись в салон"}

    with pytest.raises(ValidationError):
        ScenarioGraph.model_validate(booking_graph(data={"unknown": "поле"}))


async def test_engine_returns_dates_buttons_with_title(
    modules_client, modules_db, telegram_booking
) -> None:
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
        work_end="10:00",
    )
    definition = module_store.get("booking").scenario_nodes["booking"]
    engine = ScenarioEngine(
        MemoryDialogStateStore(), node_executors={"booking": definition.execute}
    )
    graph = ScenarioGraph.model_validate(booking_graph())
    async with modules_db() as session:
        engine._node_context = SimpleNamespace(
            session=session,
            assistant=await session.get(Assistant, assistant_id),
            chat_id=CLIENT_TG_ID,
            cache=FakeCache(),
        )
        result = await engine.start(graph, scenario_id=uuid4(), key=dialog_key())

    output = result.outputs[0]
    assert output.text == "Запись в салон\nВыберите дату записи:"
    assert next(label for label, _ in output.direct_buttons) == target.strftime("%d.%m")
    assert output.direct_buttons[0][1] == f"mod:booking:dt:{target:%Y%m%d}"
    # Вход в «Мои записи» — отдельной кнопкой рядом с датами.
    assert ("📋 Мои записи", "mod:booking:rec:0") in output.direct_buttons
    # Готовые callback_data модуля доходят до клавиатуры без префикса сценария.
    markup = buttons_markup(
        ReplyPart(
            text=output.text,
            node_id=output.node_id,
            direct_buttons=tuple(
                ReplyButton(id=data, label=label) for label, data in output.direct_buttons
            ),
        )
    )
    assert markup["inline_keyboard"][0][0]["callback_data"] == f"mod:booking:dt:{target:%Y%m%d}"


async def _pick_time(handler_deps, assistant_id, telegram, target, *, update_id: int = 2) -> str:
    """Нажатие даты и времени: возвращает epoch выбранного слота."""
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update(f"mod:booking:dt:{target:%Y%m%d}", update_id=update_id, message_id=40),
    )
    keyboard = cards_to(telegram, CLIENT_TG_ID)[-1]["reply_markup"]["inline_keyboard"]
    epoch = keyboard[0][0]["callback_data"].split(":")[-1]
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update(f"mod:booking:t:{epoch}", update_id=update_id + 1, message_id=41),
    )
    return epoch


async def test_bot_dialog_requires_name_phone_and_comment(
    modules_client, modules_db, telegram_booking
) -> None:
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
        work_end="10:00",
    )
    cache = FakeCache()
    handler_deps = deps(modules_db, telegram_booking, cache)
    epoch = await _pick_time(handler_deps, assistant_id, telegram_booking, target)
    assert any("Как вас зовут" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("Иван", update_id=10)
    )
    assert any("телефон" in text.lower() for text in texts_to(telegram_booking, CLIENT_TG_ID))

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("+7 999 000-11-22", update_id=11)
    )
    assert any("пожелание" in text.lower() for text in texts_to(telegram_booking, CLIENT_TG_ID))

    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:sk:0", update_id=12, message_id=42),
    )

    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [item["status"] for item in items] == ["pending"]
    assert items[0]["client_name"] == "Иван"
    assert items[0]["client_contact"] == "+79990001122"
    assert items[0]["comment"] is None
    assert parse(items[0]["slot"]["starts_at"]).timestamp() == int(epoch)
    success = cards_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "mod:booking:rec:0" in str(success.get("reply_markup"))


async def test_booking_without_admin_card_does_not_promise_sending(
    modules_client, modules_db, telegram_booking
) -> None:
    """Ни один админ не получил карточку: клиенту честный текст вместо «Заявка отправлена»."""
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
        work_end="10:00",
    )
    telegram_booking.failing_chat_ids.add(ADMIN_TG_ID)
    handler_deps = deps(modules_db, telegram_booking, FakeCache())
    await _pick_time(handler_deps, assistant_id, telegram_booking, target)
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("Иван", update_id=10)
    )
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("+7 999 000-11-22", update_id=11)
    )
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:sk:0", update_id=12, message_id=42),
    )

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Заявка сохранена, администратор увидит её в панели" in answer
    assert "Заявка отправлена" not in answer
    appointment = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert [item["status"] for item in appointment.json()["items"]] == ["pending"]


async def test_dialog_asks_phone_again_and_does_not_reserve_slot(
    modules_client, modules_db, telegram_booking
) -> None:
    """Спека «Не указан телефон»: без телефона слот не резервируется, бот переспрашивает."""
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
        work_end="10:00",
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _pick_time(handler_deps, assistant_id, telegram_booking, target)
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("Иван", update_id=10)
    )

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("перезвоните мне", update_id=11)
    )

    assert any(
        "Не похоже на номер телефона" in text for text in texts_to(telegram_booking, CLIENT_TG_ID)
    )
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert listed.json()["items"] == []
    slots = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    assert {item["status"] for item in slots.json()["items"]} == {"free"}

    # Команда ядру не сбрасывает диалог: /start уходит в обычный поток.
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/start", update_id=12)
    )
    # Контакт приходит кнопкой request_contact: телефон сохраняется.
    await telegram_handler.handle_update(
        handler_deps, assistant_id, contact_update("+79990005566", update_id=13)
    )
    assert any("Записали телефон" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))


async def test_dialog_cancel_button_stops_booking(
    modules_client, modules_db, telegram_booking
) -> None:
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
        work_end="10:00",
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _pick_time(handler_deps, assistant_id, telegram_booking, target)

    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:cx:0", update_id=12, message_id=42),
    )

    assert any("Запись отменена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert listed.json()["items"] == []


async def test_profile_name_button_skips_name_typing(
    modules_client, modules_db, telegram_booking
) -> None:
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
        work_end="10:00",
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _pick_time(handler_deps, assistant_id, telegram_booking, target)

    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:nm:profile", update_id=12, message_id=42),
    )
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("+79990007788", update_id=13)
    )
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("хочу стрижку", update_id=14)
    )

    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    item = listed.json()["items"][0]
    assert item["client_name"] == "Анна"
    assert item["comment"] == "хочу стрижку"


async def test_admin_callback_confirms_and_edits_card(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update(f"mod:booking:appr:{appointment_id}", user_id=ADMIN_TG_ID, update_id=5),
    )

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "confirmed"
    edits = [
        payload
        for method, payload in telegram_booking.calls
        if method == "editMessageText" and payload.get("chat_id") == ADMIN_TG_ID
    ]
    assert edits and "✅ Принято" in edits[-1]["text"]
    assert edits[-1]["message_id"] == 500
    # В уведомлении клиенту о подтверждении есть вход в «Мои записи».
    client_cards = cards_to(telegram_booking, CLIENT_TG_ID)
    assert "mod:booking:rec:0" in str(client_cards[-1].get("reply_markup"))
    # Кнопки решения убираются: карточка остаётся с итогом, но без клавиатуры.
    assert edits[-1]["reply_markup"] == {"inline_keyboard": []}


async def test_admin_decline_edits_card_and_offers_client_dates(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update(f"mod:booking:decl:{appointment_id}", user_id=ADMIN_TG_ID, update_id=5),
    )

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "declined"
    edits = [
        payload
        for method, payload in telegram_booking.calls
        if method == "editMessageText" and payload.get("chat_id") == ADMIN_TG_ID
    ]
    assert edits and "❌ Отклонено" in edits[-1]["text"]
    client_cards = cards_to(telegram_booking, CLIENT_TG_ID)
    assert any("отклонена" in card["text"] for card in client_cards)
    assert any("mod:booking:dt:" in str(card.get("reply_markup")) for card in client_cards)


async def test_client_callback_cancels_own_appointment(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update(f"mod:booking:cn:{appointment_id}", update_id=6),
    )

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "cancelled"
    assert any("Запись отменена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))


async def test_non_admin_cannot_confirm(modules_client, modules_db, telegram_booking) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update(f"mod:booking:appr:{appointment_id}", update_id=5),
    )

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "pending"
    assert any(
        "Решение по заявке принимает администратор" in text
        for text in texts_to(telegram_booking, CLIENT_TG_ID)
    )


async def test_callback_ignored_when_module_disabled(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)
    await modules_client.put(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/modules/booking",
        json={"enabled": False},
        headers=auth(owner["token"]),
    )
    before = len(cards_to(telegram_booking, ADMIN_TG_ID))

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update(f"mod:booking:appr:{appointment_id}", user_id=ADMIN_TG_ID, update_id=5),
    )

    assert len(cards_to(telegram_booking, ADMIN_TG_ID)) == before
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.status_code == 404


async def test_records_button_lists_client_appointments(
    modules_client, modules_db, telegram_booking
) -> None:
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    del workspace_id
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking),
        assistant_id,
        callback_update("mod:booking:rec:0", update_id=6),
    )

    cards = cards_to(telegram_booking, CLIENT_TG_ID)
    assert any("Ваши записи" in card["text"] for card in cards)
    assert any("mod:booking:cn:" in str(card.get("reply_markup")) for card in cards)


async def _book_first(session_factory, assistant_id, slot_ids, telegram) -> UUID:
    """Заявка клиента Telegram напрямую через сервис: кнопки бота работают по id."""
    service = importlib.import_module("ext_modules.booking.service")
    async with session_factory() as session:
        assistant = await session.get(Assistant, assistant_id)
        appointment = await service.create_appointment(
            session,
            assistant,
            slot_id=slot_ids[0],
            channel=Channel.TELEGRAM,
            external_user_id=str(CLIENT_TG_ID),
            client_name="Анна",
            client_contact="@anna",
            factory=telegram.factory,
        )
        return appointment.id


async def test_node_data_rejects_unknown_fields(modules_db) -> None:
    definition = module_store.get("booking").scenario_nodes["booking"]
    with pytest.raises(ValidationError):
        definition.schema.model_validate({"ask_contact": False, "unknown": 1})
    # ask_contact теперь значит «спрашивать пожелание».
    assert definition.schema.model_validate({"ask_contact": False}).ask_contact is False


async def test_bookings_command_opens_records(modules_client, modules_db, telegram_booking) -> None:
    """`/bookings` — вход в «Мои записи»; `/start` и прочий текст ядро обрабатывает само."""
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    del workspace_id
    handler_deps = deps(modules_db, telegram_booking)

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/bookings", update_id=20)
    )
    assert any("нет активных записей" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))

    target = today(1)
    slot_ids = await seed_slots(modules_db, assistant_id, target)
    await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/bookings", update_id=21)
    )
    assert any("Ваши записи" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/start", update_id=22)
    )
    # `/start` не перехвачен модулем: приветствие ядра, а не список записей.
    assert "Ваши записи" not in texts_to(telegram_booking, CLIENT_TG_ID)[-1]
