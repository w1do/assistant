"""Проверка чека: правила приёма, разбор ответа модели и приём через публичный API."""

import importlib
import json
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.core.modules import loader
from app.shared.enums import Role
from app.shared.time import utcnow
from tests.booking_support import (  # noqa: F401 - фикстуры импортируются в тест
    ADMIN_TG_ID,
    CLIENT_TG_ID,
    MODULES_DIR,
    TZ,
    auth,
    cards_to,
    panel_url,
    prepayment_body,
    public_slots,
    public_url,
    put_settings,
    receipt_chat_fixture,
    receipt_json,
    seed_booking,
    telegram_booking_fixture,
    texts_to,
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


@pytest.fixture(autouse=True)
def loaded_booking_module(modules_env):
    """Пакет модуля в реестре: без него `ext_modules.booking.receipt` не импортируется."""
    loader.ensure_modules_loaded()


RECIPIENT = "Иванов Иван Иванович"
DETAILS = "Сбербанк, карта 2202 2000 0000 1234, Иванов Иван Иванович"
AMOUNT = 7500


def receipt_module():
    return importlib.import_module("ext_modules.booking.receipt")


def check(**overrides):
    """Вердикт по чеку: поля реквизитов модели переопределяются по нужде."""
    module = receipt_module()
    now = utcnow()
    fields = {
        "is_receipt": True,
        "status": "success",
        "amount": 7500,
        "recipient_name": RECIPIENT,
        "recipient_account_tail": "1234",
        "paid_at": now - timedelta(minutes=10),
    }
    fields.update(overrides)
    return module.check(
        module.ReceiptData(**fields),
        amount=AMOUNT,
        recipient=RECIPIENT,
        details=DETAILS,
        created_at=now - timedelta(hours=1),
        now=now,
        tz=TZ,
    )


def pdf_bytes(text: str = "Receipt payment 7500 RUB") -> bytes:
    """Одностраничный PDF с текстовым слоем: без reportlab и сети."""
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += str(index).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode()
        + b" /Root 1 0 R >>\nstartxref\n"
        + str(xref).encode()
        + b"\n%%EOF\n"
    )
    return bytes(out)


def test_accepted_receipt_passes() -> None:
    verdict = check()

    assert verdict.accepted is True
    assert verdict.reason is None


def test_not_a_receipt_is_rejected() -> None:
    verdict = check(is_receipt=False)

    assert verdict.reason == "Это не похоже на чек об оплате. Пришлите другой чек."


def test_unfinished_payment_is_rejected() -> None:
    verdict = check(status="pending")

    assert "платёж не завершён" in verdict.reason
    assert verdict.reason.endswith("Пришлите другой чек, когда платёж пройдёт.")


def test_smaller_amount_is_rejected_with_both_sums() -> None:
    verdict = check(amount=5000)

    assert verdict.reason == ("В чеке 5 000 ₽, а предоплата — 7 500 ₽. Пришлите другой чек.")


def test_missing_amount_is_rejected() -> None:
    verdict = check(amount=None)

    assert "не видно сумму" in verdict.reason


def test_other_recipient_is_rejected() -> None:
    verdict = check(recipient_name="Петров Пётр Петрович", recipient_account_tail="9999")

    assert verdict.reason == ("Получатель в чеке не совпадает с реквизитами. Пришлите другой чек.")


def test_invisible_recipient_is_rejected() -> None:
    verdict = check(recipient_name=None, recipient_account_tail=None)

    assert "не видно получателя" in verdict.reason


def test_receipt_from_the_past_is_rejected() -> None:
    verdict = check(paid_at=utcnow() - timedelta(days=1))

    assert verdict.reason == "Дата чека раньше создания записи. Пришлите другой чек."


def test_receipt_from_the_future_is_rejected() -> None:
    verdict = check(paid_at=utcnow() + timedelta(hours=2))

    assert verdict.reason == "Дата чека в будущем. Пришлите другой чек."


def test_account_tail_matches_even_with_other_name() -> None:
    verdict = check(recipient_name="Неизвестный Получатель", recipient_account_tail="**1234")

    assert verdict.accepted is True


