"""Реестр модулей: что модуль объявляет ядру и как ядро это находит.

Модуль получает `ModuleRegistry` в своей функции `register(registry)` и объявляет
маршруты панели, ноды сценария, обработчики callback-кнопок Telegram, arq-задачи,
cron-задачи и хук установки. Ядро не знает имён модулей: оно спрашивает реестр.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.errors import ModuleIncompatibleError
from app.core.modules.manifest import ModuleManifest

logger = logging.getLogger(__name__)

MESSAGE_NODE_TYPE = "message"
# Префикс callback-данных модуля в Telegram: "mod:<key>:<payload>".
MODULE_CALLBACK_PREFIX = "mod"
MODULE_NAMESPACE = "ext_modules"
# Ключ результата инструмента: готовая фраза клиенту о фактическом состоянии.
LLM_TOOL_CLIENT_REPLY_KEY = "reply"
# Ключ результата инструмента: он подтвердил реальное удержание или запись.
LLM_TOOL_COMMITTED_KEY = "committed"


@dataclass(frozen=True)
class NodeExecution:
    """Результат исполнения ноды модуля: что показать и куда двигаться дальше."""

    text: str = ""
    # Кнопки сценария: (id, подпись), ядро маркирует их данными "scn:<id>".
    buttons: tuple[tuple[str, str], ...] = ()
    # Кнопки модуля с готовыми callback_data: (подпись, данные кнопки) как есть.
    direct_buttons: tuple[tuple[str, str], ...] = ()
    # Значение NodeActionKind ("none", "handoff", "collect_lead", "collect_contact").
    action: str = "none"


ScenarioNodeExecutor = Callable[[Any, Any], Awaitable[NodeExecution | None]]
TelegramCallbackHandler = Callable[[Any, str], Awaitable[bool]]
# Обработчик входящего сообщения: `handler(context, message)` → True, если обработал.
TelegramMessageHandler = Callable[[Any, dict], Awaitable[bool]]
# Обработчик инструмента модели: `handler(context, arguments)` → словарь результата.
LLMToolHandler = Callable[[Any, dict[str, Any]], Awaitable[dict[str, Any]]]
InstallHook = Callable[["InstallContext"], Awaitable[None]]


@dataclass
class InstallContext:
    """Контекст хука установки: сессия, проект и версии до/после установки."""

    session: Any
    workspace: Any
    module_key: str
    version: str
    previous_version: str | None = None


@dataclass(frozen=True)
class ScenarioNodeDefinition:
    """Тип ноды, объявленный модулем: схема data и хук исполнения."""

    node_type: str
    schema: type[BaseModel] | None = None
    execute: ScenarioNodeExecutor | None = None


@dataclass(frozen=True)
class CallbackRoute:
    """Обработчик callback-кнопок модуля: префикс данных и функция."""

    prefix: str
    handler: TelegramCallbackHandler


@dataclass(frozen=True)
class LLMToolDefinition:
    """Инструмент модуля для модели: спецификация OpenAI-tools и обработчик."""

    spec: dict[str, Any]
    handler: LLMToolHandler

    @property
    def name(self) -> str:
        return str(self.spec["function"]["name"]).strip()


@dataclass
class RegisteredModule:
    """Всё, что модуль объявил ядру, вместе с корнем пакета."""

    manifest: ModuleManifest
    root: Path
    panel_router: APIRouter | None = None
    workspace_router: APIRouter | None = None
    public_router: APIRouter | None = None
    scenario_nodes: dict[str, ScenarioNodeDefinition] = field(default_factory=dict)
    callback_routes: list[CallbackRoute] = field(default_factory=list)
    message_handlers: list[TelegramMessageHandler] = field(default_factory=list)
    prompt_hints: list[str] = field(default_factory=list)
    llm_tools: list[LLMToolDefinition] = field(default_factory=list)
    arq_functions: list[Callable] = field(default_factory=list)
    cron_jobs: list[Any] = field(default_factory=list)
    on_install: InstallHook | None = None

    @property
    def key(self) -> str:
        return self.manifest.key


class ModuleRegistry:
    """Реестр одного модуля: API, которое получает автор модуля в register(registry)."""

    def __init__(self, manifest: ModuleManifest, root: Path) -> None:
        self.manifest = manifest
        self.root = root
        self.panel_router: APIRouter | None = None
        self.workspace_router: APIRouter | None = None
        self.public_router: APIRouter | None = None
        self.scenario_nodes: dict[str, ScenarioNodeDefinition] = {}
        self.callback_routes: list[CallbackRoute] = []
        self.message_handlers: list[TelegramMessageHandler] = []
        self.prompt_hints: list[str] = []
        self.llm_tools: list[LLMToolDefinition] = []
        self.arq_functions: list[Callable] = []
        self.cron_jobs: list[Any] = []
        self.on_install: InstallHook | None = None

    @property
    def key(self) -> str:
        return self.manifest.key

    def register_panel_router(self, router: APIRouter) -> None:
        """Маршруты внутри карточки ассистента: /assistants/{id}/modules/<key>/..."""
        self.panel_router = router

    def register_workspace_router(self, router: APIRouter) -> None:
        """Маршруты уровня проекта: /workspaces/{id}/modules/<key>/..."""
        self.workspace_router = router

    def register_public_router(self, router: APIRouter) -> None:
        """Публичный API модуля: /public/modules/<key>/..., авторизация ключом ассистента."""
        self.public_router = router

    def register_scenario_node(
        self,
        node_type: str,
        *,
        schema: type[BaseModel] | None = None,
        execute: ScenarioNodeExecutor | None = None,
    ) -> None:
        """Регистрирует тип ноды сценария, схему её data и хук исполнения.

        Хук вызывается интерпретатором сценария как `execute(context, node)`; `node` —
        нода графа (`app.modules.scenarios.schemas.ScenarioNode`), `context` — контекст
        диалога канала (в Telegram это `ScenarioContext`). Возвращает `NodeExecution`
        или `None`, тогда нода отдаёт свой текст как обычная нода «message».
        """
        if node_type == MESSAGE_NODE_TYPE:
            raise ModuleIncompatibleError("Тип ноды «message» принадлежит ядру")
        if node_type not in self.manifest.scenario_nodes:
            raise ModuleIncompatibleError(
                f"Тип ноды «{node_type}» не объявлен в manifest.scenario_nodes"
            )
        self.scenario_nodes[node_type] = ScenarioNodeDefinition(
            node_type=node_type, schema=schema, execute=execute
        )

    def register_telegram_callback(self, prefix: str, handler: TelegramCallbackHandler) -> None:
        """Обработчик кнопок Telegram: данные вида "mod:<key>:<prefix><payload>".

        Хук вызывается как `handler(context, payload)`, где `payload` — остаток данных
        кнопки после "mod:<key>:". Возвращает `True`, если вызов обработан.
        """
        normalized = prefix.strip(":")
        full_prefix = f"{MODULE_CALLBACK_PREFIX}:{self.key}:"
        if normalized:
            full_prefix = f"{full_prefix}{normalized}:"
        self.callback_routes.append(CallbackRoute(prefix=full_prefix, handler=handler))

    def register_telegram_message_handler(self, handler: TelegramMessageHandler) -> None:
        """Обработчик входящих сообщений: `handler(context, message)` → True, если обработал.

        Хендлеры включённых у ассистента модулей вызываются до RAG-пайплайна и до
        ответа «понимаю только текст»: так модуль может принять текст и контакт.
        """
        self.message_handlers.append(handler)

    def register_prompt_hint(self, text: str) -> None:
        """Подсказка модуля для системного промпта ассистента.

        Подсказки модулей, установленных на проект и включённых у ассистента,
        попадают в промпт отдельным разделом: модуль сам формулирует, что модели
        нужно знать о его сценариях, а ядро имён модулей не знает.
        """
        hint = " ".join(text.split())
        if hint:
            self.prompt_hints.append(hint)

    def register_llm_tool(self, spec: dict[str, Any], handler: LLMToolHandler) -> None:
        """Инструмент модели (tool-calling) и его обработчик `handler(context, arguments)`.

        Спецификация — словарь формата OpenAI-tools:
        `{"type": "function", "function": {"name", "description", "parameters"}}`.
        Ядро отдаёт инструменты модели, только когда модуль установлен на проект и
        включён у ассистента, и направляет вызов по имени функции в обработчик:
        `context` — `app.core.modules.runtime.LLMToolContext`, `arguments` — аргументы
        вызова. Обработчик возвращает словарь для модели; готовую фразу клиенту о
        фактическом состоянии он кладёт в поле `LLM_TOOL_CLIENT_REPLY_KEY`, а признак
        «действие выполнено» — `LLM_TOOL_COMMITTED_KEY` = `True`: ядро разрешает тексту
        модели говорить об удержании и брони, только когда инструмент это подтвердил.
        """
        name = _tool_name(spec)
        if any(tool.name == name for tool in self.llm_tools):
            raise ModuleIncompatibleError(f"Инструмент «{name}» уже объявлен модулем")
        self.llm_tools.append(LLMToolDefinition(spec=spec, handler=handler))

    def register_arq_function(self, function: Callable) -> None:
        """Задача arq: попадает в WorkerSettings.functions при импорте воркера."""
        self.arq_functions.append(function)

    def register_cron_job(self, job: Any) -> None:
        """Задача по расписанию arq (`arq.cron(...)`): попадает в WorkerSettings.cron_jobs."""
        self.cron_jobs.append(job)

    def register_install_hook(self, hook: InstallHook) -> None:
        """Хук `hook(context)`, который вызывается после миграций при установке/обновлении."""
        self.on_install = hook

    def to_module(self) -> RegisteredModule:
        """Снимок объявлений для глобального реестра."""
        return RegisteredModule(
            manifest=self.manifest,
            root=self.root,
            panel_router=self.panel_router,
            workspace_router=self.workspace_router,
            public_router=self.public_router,
            scenario_nodes=dict(self.scenario_nodes),
            callback_routes=list(self.callback_routes),
            message_handlers=list(self.message_handlers),
            prompt_hints=list(self.prompt_hints),
            llm_tools=list(self.llm_tools),
            arq_functions=list(self.arq_functions),
            cron_jobs=list(self.cron_jobs),
            on_install=self.on_install,
        )


class ModuleStore:
    """Глобальный реестр загруженных модулей процесса."""

    def __init__(self) -> None:
        self._modules: dict[str, RegisteredModule] = {}

    def add(self, module: RegisteredModule) -> bool:
        """Добавляет модуль; повторная загрузка того же ключа пропускается."""
        if module.key in self._modules:
            logger.debug("Модуль «%s» уже загружен", module.key)
            return False
        self._modules[module.key] = module
        return True

    def replace(self, module: RegisteredModule) -> None:
        self._modules[module.key] = module

    def get(self, key: str) -> RegisteredModule | None:
        return self._modules.get(key)

    def keys(self) -> list[str]:
        return sorted(self._modules)

    def modules(self) -> list[RegisteredModule]:
        return [self._modules[key] for key in self.keys()]

    def scenario_node(self, node_type: str) -> ScenarioNodeDefinition | None:
        for module in self.modules():
            definition = module.scenario_nodes.get(node_type)
            if definition is not None:
                return definition
        return None

    def scenario_node_types(self) -> set[str]:
        types = {MESSAGE_NODE_TYPE}
        for module in self.modules():
            types.update(module.scenario_nodes)
        return types

    def callback_routes(self) -> list[tuple[RegisteredModule, CallbackRoute]]:
        return [(module, route) for module in self.modules() for route in module.callback_routes]

    def message_handlers(self) -> list[tuple[RegisteredModule, TelegramMessageHandler]]:
        return [
            (module, handler) for module in self.modules() for handler in module.message_handlers
        ]

    def llm_tools(self) -> list[tuple[RegisteredModule, LLMToolDefinition]]:
        return [(module, tool) for module in self.modules() for tool in module.llm_tools]

    def arq_functions(self) -> list[Callable]:
        return [function for module in self.modules() for function in module.arq_functions]

    def cron_jobs(self) -> list[Any]:
        return [job for module in self.modules() for job in module.cron_jobs]

    def reset(self) -> None:
        """Сброс реестра: нужен тестам и повторной загрузке из другого каталога."""
        self._modules.clear()


module_store = ModuleStore()


def registered_scenario_node_types() -> set[str]:
    """Типы нод, допустимые в графе сценария: "message" плюс объявления модулей."""
    return module_store.scenario_node_types()


def _tool_name(spec: Any) -> str:
    """Имя функции из спецификации OpenAI-tools; без него инструмент не объявить."""
    function = spec.get("function") if isinstance(spec, dict) else None
    name = function.get("name") if isinstance(function, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise ModuleIncompatibleError("Спецификация инструмента без function.name")
    return name.strip()


def scenario_node_definition(node_type: str) -> ScenarioNodeDefinition | None:
    return module_store.scenario_node(node_type)


def callback_route(data: str) -> tuple[RegisteredModule, CallbackRoute, str] | None:
    """Находит обработчик модуля по данным кнопки и возвращает остаток payload."""
    for module, route in module_store.callback_routes():
        if data.startswith(route.prefix):
            return module, route, data[len(route.prefix) :]
    return None
