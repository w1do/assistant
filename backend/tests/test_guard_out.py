"""Выход-гард: код в ответе модели → регенерация → шаблонный отказ."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.chat.guard_out import CREATIVE_REQUEST, OUT_CODE, OUT_SECURITY
from app.modules.chat.models import GuardEvent
from app.modules.chat.pipeline import ChatPipeline
from app.modules.chat.prompts import GUARD_REFUSAL_OPENINGS
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone

WORKSPACE_NAME = "Барбершоп"
PHP_ANSWER = "Вот код, который вы просили:\n```php\n<?php echo 'hi'; ?>\n```"
CLEAN_ANSWER = "Мужская стрижка стоит 1500 рублей, записаться можно на завтра."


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