def test_initial_in_the_name_matches() -> None:
    module = receipt_module()

    assert module.names_match(RECIPIENT, "Иванов И.")
    assert module.names_match(RECIPIENT, "иванов иван")
    assert not module.names_match(RECIPIENT, "Иванов Пётр")


def test_paid_at_without_timezone_uses_assistant_zone() -> None:
    module = receipt_module()

    parsed = module.parse_paid_at("08.12.2026 12:30", TZ)

    assert parsed is not None
    assert parsed.tzinfo is TZ


def test_parse_json_takes_first_object() -> None:
    module = receipt_module()

    assert module.parse_json('Итог: {"is_receipt": true} — всё') == {"is_receipt": True}
    assert module.parse_json("без json") == {}


def test_format_money_uses_spaces() -> None:
    module = receipt_module()

    assert module.format_money(7500) == "7 500"
    assert module.format_money(500) == "500"


async def _awaiting(
    modules_client, owner, api_key, workspace_id, assistant_id, target, **overrides
):
    """Расписание с предоплатой и заявка, которая ждёт оплату."""
    body = {"work_days": [target.weekday()], "work_start": "09:00", "work_end": "11:00"}
    body.update(overrides)
    await put_settings(modules_client, owner["token"], workspace_id, assistant_id, **body)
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
    return created.json(), slots["items"]


async def _upload(modules_client, api_key, appointment_id, data: bytes, mime: str):
    return await modules_client.post(
        public_url(f"/appointments/{appointment_id}/receipt"),
        files={"file": ("receipt", data, mime)},
        headers=auth(api_key),
    )


