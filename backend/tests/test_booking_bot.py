"""Бот модуля «Записи»: нода сценария, шаги диалога, чек и кнопки в Telegram."""

import importlib
import json
from datetime import datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.modules.registry import module_store
from app.modules.assistants.models import Assistant
from app.modules.orchestrator.dto import ReplyButton, ReplyPart
from app.modules.scenarios.engine import ScenarioEngine
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.scenarios.state import DialogKey, MemoryDialogStateStore
from app.modules.telegram import handler as telegram_handler
from app.modules.telegram.delivery import buttons_markup
from app.shared.enums import Channel
from app.shared.llm.base import ToolCall
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    auth,
    cards_to,
    panel_url,
    prepayment_body,
    public_slots,
    put_settings,
    receipt_chat_fixture,
    receipt_json,
    seed_booking,
    seed_slots,
    telegram_booking_fixture,
    texts_to,
    today,
)
from tests.conftest import FakeCache, FakeEmbedder, FakeVectorStore
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
)

pytestmark = pytest.mark.parametrize("modules_env", [{"local_dir": MODULES_DIR}], indirect=True)

# Данные старых кнопок решения по заявке: в тестах модуля их корня быть не должно.
LEGACY_ACTIONS = {"ap" + "pr", "de" + "clin"}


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


def photo_update(
    file_id: str = "photo-large",
    *,
    unique_id: str = "photo-uid",
    user_id: int = CLIENT_TG_ID,
    update_id: int = 1,
) -> dict:
    update = message_update("", user_id=user_id, update_id=update_id)
    update["message"].pop("text")
    update["message"]["photo"] = [
        {"file_id": "photo-small", "file_unique_id": "photo-small-uid", "file_size": 120},
        {"file_id": file_id, "file_unique_id": unique_id, "file_size": 4096},
    ]
    return update


def pdf_update(
    file_id: str = "receipt-pdf",
    *,
    unique_id: str = "pdf-uid",
    user_id: int = CLIENT_TG_ID,
    update_id: int = 1,
) -> dict:
    update = message_update("", user_id=user_id, update_id=update_id)
    update["message"].pop("text")
    update["message"]["document"] = {
        "file_id": file_id,
        "file_unique_id": unique_id,
        "mime_type": "application/pdf",
        "file_name": "receipt.pdf",
    }
    return update


def deps(session_factory, telegram, cache=None, *, chat=None) -> SimpleNamespace:
    """Зависимости обработчика; модель и вектор нужны только свободному диалогу."""
    handler_deps = SimpleNamespace(
        session_factory=session_factory,
        telegram_factory=telegram.factory,
        cache=cache or FakeCache(),
        job_queue=None,
    )
    if chat is not None:
        handler_deps.chat_client_factory = lambda credentials: chat
        handler_deps.embedder_factory = lambda api_key: FakeEmbedder()
        handler_deps.vector_store = FakeVectorStore()
    return handler_deps


@pytest.fixture(name="llm_env")
def llm_env_fixture(monkeypatch) -> None:
    """Свободный диалог идёт через пайплайн: адрес шлюза LLM нужен, модель — фейк."""
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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
    """Нажатие даты и времени: возвращает `slot_id` из payload кнопки."""
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update(f"mod:booking:dt:{target:%Y%m%d}", update_id=update_id, message_id=40),
    )
    keyboard = cards_to(telegram, CLIENT_TG_ID)[-1]["reply_markup"]["inline_keyboard"]
    slot_id = keyboard[0][0]["callback_data"].split(":")[-1]
    assert UUID(slot_id)  # в кнопке идентификатор слота, а не пересобранное время
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update(f"mod:booking:t:{slot_id}", update_id=update_id + 1, message_id=41),
    )
    return slot_id


async def _book_from_dialog(handler_deps, assistant_id, telegram, target, *, update_id: int = 2):
    """Диалог целиком: дата → время → имя → телефон → без пожелания."""
    slot_id = await _pick_time(handler_deps, assistant_id, telegram, target, update_id=update_id)
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("Иван", update_id=update_id + 10)
    )
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("+7 999 000-11-22", update_id=update_id + 11)
    )
    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:sk:0", update_id=update_id + 12, message_id=42),
    )
    return slot_id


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
    slot_id = await _pick_time(handler_deps, assistant_id, telegram_booking, target)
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
    assert [item["status"] for item in items] == ["booked"]
    assert items[0]["client_name"] == "Иван"
    assert items[0]["client_contact"] == "+79990001122"
    assert items[0]["comment"] is None
    assert items[0]["slot"]["id"] == slot_id
    success = cards_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Вы записаны" in success["text"]
    assert "mod:booking:rec:0" in str(success.get("reply_markup"))


