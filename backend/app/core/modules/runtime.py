"""Runtime модульной системы: guard-зависимости маршрутов, ноды и callback-кнопки.

Ядро монтирует маршруты модуля при старте процесса, а доступность решает база:
модуль установлен на проект (installed) и, для маршрутов ассистента, включён
тумблером. Иначе — 404 module_disabled, без утечки данных модуля.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ModuleDisabledError
from app.core.modules.models import AssistantModule, InstalledModule
from app.core.modules.registry import (
    LLMToolDefinition,
    ScenarioNodeExecutor,
    callback_route,
    module_store,
)
from app.core.modules.service import installed_or_raise
from app.core.rbac import SessionDep
from app.modules.assistants.models import Assistant
from app.modules.assistants.service import get_assistant_or_404
from app.modules.public_api.keys import ApiIdentityDep, ensure_api_scope
from app.modules.public_api.scopes import SCOPE_MODULES
from app.modules.workspaces.models import Workspace
from app.shared.enums import Channel, ModuleStatus

logger = logging.getLogger(__name__)


async def enabled_module_keys(
    session: AsyncSession, workspace_id: UUID, assistant_id: UUID
) -> set[str]:
    """Ключи модулей, установленных на проект и включённых у ассистента."""
    installed = await session.scalars(
        select(InstalledModule.module_key).where(
            InstalledModule.workspace_id == workspace_id,
            InstalledModule.status == ModuleStatus.INSTALLED,
        )
    )
    enabled = await session.scalars(
        select(AssistantModule.module_key).where(
            AssistantModule.assistant_id == assistant_id,
            AssistantModule.enabled.is_(True),
        )
    )
    return set(installed) & set(enabled)


def require_module_installed(module_key: str) -> Callable[..., Awaitable[InstalledModule]]:
    """Guard маршрутов уровня проекта: модуль установлен на проект."""

    async def dependency(workspace_id: UUID, session: SessionDep) -> InstalledModule:
        return await installed_or_raise(session, workspace_id, module_key)

    return dependency


def require_module_enabled(module_key: str) -> Callable[..., Awaitable[InstalledModule]]:
    """Guard маршрутов ассистента: модуль установлен и включён у этого ассистента."""

    async def dependency(
        workspace_id: UUID, assistant_id: UUID, session: SessionDep
    ) -> InstalledModule:
        assistant = await get_assistant_or_404(
            session, workspace_id=workspace_id, assistant_id=assistant_id
        )
        installed = await installed_or_raise(session, workspace_id, module_key)
        enabled = await session.scalar(
            select(AssistantModule).where(
                AssistantModule.assistant_id == assistant.id,
                AssistantModule.module_key == module_key,
                AssistantModule.enabled.is_(True),
            )
        )
        if enabled is None:
            raise ModuleDisabledError(f"Модуль «{module_key}» выключен у ассистента")
        return installed

    return dependency


def require_module_enabled_for_api(module_key: str) -> Callable[..., Awaitable[InstalledModule]]:
    """Guard публичных маршрутов модуля: ассистент ключа включил модуль."""

    async def dependency(identity: ApiIdentityDep, session: SessionDep) -> InstalledModule:
        ensure_api_scope(identity, SCOPE_MODULES)
        installed = await installed_or_raise(session, identity.workspace.id, module_key)
        enabled = await session.scalar(
            select(AssistantModule).where(
                AssistantModule.assistant_id == identity.assistant.id,
                AssistantModule.module_key == module_key,
                AssistantModule.enabled.is_(True),
            )
        )
        if enabled is None:
            raise ModuleDisabledError(f"Модуль «{module_key}» выключен у ассистента")
        return installed

    return dependency


async def scenario_node_executors(
    session: AsyncSession, assistant: Assistant
) -> dict[str, ScenarioNodeExecutor]:
    """Исполнители нод включённых у ассистента модулей: тип ноды → хук."""
    keys = await enabled_module_keys(session, assistant.workspace_id, assistant.id)
    executors: dict[str, ScenarioNodeExecutor] = {}
    for module in module_store.modules():
        if module.key not in keys:
            continue
        for node_type, definition in module.scenario_nodes.items():
            if definition.execute is not None:
                executors[node_type] = definition.execute
    return executors


async def prompt_hints(session: AsyncSession, assistant: Assistant) -> list[str]:
    """Подсказки установленных и включённых у ассистента модулей для промпта.

    Фильтр тот же, что у обработчиков сообщений: модуль установлен на проект и
    включён тумблером ассистента. Порядок — по ключу модуля, чтобы промпт был
    стабильным между запросами.
    """
    keys = await enabled_module_keys(session, assistant.workspace_id, assistant.id)
    if not keys:
        return []
    return [
        hint
        for module in module_store.modules()
        if module.key in keys
        for hint in module.prompt_hints
    ]


async def llm_tools(session: AsyncSession, assistant: Assistant) -> list[LLMToolDefinition]:
    """Инструменты модели из установленных и включённых у ассистента модулей.

    Фильтр тот же, что у подсказок промпта: модуль установлен на проект и включён
    тумблером ассистента. Порядок — по ключу модуля, поэтому набор инструментов
    стабилен между запросами. Одноимённый инструмент двух модулей достаётся первому
    по ключу: ядро находит обработчик по имени функции.
    """
    keys = await enabled_module_keys(session, assistant.workspace_id, assistant.id)
    if not keys:
        return []
    tools: list[LLMToolDefinition] = []
    seen: set[str] = set()
    for module, tool in module_store.llm_tools():
        if module.key not in keys:
            continue
        if tool.name in seen:
            logger.warning("Инструмент «%s» объявлен дважды, взят первый по ключу", tool.name)
            continue
        seen.add(tool.name)
        tools.append(tool)
    return tools


@dataclass(frozen=True)
class LLMToolContext:
    """Контекст вызова инструмента модуля: диалог, канал и сессия."""

    session: AsyncSession
    assistant: Assistant
    workspace: Workspace
    channel: Channel
    external_user_id: str
    conversation_id: UUID | None = None
    bot_user_id: UUID | None = None


@dataclass
class TelegramCallbackContext:
    """Контекст обработчика кнопки или сообщения модуля в Telegram."""

    session: AsyncSession
    assistant: Assistant
    workspace: Workspace
    client: Any
    bot_user: Any
    chat_id: int
    cache: Any
    settings: Any
    # Сообщение, на котором нажата кнопка: по нему карточка редактируется на месте.
    message_id: int | None = None


async def handle_telegram_callback(
    *,
    session: AsyncSession,
    assistant: Assistant,
    workspace: Workspace,
    client: Any,
    bot_user: Any,
    chat_id: int,
    data: str,
    cache: Any,
    settings: Any,
    callback_id: str | None = None,
    message_id: int | None = None,
) -> bool:
    """Передаёт данные кнопки "mod:<key>:..." обработчику модуля.

    Возвращает `True`, если данные принадлежат модулю. Выключенный модуль не
    обрабатывает нажатие: диалог ядра ведёт себя как без модуля.
    """
    matched = callback_route(data)
    if matched is None:
        return False
    module, route, payload = matched
    keys = await enabled_module_keys(session, workspace.id, assistant.id)
    if module.key not in keys:
        logger.info("Кнопка модуля «%s» пришла при выключенном модуле", module.key)
        return True
    context = TelegramCallbackContext(
        session=session,
        assistant=assistant,
        workspace=workspace,
        client=client,
        bot_user=bot_user,
        chat_id=chat_id,
        cache=cache,
        settings=settings,
        message_id=message_id,
    )
    if callback_id is not None:
        try:
            await client.answer_callback_query(callback_id)
        except Exception:  # погасить «часики» важнее, чем упасть на этом
            logger.debug("Не удалось погасить callback_query %s", callback_id)
    try:
        await route.handler(context, payload)
    except Exception:
        logger.exception("Обработчик кнопки модуля «%s» упал", module.key)
    return True


async def handle_telegram_message(
    *,
    session: AsyncSession,
    assistant: Assistant,
    workspace: Workspace,
    client: Any,
    bot_user: Any,
    chat_id: int,
    message: dict,
    cache: Any,
    settings: Any,
) -> bool:
    """Отдаёт входящее сообщение обработчикам включённых модулей.

    Возвращает `True`, если модуль забрал сообщение: тогда общий RAG-пайплайн и
    ответ «понимаю только текст» не выполняются. Ошибка модуля не мешает диалогу:
    дальше сообщение идёт обычным путём.
    """
    keys = await enabled_module_keys(session, workspace.id, assistant.id)
    if not keys:
        return False
    context = TelegramCallbackContext(
        session=session,
        assistant=assistant,
        workspace=workspace,
        client=client,
        bot_user=bot_user,
        chat_id=chat_id,
        cache=cache,
        settings=settings,
        message_id=message.get("message_id"),
    )
    for module, handler in module_store.message_handlers():
        if module.key not in keys:
            continue
        try:
            if await handler(context, message):
                return True
        except Exception:
            logger.exception("Обработчик сообщений модуля «%s» упал", module.key)
    return False