async def test_public_receipt_books_appointment(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    receipt_json(receipt_chat)

    response = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nreceipt", "image/png"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] == "accepted"
    assert body["reason"] is None
    assert body["appointment"]["status"] == "booked"
    assert body["appointment"]["paid_at"] is not None
    assert body["appointment"]["payment"] is None
    assert receipt_chat.vision_calls[0]["images"][0].mime_type == "image/png"
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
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


async def test_public_receipt_pdf_with_text_layer(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    receipt_chat.answer = json.dumps(
        {
            "is_receipt": True,
            "status": "success",
            "amount": 7500,
            "recipient_name": RECIPIENT,
            "recipient_account_tail": "1234",
            "paid_at": utcnow().isoformat(),
        }
    )

    response = await _upload(
        modules_client, api_key, appointment["id"], pdf_bytes(), "application/pdf"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "accepted"
    assert receipt_chat.messages, "PDF разбирается текстовой моделью"
    assert "Receipt payment 7500 RUB" in receipt_chat.messages[0][1]["content"]


async def test_public_receipt_pdf_without_text_layer_is_rejected(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )

    response = await _upload(
        modules_client, api_key, appointment["id"], b"%PDF-1.4\n% without text\n", "application/pdf"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "rejected"
    assert "Не смог прочитать PDF" in response.json()["reason"]
    assert response.json()["appointment"]["receipt_attempts"] == 1


async def test_same_receipt_file_cannot_book_two_appointments(
    modules_client, modules_db, telegram_booking, receipt_chat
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
        work_end="11:00",
        **prepayment_body(),
    )
    slots = await public_slots(modules_client, api_key, target)
    first = await modules_client.post(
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
    second = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][1]["id"],
            "channel": "telegram",
            "external_user_id": "777002",
            "client_name": "Борис",
            "client_contact": "@boris",
        },
        headers=auth(api_key),
    )
    receipt_json(receipt_chat)
    content = b"\x89PNG\r\n\x1a\nsame-receipt"

    accepted = await _upload(modules_client, api_key, first.json()["id"], content, "image/png")
    repeated = await _upload(modules_client, api_key, second.json()["id"], content, "image/png")

    assert accepted.json()["verdict"] == "accepted"
    assert repeated.json()["verdict"] == "rejected"
    assert "уже приложен к другой записи" in repeated.json()["reason"]
    assert repeated.json()["appointment"]["status"] == "awaiting_payment"


async def test_receipt_attempts_limit_cancels_appointment(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    target = today(1)
    appointment, _ = await _awaiting(
        modules_client,
        owner,
        api_key,
        workspace_id,
        assistant_id,
        target,
        **prepayment_body(receipt_max_attempts=2),
    )
    receipt_chat.vision_reply = json.dumps({"is_receipt": False})

    first = await _upload(modules_client, api_key, appointment["id"], b"first", "image/jpeg")
    second = await _upload(modules_client, api_key, appointment["id"], b"second", "image/jpeg")

    assert first.json()["appointment"]["status"] == "awaiting_payment"
    assert second.json()["appointment"]["status"] == "cancelled"
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    kinds = [event["kind"] for event in detail.json()["events"]]
    assert kinds == ["created", "receipt_rejected", "receipt_rejected", "cancelled"]
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={target}&date_to={target}"),
        headers=auth(owner["token"]),
    )
    item = next(
        slot_item
        for slot_item in day.json()["items"]
        if slot_item["id"] == appointment["slot"]["id"]
    )
    assert item["status"] == "free"
    client_texts = texts_to(telegram_booking, CLIENT_TG_ID)
    assert any("Чек не прошёл проверку 2 раз, запись снята" in text for text in client_texts)


async def test_receipt_of_unfinished_appointment_is_refused(
    modules_client, modules_db, telegram_booking, receipt_chat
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
    booked = await modules_client.post(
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

    response = await _upload(modules_client, api_key, booked.json()["id"], b"receipt", "image/png")

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "invalid_status"


async def test_receipt_file_type_and_size_are_checked(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )

    wrong_type = await _upload(
        modules_client, api_key, appointment["id"], b"plain text", "text/plain"
    )
    too_large = await _upload(
        modules_client, api_key, appointment["id"], b"0" * (10 * 1024 * 1024 + 1), "image/png"
    )

    assert wrong_type.status_code == 422, wrong_type.text
    assert wrong_type.json()["error"]["code"] == "validation_failed"
    assert too_large.status_code == 422, too_large.text


async def test_model_failure_does_not_spend_an_attempt(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    receipt_chat.error = RuntimeError("провайдер недоступен")

    response = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nreceipt", "image/png"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "rejected"
    assert "Не получилось проверить чек" in response.json()["reason"]
    assert response.json()["appointment"]["status"] == "awaiting_payment"
    assert response.json()["appointment"]["receipt_attempts"] == 0
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert [event["kind"] for event in detail.json()["events"]] == ["created"]


def vision_models() -> tuple[str, list[str]]:
    """Основная и запасные vision-модели из настроек — те же, что у сервиса."""
    settings = get_settings()
    return settings.llm_vision_model, list(settings.llm_vision_fallback_models)


async def test_fallback_vision_model_reads_receipt(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    primary, fallbacks = vision_models()
    receipt_chat.vision_errors[primary] = RuntimeError("провайдер ответил 502")
    receipt_chat.vision_replies[fallbacks[0]] = receipt_json(receipt_chat)

    response = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nreceipt", "image/png"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "accepted"
    assert [call["model"] for call in receipt_chat.vision_calls] == [primary, fallbacks[0]]


async def test_all_vision_models_failed_keeps_the_attempt(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    primary, fallbacks = vision_models()
    for model in [primary, *fallbacks]:
        receipt_chat.vision_errors[model] = RuntimeError("провайдер недоступен")

    response = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nreceipt", "image/png"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "rejected"
    assert "Не получилось проверить чек" in response.json()["reason"]
    assert response.json()["appointment"]["status"] == "awaiting_payment"
    assert response.json()["appointment"]["receipt_attempts"] == 0
    assert [call["model"] for call in receipt_chat.vision_calls] == [primary, *fallbacks]
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert [event["kind"] for event in detail.json()["events"]] == ["created"]


async def test_json_answer_stops_the_chain(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    primary, _ = vision_models()
    receipt_chat.vision_replies[primary] = json.dumps({"is_receipt": False})

    response = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nreceipt", "image/png"
    )

    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "rejected"
    assert "не похоже на чек" in response.json()["reason"]
    assert response.json()["appointment"]["receipt_attempts"] == 1
    # Ответ с JSON финальный: запасные модели не вызывались.
    assert [call["model"] for call in receipt_chat.vision_calls] == [primary]


async def test_two_failed_checks_go_to_manual_review(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    """Второй сбой проверки подряд — исключение: чек ждёт человека, запись не снята."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    primary, fallbacks = vision_models()
    for model in [primary, *fallbacks]:
        receipt_chat.vision_errors[model] = RuntimeError("провайдер недоступен")

    first = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nfirst", "image/png"
    )
    second = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nsecond", "image/png"
    )

    assert first.json()["verdict"] == "rejected"
    assert first.json()["appointment"]["receipt_review"] is False
    # Первый сбой попытку не тратит: клиент просто присылает чек ещё раз.
    assert first.json()["appointment"]["receipt_attempts"] == 0
    assert second.status_code == 200, second.text
    assert second.json()["appointment"]["status"] == "awaiting_payment"
    assert second.json()["appointment"]["receipt_review"] is True
    assert second.json()["appointment"]["receipt_attempts"] == 0
    assert "на проверку" in second.json()["reason"]
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    events = detail.json()["events"]
    assert [event["kind"] for event in events] == ["created", "receipt_needs_review"]
    assert events[-1]["actor"] == "system"
    # Слот остаётся за клиентом: срок оплаты тот же, запись не подтверждена.
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={today(1)}&date_to={today(1)}"),
        headers=auth(owner["token"]),
    )
    slot = next(item for item in day.json()["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "held"
    client_texts = texts_to(telegram_booking, CLIENT_TG_ID)
    assert any("Чек отправлен на проверку" in text for text in client_texts)
    # Обещания, что время подтвердит администратор, клиент не получает.
    assert not any("подтвердит" in text for text in client_texts)
    admin_cards = cards_to(telegram_booking, ADMIN_TG_ID)
    review_cards = [card["text"] for card in admin_cards if "Чек на проверке" in card["text"]]
    assert review_cards
    assert "reply_markup" not in next(
        card for card in admin_cards if "Чек на проверке" in card["text"]
    )


async def test_unreadable_file_on_last_attempt_goes_to_review(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    """Нечитаемый файл на последней попытке не снимает запись, а уходит человеку."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client,
        owner,
        api_key,
        workspace_id,
        assistant_id,
        today(1),
        **prepayment_body(receipt_max_attempts=2),
    )
    scan = b"%PDF-1.4\n% no text layer\n"

    first = await _upload(modules_client, api_key, appointment["id"], scan, "application/pdf")
    second = await _upload(modules_client, api_key, appointment["id"], scan, "application/pdf")

    assert first.json()["appointment"]["receipt_review"] is False
    assert first.json()["appointment"]["receipt_attempts"] == 1
    assert second.json()["appointment"]["status"] == "awaiting_payment"
    assert second.json()["appointment"]["receipt_review"] is True
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert [event["kind"] for event in detail.json()["events"]] == [
        "created",
        "receipt_rejected",
        "receipt_needs_review",
    ]


async def test_ordinary_rejection_never_goes_to_review(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    """Отказ по сумме — обычный путь: причина и просьба прислать другой чек."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    receipt_json(receipt_chat, amount=1000)

    first = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nfirst", "image/png"
    )
    second = await _upload(
        modules_client, api_key, appointment["id"], b"\x89PNG\r\n\x1a\nsecond", "image/png"
    )

    assert "В чеке 1 000 ₽, а предоплата — 7 500 ₽" in first.json()["reason"]
    assert second.json()["appointment"]["receipt_review"] is False
    assert second.json()["appointment"]["receipt_attempts"] == 2


async def test_duplicate_receipt_does_not_go_to_review(
    modules_client, modules_db, telegram_booking, receipt_chat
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
        work_end="11:00",
        **prepayment_body(),
    )
    slots = await public_slots(modules_client, api_key, target)
    first = await modules_client.post(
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
    second = await modules_client.post(
        public_url("/appointments"),
        json={
            "slot_id": slots["items"][1]["id"],
            "channel": "telegram",
            "external_user_id": "777002",
            "client_name": "Борис",
            "client_contact": "@boris",
        },
        headers=auth(api_key),
    )
    receipt_json(receipt_chat)
    content = b"\x89PNG\r\n\x1a\nduplicate-receipt"

    await _upload(modules_client, api_key, first.json()["id"], content, "image/png")
    repeated = await _upload(modules_client, api_key, second.json()["id"], content, "image/png")

    assert "уже приложен к другой записи" in repeated.json()["reason"]
    assert repeated.json()["appointment"]["receipt_review"] is False


async def test_manual_accept_of_reviewed_receipt_books_appointment(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    """Единственное действие человека: принять чек с причиной, запись становится боевой."""
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    primary, fallbacks = vision_models()
    for model in [primary, *fallbacks]:
        receipt_chat.vision_errors[model] = RuntimeError("провайдер недоступен")
    for index in range(2):
        await _upload(
            modules_client,
            api_key,
            appointment["id"],
            b"\x89PNG\r\n\x1a\nreceipt-%d" % index,
            "image/png",
        )

    accepted = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/receipt/accept"),
        json={"reason": "Сумма и получатель сверены по чеку вручную"},
        headers=auth(owner["token"]),
    )

    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["status"] == "booked"
    assert body["receipt_review"] is False
    assert body["paid_at"] is not None
    assert [event["kind"] for event in body["events"]] == [
        "created",
        "receipt_needs_review",
        "receipt_accepted_manually",
    ]
    manual = body["events"][-1]
    assert manual["actor"] == "admin"
    assert manual["actor_user_id"] is not None
    assert manual["payload"]["reason"] == "Сумма и получатель сверены по чеку вручную"
    day = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/slots?date_from={today(1)}&date_to={today(1)}"),
        headers=auth(owner["token"]),
    )
    slot = next(item for item in day.json()["items"] if item["id"] == appointment["slot"]["id"])
    assert slot["status"] == "busy"
    assert any("Оплата получена" in text for text in texts_to(telegram_booking, CLIENT_TG_ID))


async def test_accept_receipt_requires_reason_and_admin_role(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    url = panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/receipt/accept")

    empty = await modules_client.post(url, json={"reason": "   "}, headers=auth(owner["token"]))
    assert empty.status_code == 422, empty.text
    assert empty.json()["error"]["code"] == "validation_failed"

    missing = await modules_client.post(url, json={}, headers=auth(owner["token"]))
    assert missing.status_code == 422, missing.text

    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "awaiting_payment"


async def test_editor_cannot_accept_receipt(
    modules_client, modules_db, telegram_booking, receipt_chat
) -> None:
    owner = await owner_session(modules_client)
    workspace_id, assistant_id, api_key = await seed_booking(modules_db)
    appointment, _ = await _awaiting(
        modules_client, owner, api_key, workspace_id, assistant_id, today(1), **prepayment_body()
    )
    # Редактор проекта: тот же маршрут, другая роль.
    editor = await register_and_login(modules_client, email="booking-receipt-editor@example.com")
    await add_membership(modules_db, workspace_id, editor["id"], Role.EDITOR)

    response = await modules_client.post(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}/receipt/accept"),
        json={"reason": "Сверено вручную"},
        headers=auth(editor["token"]),
    )

    assert response.status_code == 403, response.text
    detail = await modules_client.get(
        panel_url(workspace_id, assistant_id, f"/appointments/{appointment['id']}"),
        headers=auth(owner["token"]),
    )
    assert detail.json()["status"] == "awaiting_payment"


async def test_accept_requires_waiting_payment(
    modules_client, modules_db, telegram_booking, receipt_chat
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
    booked = await modules_client.post(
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

    url = panel_url(
        workspace_id, assistant_id, f"/appointments/{booked.json()['id']}/receipt/accept"
    )
    response = await modules_client.post(
        url, json={"reason": "Сверено вручную"}, headers=auth(owner["token"])
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "invalid_status"
