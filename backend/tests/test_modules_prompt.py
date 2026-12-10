"""Подсказки модулей в системном промпте: есть у включённого, нет у выключенного."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.modules import runtime as module_runtime
from app.core.modules.registry import module_store
from app.modules.assistants.models import Assistant
from app.modules.chat.pipeline import ChatPipeline
from app.modules.chat.prompts import PROMPT_VERSION, build_system_prompt
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone
from tests.conftest import FakeChat, FakeEmbedder, FakeVectorStore
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_KEY,
    assistant_module_row,
    install_module_row,
    make_account_rows,
    modules_db_fixture,
    modules_env_fixture,
)


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def hint_text() -> str:
    """Подсказка демо-модуля: та, что объявлена в его `register`."""
    module = module_store.get(DEMO_KEY)
    assert module is not None
    [hint] = module.prompt_hints
    return hint


async def ask(
    session_factory: async_sessionmaker[AsyncSession],
    workspace_id,
    assistant_id,
    chat: FakeChat,
) -> str:
    """Один вопрос через пайплайн: возвращает системный промпт запроса к модели."""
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
        await pipeline.answer(
            assistant=assistant,
            workspace=workspace,
            question="Хочу записаться",
            external_user_id="777",
        )
    return chat.messages[-1][0]["content"]


async def test_prompt_has_hint_of_enabled_module(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)
    chat = FakeChat()

    prompt = await ask(modules_db, workspace_id, assistant_id, chat)

    assert hint_text() in prompt
    assert "Подсказки модулей" in prompt


async def test_prompt_without_hint_of_disabled_module(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=False)
    chat = FakeChat()

    prompt = await ask(modules_db, workspace_id, assistant_id, chat)

    assert hint_text() not in prompt
    assert "Подсказки модулей" not in prompt


async def test_prompt_without_hint_of_not_installed_module(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await assistant_module_row(modules_db, assistant_id, enabled=True)
    chat = FakeChat()

    prompt = await ask(modules_db, workspace_id, assistant_id, chat)

    assert hint_text() not in prompt


async def test_runtime_returns_hints_only_for_enabled_modules(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
    assert await module_runtime.prompt_hints(session, assistant) == []

    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        assert await module_runtime.prompt_hints(session, assistant) == [hint_text()]


# Подсказка включённого модуля записи: в промпте она идёт после POLICY и владельца.
MODULE_HINT = "Подсказка модуля: записывай сам через инструменты, администратор не участвует."


def build_prompt_for_booking(topic: str = "запись на ботокс") -> str:
    """Промпт ассистента с инструкцией владельца и подсказкой включённого модуля."""
    assistant = Assistant(
        name="Дарья",
        tone=AssistantTone.NEUTRAL,
        language=AssistantLanguage.RU,
        system_prompt="Запись подтверждает администратор: он согласует время с клиентом.",
        strict_mode=True,
    )
    return build_system_prompt(
        assistant,
        context_chunks=[],
        fallback=False,
        lead_tool=True,
        topic=topic,
        module_hints=[MODULE_HINT],
    )


def test_prompt_version_grew_for_booking_policy() -> None:
    assert PROMPT_VERSION == 5


def test_booking_policy_goes_first_and_above_owner() -> None:
    prompt = build_prompt_for_booking()

    assert prompt.startswith(f"ПОЛИТИКА АССИСТЕНТА (версия {PROMPT_VERSION}")
    policy_rules = prompt.index("Запись на время делает только включённый")
    owner_rules = prompt.index("Инструкции владельца")
    module_hint = prompt.index(MODULE_HINT)
    assert policy_rules < owner_rules < module_hint


def test_booking_policy_forbids_promises_and_human_confirmation() -> None:
    prompt = build_prompt_for_booking()

    assert "Сам посмотри свободные окна" in prompt
    assert "окно подержим за вами" in prompt
    assert "подтверждение записи приходит после проверки чека" in prompt
    assert "не отвечай «инструмент недоступен»" in prompt
    assert "передал заявку" in prompt
    # Человек не исполнитель записи — ни подтверждения, ни связи с клиентом.
    assert "делать исполнителем записи человека" in prompt


def test_lead_tool_rule_separates_lead_from_booking() -> None:
    prompt = build_prompt_for_booking()

    assert "create_lead — для обращения без конкретного времени" in prompt
    assert "«передал заявку» в ответ на просьбу записаться — ложное обещание" in prompt
