"""Гард ответов про запись: обещания окна, реквизитов и подтверждения человеком.

Положительные кейсы — живая фраза бота «Инструмент записи сейчас недоступен…
Окно подержим за вами… Реквизиты пришлю следом» и её варианты; отрицательные —
вопросы и предложения, которые трогать нельзя. Отдельно — пайплайн: ответ после
инструментов заменяется честным текстом по фактическому состоянию, а срабатывания
пишутся в `guard_events`. Модуль записи здесь объявлен прямо в тесте: гарду важны
инструмент и его ответ, а не пакет на диске.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.modules.manifest import ModuleManifest
from app.core.modules.registry import ModuleRegistry, module_store
from app.modules.assistants.models import Assistant
from app.modules.chat.booking_guard import (
    BOOKING_PROMISE,
    HONEST_RETRY_REPLY,
    HONEST_SLOTS_REPLY,
    HUMAN_CONFIRMATION,
    TOOL_UNAVAILABLE,
    BookingFacts,
    check_booking_reply,
    claims_booking,
    honest_reply,
)
from app.modules.chat.models import GuardEvent
from app.modules.chat.pipeline import ChatPipeline
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone
from app.shared.llm.base import ToolCall
from tests.conftest import FakeChat, FakeEmbedder, FakeVectorStore
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    assistant_module_row,
    install_module_row,
    make_account_rows,
    modules_env_fixture,
)

# Ответ бота салону «Уход дарьи» из разбора: каждая фраза здесь — ложное обещание.
REAL_BOT_REPLY = (
    "Инструмент записи сейчас недоступен, поэтому я передам заявку Дарье — она "
    "подтвердит окно и детали. Окно подержим за вами, но окончательно оно "
    "закрепляется после предоплаты 1 000 ₽ (входит в стоимость). Реквизиты пришлю следом…"
)
MODULE_KEY = "holdmod"
TOOL_NAME = "fake_booking_hold"
TOOL_REPLY = "Свободно завтра в 10:00 и в 12:00."
COMMIT_TOOL_NAME = "fake_booking_commit"
COMMIT_REPLY = "Время удержано за вами и ждёт оплаты — пришлите чек."
TOOL_CALLS: list[dict[str, Any]] = []

HUMAN_PROMISES = [
    "Передам заявку Дарье — она подтвердит окно.",
    "После согласования с администратором всё будет готово.",
    "Ждём подтверждения администратора.",
    "Запись согласует мастер.",
    "Время подтвердит Дарья.",
    "Уточню у администратора и вернусь.",
    "Окончательно запись подтвердит владелец.",
]

# Человек как исполнитель записи без единого «глагола из списка»: он связывается,
# пишет первым или распоряжается записью.
HUMAN_CONTACTS = [
    "Дарья свяжется с вами и всё уточнит.",
    "Ждите сообщения от Дарьи.",
    "Запись у Дарьи, она вам напишет.",
    "Мастер вам позвонит и подскажет время.",
    "Ожидайте звонка администратора.",
]

WINDOW_PROMISES = [
    "Окно подержим за вами.",
    "Окончательно оно закрепится после предоплаты.",
    "Время уже закреплено за вами.",
    "Реквизиты пришлю следом.",
    "Пришлю реквизиты позже.",
    "Не могу записать вас прямо сейчас по техническим причинам.",
    "Инструмент записи сейчас недоступен.",
    "Запись временно недоступна.",
]

# Удержание без слов «закреплено» и «после оплаты»: время объявлено клиентским,
# а бронь — делом одной предоплаты.
HOLD_WITHOUT_STOCK_WORDS = [
    "Предоплата 1 000 ₽ — и время ваше.",
    "Место ваше, ждём чек.",
    "Окно ваше, пришлите чек об оплате.",
    "Бронь оформим сразу после предоплаты.",
    "Сразу после оплаты оформим бронь на пятницу.",
]

# Реквизиты «следом» с вставкой до восьми слов и в обратном порядке.
LATE_REQUISITES = [
    # Фраза из прода дословно: между «Реквизиты» и «следом» шесть слов.
    "Реквизиты для предоплаты 1 000 ₽ пришлю следом, в этом же диалоге.",
    "Реквизиты для оплаты я отправлю вам позже.",
    "Реквизиты придут потом, в этом же диалоге.",
    "Пришлю реквизиты следом.",
    "Отправлю реквизиты после оплаты.",
]

# Инструмент недоступен — в других словах, без слова «инструмент».
UNAVAILABLE = [
    "Календарь не отвечает, попробуйте позже.",
    "Календарь сейчас недоступен.",
    "Расписание не работает.",
    "График недоступен.",
    "Запись временно не работает.",
]

# Зачин-предложение не спасает обещание: «давайте» и «если» — те же обещания.
PREFIX_PROMISES = [
    "Давайте подержим окно за вами до вечера.",
    "Давайте закрепим время за вами после предоплаты.",
    "Если внесёте предоплату, окно закрепится за вами.",
    "Если оплатите сегодня, время ваше.",
    "Чтобы время осталось за вами, внесите предоплату.",
]

SAFE = [
    "Передать заявку администратору?",
    "Могу уточнить у администратора, если хотите.",
    "Администратор увидит заявку в панели и свяжется с вами.",
    "Запись на ботокс стоит 5 000 ₽, длится час.",
    "Подтверждение записи приходит после проверки чека.",
    "Свободные окна: завтра в 10:00 и в 12:00 — какое вам удобнее?",
    "После оплаты пришлите чек об оплате — скриншот или PDF.",
]


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def offer_time(context, arguments: dict) -> dict:
    """Инструмент модуля: запоминает контекст вызова и отдаёт фразу о свободном времени."""
    TOOL_CALLS.append({"arguments": dict(arguments), "external_user_id": context.external_user_id})
    return {"reply": TOOL_REPLY, "hold_id": "hold-1"}


async def commit_slot(context, arguments: dict) -> dict:
    """Инструмент модуля, который действительно удерживает время: ответ с `committed`."""
    TOOL_CALLS.append({"arguments": dict(arguments), "external_user_id": context.external_user_id})
    return {"reply": COMMIT_REPLY, "committed": True, "appointment_id": "appt-1"}


def register_booking_module() -> None:
    """Модуль записи только с инструментом: модели он нужен, пакет на диске — нет."""
    manifest = ModuleManifest(
        key=MODULE_KEY, name="Инструмент записи", version="1.0.0", backend="module.py"
    )
    registry = ModuleRegistry(manifest, Path("."))
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": TOOL_NAME,
                "description": "Удерживает слот и отдаёт свободное время.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        offer_time,
    )
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": COMMIT_TOOL_NAME,
                "description": "Удерживает выбранное время и отдаёт реквизиты.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        commit_slot,
    )
    module_store.add(registry.to_module())


async def ask(
    session_factory: async_sessionmaker[AsyncSession],
    workspace_id,
    assistant_id,
    chat: FakeChat,
    *,
    question: str = "Хочу записаться на ботокс",
) -> str:
    """Ответ пайплайна клиенту; журнал страховки коммитится, как в маршруте тест-чата."""
    async with session_factory() as session:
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
            question=question,
            external_user_id="777",
        )
        await session.commit()
    return answer.answer


async def guard_events(
    session_factory: async_sessionmaker[AsyncSession], assistant_id
) -> list[GuardEvent]:
    async with session_factory() as session:
        rows = await session.scalars(
            select(GuardEvent).where(GuardEvent.assistant_id == assistant_id)
        )
        return list(rows.all())


def test_real_bot_phrase_is_defused() -> None:
    verdict = check_booking_reply(REAL_BOT_REPLY)

    assert verdict.text == HONEST_RETRY_REPLY
    assert set(verdict.reasons) == {TOOL_UNAVAILABLE, HUMAN_CONFIRMATION, BOOKING_PROMISE}
    # Вырезаны все три обещания, а не только «передам заявку».
    assert len({sentence for _, sentence in verdict.removed}) == 3
    for fragment in ("подержим", "закрепится", "пришлю следом", "недоступ", "Дарье"):
        assert fragment not in verdict.text


def test_phrase_with_promises_is_detected() -> None:
    assert claims_booking(REAL_BOT_REPLY)


@pytest.mark.parametrize("text", HUMAN_PROMISES)
def test_human_confirmation_is_cut(text: str) -> None:
    verdict = check_booking_reply(text)

    assert HUMAN_CONFIRMATION in verdict.reasons
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", HUMAN_CONTACTS)
def test_human_executor_without_confirmation_verbs_is_cut(text: str) -> None:
    """Человек — исполнитель записи: он связывается, пишет или ждёт клиента у себя."""
    verdict = check_booking_reply(text)

    assert verdict.reasons == (HUMAN_CONFIRMATION,)
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", WINDOW_PROMISES)
def test_window_and_requisites_promises_are_cut(text: str) -> None:
    verdict = check_booking_reply(text)

    assert verdict.reasons
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", HOLD_WITHOUT_STOCK_WORDS)
def test_hold_without_stock_words_is_cut(text: str) -> None:
    verdict = check_booking_reply(text)

    assert BOOKING_PROMISE in verdict.reasons
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", LATE_REQUISITES)
def test_requisites_promised_for_later_are_cut(text: str) -> None:
    """Реквизиты выдаёт инструмент удержания, а не следующее сообщение."""
    verdict = check_booking_reply(text)

    assert verdict.reasons == (BOOKING_PROMISE,)
    assert verdict.text == HONEST_RETRY_REPLY
    # Даже после успешных свободных окон «следом» остаётся обещанием.
    assert claims_booking(text, facts=BookingFacts(tool_used=True))


@pytest.mark.parametrize("text", UNAVAILABLE)
def test_calendar_unavailable_is_cut(text: str) -> None:
    verdict = check_booking_reply(text)

    assert verdict.reasons == (TOOL_UNAVAILABLE,)
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", PREFIX_PROMISES)
def test_offer_prefix_does_not_save_a_promise(text: str) -> None:
    """«Давайте подержим окно за вами» — обещание, хотя начинается с «давайте»/«если»."""
    verdict = check_booking_reply(text)

    assert verdict.reasons
    assert text not in verdict.text
    assert verdict.text == HONEST_RETRY_REPLY


@pytest.mark.parametrize("text", SAFE)
def test_questions_and_offers_are_kept(text: str) -> None:
    assert not claims_booking(text)
    assert check_booking_reply(text).text == text


def test_honest_sentences_stay_next_to_cut_ones() -> None:
    verdict = check_booking_reply("Завтра в 10:00 свободно. Окно подержим за вами.")

    assert verdict.text == "Завтра в 10:00 свободно."
    assert verdict.reasons == (BOOKING_PROMISE,)


def test_honest_reply_uses_state_of_module_tools() -> None:
    # «Реквизиты следом» неправда всегда: их выдаёт инструмент удержания.
    promise = "Реквизиты пришлю следом."
    assert check_booking_reply(promise, facts=BookingFacts(tool_used=True)).text == (
        HONEST_SLOTS_REPLY
    )
    # Инструмент дал готовую фразу клиенту — она и подставляется.
    facts = BookingFacts(tool_used=True, client_reply="Свободно завтра в 10:00 и в 12:00.")
    assert check_booking_reply(promise, facts=facts).text == "Свободно завтра в 10:00 и в 12:00."
    # Инструмент не вызывался: обещать нечего, клиент получает просьбу повторить.
    assert check_booking_reply(promise).text == HONEST_RETRY_REPLY


def test_hold_wording_after_committed_tool_is_kept() -> None:
    """После реального удержания «слот удержан» — правда модуля, а не обещание."""
    held = "Слот удержан на 30 минут, пришлите чек об оплате."
    free_slots_only = BookingFacts(tool_used=True)

    committed = BookingFacts(tool_used=True, committed=True)

    assert check_booking_reply(held, facts=committed).text == held
    assert check_booking_reply(held).text == HONEST_RETRY_REPLY
    # Свободные окна — ещё не занятое время: одного вызова читающего инструмента мало.
    assert check_booking_reply(held, facts=free_slots_only).reasons == (BOOKING_PROMISE,)


def test_booking_claim_needs_a_committed_tool_call() -> None:
    claim = "Записал вас на завтра в 10:00."

    assert check_booking_reply(claim).text == HONEST_RETRY_REPLY
    assert check_booking_reply(claim, facts=BookingFacts(tool_used=True)).reasons == (
        BOOKING_PROMISE,
    )
    assert check_booking_reply(claim, facts=BookingFacts(tool_used=True, committed=True)).text == (
        claim
    )


def test_hold_promise_works_after_reading_tool_call() -> None:
    """Дефект прода: модель посмотрела свободные окна и всё равно обещает удержание."""
    promise = "Окно подержим за вами, окончательно оно закрепляется после предоплаты."
    facts = BookingFacts(tool_used=True, client_reply="Свободное время: пн, 12 января — 10:00.")

    verdict = check_booking_reply(promise, facts=facts)

    assert verdict.reasons == (BOOKING_PROMISE,)
    assert verdict.text == facts.client_reply


def test_payment_reply_from_tool_is_kept() -> None:
    """Ответ с реальными реквизитами и суммой из инструмента — не обещание."""
    payment = (
        "Время удержано за вами и ждёт оплаты до пн, 12 января 10:20 (Europe/Moscow).\n"
        "Предоплата — 1 000 ₽.\n"
        "Реквизиты: 2202 2000 0000 1234\n"
        "Получатель: Иванов Иван Иванович\n"
        "Пришлите сюда чек об оплате — скриншот или PDF."
    )
    committed = BookingFacts(tool_used=True, committed=True, client_reply=payment)

    assert check_booking_reply(payment, facts=committed).text == payment
    # Без подтверждённого удержания те же слова — выдумка: реквизитов у модели нет.
    assert check_booking_reply(payment).reasons == (BOOKING_PROMISE,)


def test_honest_reply_survives_empty_client_reply() -> None:
    assert honest_reply(BookingFacts(client_reply=None)) == HONEST_RETRY_REPLY
    assert honest_reply(BookingFacts(tool_used=True, client_reply=None)) == HONEST_SLOTS_REPLY
    assert honest_reply(BookingFacts(client_reply="   ")) == HONEST_RETRY_REPLY
    assert honest_reply(BookingFacts(client_reply="Свободное время: пн, 12 января — 10:00.")) == (
        "Свободное время: пн, 12 января — 10:00."
    )


async def test_pipeline_defuses_real_bot_phrase(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(session_factory)
    chat = FakeChat(answer=REAL_BOT_REPLY)

    answer = await ask(session_factory, workspace_id, assistant_id, chat)

    assert answer == HONEST_RETRY_REPLY
    events = await guard_events(session_factory, assistant_id)
    assert {event.reason for event in events} == {
        TOOL_UNAVAILABLE,
        HUMAN_CONFIRMATION,
        BOOKING_PROMISE,
    }
    assert all(event.kind == "out" for event in events)
    assert all(len(event.snippet) <= 500 for event in events)
    assert any("подержим" in event.snippet for event in events)


async def test_pipeline_keeps_question_about_administrator(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(session_factory)
    text = "Могу уточнить у администратора, если хотите."
    chat = FakeChat(answer=text)

    answer = await ask(session_factory, workspace_id, assistant_id, chat)

    assert answer == text
    assert await guard_events(session_factory, assistant_id) == []


async def test_pipeline_replaces_promise_with_honest_tool_state(
    modules_env: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    register_booking_module()
    workspace_id, assistant_id = await make_account_rows(session_factory)
    await install_module_row(session_factory, workspace_id, key=MODULE_KEY)
    await assistant_module_row(session_factory, assistant_id, key=MODULE_KEY, enabled=True)
    chat = FakeChat()
    chat.answers = ["", "Реквизиты пришлю следом."]
    chat.tool_call_queue = [[ToolCall(name=TOOL_NAME, arguments={"date": "завтра"}, id="call_1")]]

    answer = await ask(session_factory, workspace_id, assistant_id, chat)

    # Ответ после инструмента: обещание реквизитов вырезано, вместо него — свободное время.
    assert answer == TOOL_REPLY
    assert "следом" not in answer
    assert TOOL_CALLS[-1]["external_user_id"] == "777"
    events = await guard_events(session_factory, assistant_id)
    assert [event.reason for event in events] == [BOOKING_PROMISE]


async def test_pipeline_cuts_hold_promise_after_free_slots(
    modules_env: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Дефект прода: свободные окна посмотрели, время не удержали, а обещание ушло клиенту."""
    register_booking_module()
    workspace_id, assistant_id = await make_account_rows(session_factory)
    await install_module_row(session_factory, workspace_id, key=MODULE_KEY)
    await assistant_module_row(session_factory, assistant_id, key=MODULE_KEY, enabled=True)
    chat = FakeChat()
    chat.answers = ["", "Окно подержим за вами. Реквизиты пришлю следом."]
    chat.tool_call_queue = [[ToolCall(name=TOOL_NAME, arguments={"date": "завтра"}, id="call_1")]]

    answer = await ask(session_factory, workspace_id, assistant_id, chat)

    # Инструмент ответил свободными окнами — значит, честный текст про них и уходит клиенту.
    assert answer == TOOL_REPLY
    events = await guard_events(session_factory, assistant_id)
    assert [event.reason for event in events] == [BOOKING_PROMISE]


