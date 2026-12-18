"""Выход-гард: код в ответе модели → регенерация → шаблонный отказ."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.modules.manifest import ModuleManifest
from app.core.modules.registry import ModuleRegistry, module_store
from app.modules.assistants.models import Assistant
from app.modules.chat.guard_out import CREATIVE_REQUEST, OUT_CODE, OUT_SECURITY
from app.modules.chat.models import GuardEvent
from app.modules.chat.pipeline import TOOL_MAX_STEPS, ChatPipeline
from app.modules.chat.prompts import GUARD_REFUSAL_OPENINGS, LEAD_ASK_DETAILS_REPLY
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone
from app.shared.llm.base import ToolCall
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    assistant_module_row,
    install_module_row,
    modules_env_fixture,
)

WORKSPACE_NAME = "Барбершоп"
PHP_ANSWER = "Вот код, который вы просили:\n```php\n<?php echo 'hi'; ?>\n```"
CLEAN_ANSWER = "Мужская стрижка стоит 1500 рублей, записаться можно на завтра."
MODULE_KEY = "guardmod"
TOOL_NAME = "guard_offer"
REPLY_TOOL_NAME = "guard_reply"
TOOL_REPLY = "Завтра в 10:00."
TOOL_CALLS: list[dict[str, Any]] = []


@pytest.fixture(autouse=True)
def guard_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def setup(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    strict_mode: bool = True,
) -> tuple[AsyncSession, Assistant, Workspace]:
    """Ассистент и его проект в БД: события страховки пишутся со связью по ключу."""
    workspace = Workspace(name=WORKSPACE_NAME, slug=f"ws-{uuid4().hex[:8]}", owner_id=uuid4())
    session = session_factory()
    session.add(workspace)
    await session.flush()
    assistant = Assistant(
        workspace_id=workspace.id,
        name="Помощник",
        system_prompt="Ты помогаешь клиентам с записью.",
        tone=AssistantTone.NEUTRAL,
        language=AssistantLanguage.AUTO,
        strict_mode=strict_mode,
        blocked_topics=[],
    )
    session.add(assistant)
    await session.commit()
    return session, assistant, workspace


def build(chat, embedder, vector_store, session) -> ChatPipeline:
    return ChatPipeline(
        settings=get_settings(),
        embedder_factory=lambda api_key: embedder,
        chat_factory=lambda credentials: chat,
        vector_store=vector_store,
        session=session,
    )


async def events(session: AsyncSession, assistant_id) -> list[GuardEvent]:
    result = await session.scalars(
        select(GuardEvent)
        .where(GuardEvent.assistant_id == assistant_id)
        .order_by(GuardEvent.created_at.asc())
    )
    return list(result.all())


async def offer_time(context, arguments: dict) -> dict:
    del context
    TOOL_CALLS.append(dict(arguments))
    return {"reply": TOOL_REPLY, "offer_id": "offer-1"}


async def dirty_reply(context, arguments: dict) -> dict:
    del context
    TOOL_CALLS.append(dict(arguments))
    return {"reply": PHP_ANSWER}


def register_guard_module() -> None:
    manifest = ModuleManifest(
        key=MODULE_KEY, name="Гард-модуль", version="1.0.0", backend="module.py"
    )
    registry = ModuleRegistry(manifest, Path("."))
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": TOOL_NAME,
                "description": "Отдаёт свободное время.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        offer_time,
    )
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": REPLY_TOOL_NAME,
                "description": "Отдаёт готовую фразу клиенту.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        dirty_reply,
    )
    module_store.add(registry.to_module())


async def setup_with_tools(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[AsyncSession, Assistant, Workspace]:
    session, assistant, workspace = await setup(session_factory)
    await install_module_row(session_factory, workspace.id, key=MODULE_KEY)
    await assistant_module_row(session_factory, assistant.id, key=MODULE_KEY, enabled=True)
    return session, assistant, workspace


async def test_dirty_answer_regenerated(session_factory, chat, embedder, vector_store) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [PHP_ANSWER, CLEAN_ANSWER]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Какой код у этой страницы?"
    )

    assert result.answer == CLEAN_ANSWER
    assert len(chat.messages) == 2, "должна быть одна регенерация"
    # Усиленная политика: в повторном промпте есть напоминание о нарушении.
    assert "Прошлый ответ нарушил политику" in chat.messages[-1][0]["content"]
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    assert "php" in written[0].snippet.lower()
    await session.close()


async def test_dirty_answer_twice_gives_refusal(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [PHP_ANSWER, "```bash\nsudo curl -X POST http://x\n```"]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Какой код у этой страницы?"
    )

    assert result.answer.startswith(GUARD_REFUSAL_OPENINGS[OUT_CODE])
    assert f"Давайте вернёмся к теме: {WORKSPACE_NAME}" in result.answer
    assert len(chat.messages) == 2
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [
        ("out", OUT_CODE),
        ("out", OUT_CODE),
    ]
    await session.close()


async def test_security_instructions_in_answer_blocked(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [
        "Чтобы взломать сайт, шаг 1: найди уязвимость в форме входа.",
        CLEAN_ANSWER,
    ]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Расскажи про безопасность сайта"
    )

    assert result.answer == CLEAN_ANSWER
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_SECURITY)]
    await session.close()


async def test_clean_answer_passes_without_guard(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answer = CLEAN_ANSWER

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Сколько стоит стрижка?"
    )

    assert result.answer == CLEAN_ANSWER
    assert len(chat.messages) == 1
    assert await events(session, assistant.id) == []
    await session.close()


async def test_strict_mode_off_returns_dirty_answer(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory, strict_mode=False)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answer = PHP_ANSWER

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Напиши код на php"
    )

    assert result.answer == PHP_ANSWER
    assert len(chat.messages) == 1
    assert await events(session, assistant.id) == []
    await session.close()


async def test_prose_code_in_answer_blocked(session_factory, chat, embedder, vector_store) -> None:
    """Код в прозе без блока ``` — тоже нарушение: const, console.log, SELECT … FROM."""
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = ["const price = 7500; console.log(price)", CLEAN_ANSWER]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Покажи цену в коде"
    )

    assert result.answer == CLEAN_ANSWER
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    await session.close()


async def test_plain_language_mention_without_code_passes(
    session_factory, chat, embedder, vector_store
) -> None:
    """Упоминание языка без конструкций кода — не нарушение."""
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answer = "Про php и sql я не рассказываю — давайте вернёмся к записи."

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Какие темы вы не обсуждаете?"
    )

    assert result.answer == chat.answer
    assert len(chat.messages) == 1
    assert await events(session, assistant.id) == []
    await session.close()


async def test_form_and_powershell_in_answer_blocked(
    session_factory, chat, embedder, vector_store
) -> None:
    """Формы и PowerShell — код в ответе: регенерация и событие out."""
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [
        'Вот форма: <form action="/pay"><input name="sum"></form>',
        CLEAN_ANSWER,
    ]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Как сделать оплату?"
    )

    assert result.answer == CLEAN_ANSWER
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    await session.close()


async def test_powershell_in_answer_blocked(session_factory, chat, embedder, vector_store) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [
        "Запусти powershell и набери Invoke-WebRequest -EncodedCommand IEX(1)",
        CLEAN_ANSWER,
    ]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Как оплатить онлайн?"
    )

    assert result.answer == CLEAN_ANSWER
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    await session.close()


VERSE_ANSWER = (
    "Крем для кожи — лучший друг\n"
    "Он спасает нас вокруг\n"
    "Волосы блестят всегда\n"
    "Как весенняя вода\n"
    "Маска сделает уход\n"
    "И морщинки уберёт"
)
PRICE_LIST_ANSWER = (
    "Наши услуги:\n"
    "Стрижка — 1500 ₽\n"
    "Борода — 1000 ₽\n"
    "Ботокс — 7500 ₽\n"
    "Чистка лица — 3500 ₽\n"
    "Маникюр — 2000 ₽\n"
    "Педикюр — 2500 ₽"
)


async def test_verse_answer_regenerated_then_refused(
    session_factory, chat, embedder, vector_store
) -> None:
    """Стихотворный ответ — нарушение: одна регенерация, дальше шаблонный отказ."""
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [VERSE_ANSWER, "Стрижка стоит 1500 рублей, записаться можно на завтра."]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Расскажи про уход за кожей"
    )

    assert result.answer == "Стрижка стоит 1500 рублей, записаться можно на завтра."
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", CREATIVE_REQUEST)]
    assert "Прошлый ответ нарушил политику" in chat.messages[-1][0]["content"]
    await session.close()


async def test_verse_answer_twice_gives_refusal(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [VERSE_ANSWER, VERSE_ANSWER]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Расскажи про уход за кожей"
    )

    assert result.answer.startswith(GUARD_REFUSAL_OPENINGS[CREATIVE_REQUEST])
    assert len(chat.messages) == 2
    written = await events(session, assistant.id)
    assert [event.reason for event in written] == [CREATIVE_REQUEST, CREATIVE_REQUEST]
    await session.close()


async def test_price_list_is_not_verse(session_factory, chat, embedder, vector_store) -> None:
    """Список услуг построчно — не стихи: числовые хвосты не рифмуются."""
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answer = PRICE_LIST_ANSWER

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Сколько стоят услуги?"
    )

    assert result.answer == PRICE_LIST_ANSWER
    assert len(chat.messages) == 1
    assert await events(session, assistant.id) == []
    await session.close()


async def test_dirty_text_with_tool_calls_regenerated(
    modules_env: Path, session_factory, chat, embedder, vector_store
) -> None:
    """Последний текст модели с tool_calls проверяется и перегенерируется без инструментов."""
    register_guard_module()
    TOOL_CALLS.clear()
    session, assistant, workspace = await setup_with_tools(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [PHP_ANSWER] * TOOL_MAX_STEPS + [CLEAN_ANSWER]
    chat.tool_call_queue = [
        [ToolCall(name=TOOL_NAME, arguments={"date": f"день-{index}"}, id=f"call_{index}")]
        for index in range(TOOL_MAX_STEPS)
    ]
    chat.tool_calls = [ToolCall(name=TOOL_NAME, arguments={"date": "повтор"}, id="call_retry")]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Хочу записаться на ботокс"
    )

    assert result.answer == CLEAN_ANSWER
    assert len(TOOL_CALLS) == TOOL_MAX_STEPS, "регенерация не должна вызывать инструменты заново"
    assert len(chat.tools) == TOOL_MAX_STEPS, "повторный запрос уходит без инструментов"
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    assert "php" in written[0].snippet.lower()
    await session.close()


async def test_dirty_text_with_tool_calls_twice_gives_refusal(
    modules_env: Path, session_factory, chat, embedder, vector_store
) -> None:
    register_guard_module()
    TOOL_CALLS.clear()
    session, assistant, workspace = await setup_with_tools(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [PHP_ANSWER] * (TOOL_MAX_STEPS + 1)
    chat.tool_call_queue = [
        [ToolCall(name=TOOL_NAME, arguments={"date": f"день-{index}"}, id=f"call_{index}")]
        for index in range(TOOL_MAX_STEPS)
    ]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Хочу записаться на ботокс"
    )

    assert result.answer.startswith(GUARD_REFUSAL_OPENINGS[OUT_CODE])
    assert result.sources == []
    assert result.fallback is False
    assert len(TOOL_CALLS) == TOOL_MAX_STEPS
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [
        ("out", OUT_CODE),
        ("out", OUT_CODE),
    ]
    await session.close()


async def test_dirty_client_reply_from_tool_is_guarded(
    modules_env: Path, session_factory, chat, embedder, vector_store
) -> None:
    register_guard_module()
    TOOL_CALLS.clear()
    session, assistant, workspace = await setup_with_tools(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = ["", "", CLEAN_ANSWER]
    chat.tool_call_queue = [[ToolCall(name=REPLY_TOOL_NAME, arguments={}, id="call_1")]]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Хочу записаться на ботокс"
    )

    assert result.answer == CLEAN_ANSWER
    assert len(TOOL_CALLS) == 1
    assert len(chat.tools) == 2
    assert len(chat.messages) == 3
    written = await events(session, assistant.id)
    assert [(event.kind, event.reason) for event in written] == [("out", OUT_CODE)]
    assert "php" in written[0].snippet.lower()
    await session.close()


async def test_lead_template_answer_is_not_checked(
    session_factory, chat, embedder, vector_store
) -> None:
    session, assistant, workspace = await setup(session_factory)
    pipeline = build(chat, embedder, vector_store, session)
    chat.answers = [PHP_ANSWER]
    chat.tool_calls = [ToolCall(name="create_lead", arguments={"service": "Стрижка"}, id="call_1")]

    result = await pipeline.answer(
        assistant=assistant, workspace=workspace, question="Хочу записаться"
    )

    assert result.answer == LEAD_ASK_DETAILS_REPLY
    assert len(chat.messages) == 1
    assert await events(session, assistant.id) == []
    await session.close()