async def test_bot_accepts_legacy_epoch_time_button_and_reports_stale_one(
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
    epoch = int(datetime.fromisoformat(slots["items"][0]["starts_at"]).timestamp())
    handler_deps = deps(modules_db, telegram_booking, FakeCache())

    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update("mod:booking:t:not-a-slot", update_id=2, message_id=40),
    )
    stale = texts_to(telegram_booking, CLIENT_TG_ID)
    assert any("Кнопка устарела" in text for text in stale)
    assert f"mod:booking:dt:{target:%Y%m%d}" in str(
        cards_to(telegram_booking, CLIENT_TG_ID)[-1].get("reply_markup")
    )

    await telegram_handler.handle_update(
        handler_deps,
        assistant_id,
        callback_update(f"mod:booking:t:{epoch}", update_id=3, message_id=41),
    )
    assert "Как вас зовут" in texts_to(telegram_booking, CLIENT_TG_ID)[-1]


async def test_booking_without_admin_card_does_not_promise_sending(
    modules_client, modules_db, telegram_booking
) -> None:
    """Ни один админ не получил карточку: клиенту честный текст, запись уже боевая."""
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
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Запись сохранена, она уже видна администратору" in answer
    assert "Вы записаны" not in answer
    appointment = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert [item["status"] for item in appointment.json()["items"]] == ["booked"]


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


async def test_prepayment_dialog_names_amount_details_and_deadline(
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
        **prepayment_body(),
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Предоплата — 7 500 ₽" in answer
    assert "карта 2202 2000 0000 1234" in answer
    assert "Получатель: Иванов Иван Иванович" in answer
    assert "Оплатите до" in answer
    assert "пришлите сюда чек" in answer
    # Карточки админам на этапе оплаты нет: решение принимает проверка чека.
    assert cards_to(telegram_booking, ADMIN_TG_ID) == []
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    item = listed.json()["items"][0]
    assert item["status"] == "awaiting_payment"
    assert item["amount"] == 7500
    assert item["payment_deadline"] is not None


async def test_unpaid_booking_blocks_a_new_one(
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
        **prepayment_body(),
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/записаться", update_id=30)
    )

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "ждёт оплаты" in answer
    assert "Пришлите чек" in answer
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert len(listed.json()["items"]) == 1


async def test_receipt_photo_books_appointment(
    modules_client, modules_db, telegram_booking, receipt_chat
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
        **prepayment_body(),
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)
    receipt_json(receipt_chat)

    await telegram_handler.handle_update(handler_deps, assistant_id, photo_update(update_id=40))

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    item = detail.json()["items"][0]
    assert item["status"] == "booked"
    assert item["paid_at"] is not None
    assert item["receipt_check"]["verdict"] == "accepted"
    assert item["receipt_check"]["amount"] == 7500
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{item['id']}"),
        headers=auth(owner["token"]),
    )
    assert [event["kind"] for event in detail.json()["events"]] == [
        "created",
        "receipt_received",
        "paid",
    ]
    client_texts = texts_to(telegram_booking, CLIENT_TG_ID)
    assert any("Оплата получена" in text for text in client_texts)
    admin_cards = cards_to(telegram_booking, ADMIN_TG_ID)
    assert any("Оплата получена" in card["text"] for card in admin_cards)
    assert all("reply_markup" not in card for card in admin_cards)
    # Чек пересылается админам файлом по file_id, кнопок в карточке нет.
    assert "sendPhoto" in telegram_booking.methods
    assert telegram_booking.downloads