async def test_pipeline_keeps_hold_wording_after_committed_tool(
    modules_env: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Инструмент действительно удержал время: его фраза клиенту не режется."""
    register_booking_module()
    workspace_id, assistant_id = await make_account_rows(session_factory)
    await install_module_row(session_factory, workspace_id, key=MODULE_KEY)
    await assistant_module_row(session_factory, assistant_id, key=MODULE_KEY, enabled=True)
    chat = FakeChat()
    chat.answers = ["", COMMIT_REPLY]
    chat.tool_call_queue = [
        [ToolCall(name=COMMIT_TOOL_NAME, arguments={"starts_at": "2026-01-12T10:00:00"}, id="c1")]
    ]

    answer = await ask(session_factory, workspace_id, assistant_id, chat)

    assert answer == COMMIT_REPLY
    assert await guard_events(session_factory, assistant_id) == []


async def test_guard_works_without_session() -> None:
    chat = FakeChat(answer=REAL_BOT_REPLY)
    pipeline = ChatPipeline(
        settings=get_settings(),
        embedder_factory=lambda key: FakeEmbedder(),
        chat_factory=lambda credentials: chat,
        vector_store=FakeVectorStore(),
    )
    # Без сессии гард тоже работает: ответ модели не должен обещать запись.
    assistant = SimpleNamespace(
        id=uuid4(),
        name="Помощник",
        tone=AssistantTone.NEUTRAL,
        language=AssistantLanguage.RU,
        system_prompt="",
        strict_mode=True,
        topic_scope="",
        blocked_topics=[],
    )
    workspace = Workspace(name="Проект")

    answer = await pipeline.answer(assistant=assistant, workspace=workspace, question="Запишите")

    assert answer.answer == HONEST_RETRY_REPLY