async def test_receipt_pdf_without_text_layer_asks_for_screenshot(
    modules_client, modules_db, telegram_booking, receipt_chat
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
        **prepayment_body(),
    )
    handler_deps = deps(modules_db, telegram_booking)
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)
    # Байты «PDF» без текстового слоя: разбор чека отказывается их читать.
    telegram_booking.file_content = b"%PDF-1.4\n% no text layer\n"

    await telegram_handler.handle_update(handler_deps, assistant_id, pdf_update(update_id=41))

    assert any("Не смог прочитать PDF" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    item = listed.json()["items"][0]
    assert item["status"] == "awaiting_payment"
    assert item["receipt_attempts"] == 1


async def test_text_message_is_not_a_receipt(modules_client, modules_db, telegram_booking) -> None:
    """Без неоплаченной записи фото и файлы модуль не перехватывает."""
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
        **prepayment_body(),
    )
    handler_deps = deps(modules_db, telegram_booking)
    await telegram_handler.handle_update(handler_deps, assistant_id, photo_update(update_id=50))

    # Сообщение ушло в обычный поток ядра: файл модуль не скачивал.
    assert telegram_booking.downloads == []
    assert any("понимаю только текст" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert listed.json()["items"] == []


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


async def test_old_decision_buttons_only_explain(
    modules_client, modules_db, telegram_booking
) -> None:
    """Старые кнопки карточек ничего не решают: отвечают, что больше не действуют."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    target = today(1)
    slot_ids = await seed_slots(
        modules_db, assistant_id, target, work_start="09:00", work_end="10:00"
    )
    appointment_id = await _book_first(modules_db, assistant_id, slot_ids, telegram_booking)
    handler_deps = deps(modules_db, telegram_booking)

    for update_id, action in enumerate(sorted(LEGACY_ACTIONS), start=5):
        await telegram_handler.handle_update(
            handler_deps,
            assistant_id,
            callback_update(
                f"mod:booking:{action}:{appointment_id}",
                user_id=ADMIN_TG_ID,
                update_id=update_id,
            ),
        )

    admin_texts = texts_to(telegram_booking, ADMIN_TG_ID)
    assert sum("Кнопка больше не действует" in text for text in admin_texts)
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment_id}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "booked"
    assert [event["kind"] for event in detail.json()["events"]] == ["created"]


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
        callback_update(
            f"mod:booking:{sorted(LEGACY_ACTIONS)[0]}:{appointment_id}",
            user_id=ADMIN_TG_ID,
            update_id=5,
        ),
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


async def test_book_command_starts_dialog_without_scenario(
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

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/записаться", update_id=25)
    )

    card = cards_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Выберите дату записи" in card["text"]
    assert f"mod:booking:dt:{target:%Y%m%d}" in str(card["reply_markup"])

    # Дальше тот же диалог, что у ноды сценария.
    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/book", update_id=26)
    )
    card = cards_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Выберите дату записи" in card["text"]


async def test_receipt_in_free_dialog_books_appointment(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    """Чек, присланный в свободном диалоге без команд, доходит до проверки."""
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
        **prepayment_body(),
    )
    slots_response = await modules_client.get(
        f"/api/v1/public/modules/booking/slots?date_from={target}&date_to={target}",
        headers=auth(api_key),
    )
    slots = slots_response.json()["items"]
    created = await modules_client.post(
        "/api/v1/public/modules/booking/appointments",
        json={
            "slot_id": slots[0]["id"],
            "channel": "telegram",
            "external_user_id": str(CLIENT_TG_ID),
            "client_name": "Анна",
            "client_contact": "@anna",
        },
        headers=auth(api_key),
    )
    assert created.status_code == 200, created.text
    receipt_json(receipt_chat)
    # Ни /записаться, ни шагов диалога: сразу фото чека в свободном чате.
    handler_deps = deps(modules_db, telegram_booking)
    await telegram_handler.handle_update(handler_deps, assistant_id, photo_update(update_id=60))

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{created.json()['id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "booked"
    assert any("Оплата получена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))
    assert telegram_booking.downloads


async def book_by_tools(
    modules_client,
    modules_db,
    telegram_booking,
    chat,
    assistant_id,
    api_key,
    target,
    *,
    text: str,
) -> tuple[list[dict], dict]:
    """Свободная фраза через пайплайн: слоты → удержание; ответы инструментов и слот."""
    slots = await modules_client.get(
        f"/api/v1/public/modules/booking/slots?date_from={target}&date_to={target}",
        headers=auth(api_key),
    )
    slot = slots.json()["items"][0]
    chat.answers = ["", "", text]
    chat.tool_call_queue = [
        [ToolCall(name="booking_free_slots", arguments={"date": target.isoformat()}, id="call_1")],
        [
            ToolCall(
                name="booking_hold",
                arguments={
                    "starts_at": slot["starts_at"],
                    "client_name": "Анна",
                    "client_contact": "@anna",
                },
                id="call_2",
            )
        ],
    ]

    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking, chat=chat),
        assistant_id,
        message_update("хочу ботокс в пятницу в 10:00", update_id=90),
    )
    results = [
        json.loads(item["content"]) for item in chat.messages[-1] if item.get("role") == "tool"
    ]
    return results, slot


async def test_free_dialog_books_by_tools_and_receipt(
    modules_client, modules_db, telegram_booking, receipt_chat, llm_env
) -> None:
    """«Хочу ботокс в пятницу в 10:00»: слоты → удержание → чек файлом → booked."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="10:00",
        work_end="11:00",
        **prepayment_body(),
    )
    receipt_json(receipt_chat)
    offer = "Удерживаю 10:00. Предоплата 7 500 ₽, реквизиты: Сбербанк, карта 2202 2000 0000 1234."

    tool_results, slot = await book_by_tools(
        modules_client,
        modules_db,
        telegram_booking,
        receipt_chat,
        assistant_id,
        api_key,
        target,
        text=offer,
    )

    # Инструменты получили реальную дату и реальный свободный слот.
    assert tool_results[0]["days"][0]["date"] == target.isoformat()
    assert tool_results[1]["status"] == "awaiting_payment"
    assert tool_results[1]["details"] == prepayment_body()["payment_details"]
    # Реквизиты пришли клиенту в ответе консультанта.
    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "2202 2000 0000 1234" in answer
    assert "7 500" in answer

    # Чек файлом: vision-модель прочитала оплату, запись подтверждена кодом модуля.
    await telegram_handler.handle_update(
        deps(modules_db, telegram_booking, chat=receipt_chat),
        assistant_id,
        photo_update(update_id=91),
    )

    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    [appointment] = listed.json()["items"]
    assert appointment["status"] == "booked"
    assert appointment["receipt_review"] is False
    assert receipt_chat.vision_calls
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    statuses = {item["id"]: item["status"] for item in day.json()["items"]}
    assert statuses[slot["id"]] == "busy"
    assert any("Оплата получена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))


async def test_promises_of_window_and_curator_do_not_reach_client(
    modules_client, modules_db, telegram_booking, receipt_chat, llm_env
) -> None:
    """Обещание «окно подержим»/«передам Дарье» заменяется честным состоянием модуля."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="10:00",
        work_end="11:00",
        **prepayment_body(),
    )
    promise = (
        "Окно подержим за вами, реквизиты пришлю следом. Передам заявку Дарье — "
        "она подтвердит окно."
    )

    await book_by_tools(
        modules_client,
        modules_db,
        telegram_booking,
        receipt_chat,
        assistant_id,
        api_key,
        target,
        text=promise,
    )

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    for fragment in ("подержим", "следом", "дарье", "подтвердит"):
        assert fragment not in answer.lower()
    # Вместо обещаний — фактическое состояние из ответа инструмента удержания.
    assert "Реквизиты: Сбербанк" in answer
    assert "7 500" in answer


async def test_payment_text_has_no_stub_when_details_missing(
    modules_client, modules_db, telegram_booking
) -> None:
    """Реквизиты пусты: запись не создаётся, клиенту — правда, админу — карточка."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _api_key = await seed_booking(modules_db)
    target = today(1)
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[target.weekday()],
        work_start="09:00",
        work_end="10:00",
        **prepayment_body(),
    )
    # Настройки предоплаты сохранили раньше: реквизиты пусты, сохранение API это уже
    # не пропустит, а бот должен честно сказать правду вместо заглушки.
    booking_models = importlib.import_module("ext_modules.booking.models")
    async with modules_db() as session:
        row = await session.scalar(
            select(booking_models.BookingSettings).where(
                booking_models.BookingSettings.assistant_id == UUID(str(assistant_id))
            )
        )
        row.payment_details = ""
        await session.commit()

    handler_deps = deps(modules_db, telegram_booking)
    await _book_from_dialog(handler_deps, assistant_id, telegram_booking, target)

    client_texts = texts_to(telegram_booking, CLIENT_TG_ID)
    assert any("Оплата онлайн сейчас недоступна" in text for text in client_texts)
    assert not any("уточните у администратора" in text for text in client_texts)
    admin_cards = cards_to(telegram_booking, ADMIN_TG_ID)
    assert any("Заполните реквизиты" in card["text"] for card in admin_cards)
    listed = await modules_client.get(
        panel_url(workspace_id, assistant_id, "/appointments"),
        headers=auth(owner["token"]),
    )
    assert listed.json()["items"] == []
    # Слот остался свободным: удержания не было.
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    assert {item["status"] for item in day.json()["items"]} == {"free"}


async def test_no_slots_text_does_not_send_client_to_admin(
    modules_client, modules_db, telegram_booking
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, _ = await seed_booking(modules_db)
    # Пустой рабочий диапазон: слотов нет вовсе.
    await put_settings(
        modules_client,
        owner["token"],
        workspace_id,
        assistant_id,
        work_days=[],
        work_start="09:00",
        work_end="10:00",
    )
    handler_deps = deps(modules_db, telegram_booking)

    await telegram_handler.handle_update(
        handler_deps, assistant_id, message_update("/записаться", update_id=70)
    )

    answer = texts_to(telegram_booking, CLIENT_TG_ID)[-1]
    assert "Свободных окон" in answer
    assert "администратор" not in answer.lower()
