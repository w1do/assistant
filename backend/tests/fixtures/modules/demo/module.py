"""Демо-модуль каркаса: маршрут панели, нода сценария и кнопка Telegram."""

import asyncio

from pydantic import BaseModel, ConfigDict

from app.core.modules.registry import ModuleRegistry, NodeExecution

from .models import DemoItem  # noqa: F401 - модель обязана попасть в Base.metadata ядра
from .routes import router as panel_router

NODE_TYPE = "demo"
# Подсказка для системного промпта: ядро добавляет её, пока модуль включён.
PROMPT_HINT = "Демо-модуль: записи принимаются только через раздел «Записи»."
TOOL_NAME = "demo_offer"
TOOL_REPLY = "Демо: свободное время — завтра в 10:00."
CALLBACKS: list[str] = []
MESSAGES: list[dict] = []
TOOL_CALLS: list[dict] = []
INSTALLED_VERSIONS: list[str] = []

# Инструмент модели в формате OpenAI-tools: описание и аргументы — на русском.
TOOL_SPEC: dict = {
    "type": "function",
    "function": {
        "name": TOOL_NAME,
        "description": "Показывает свободное время демо-модуля.",
        "parameters": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "День, который спрашивает клиент"},
                "fail": {"type": "boolean", "description": "Смоделировать сбой инструмента"},
                "slow": {"type": "boolean", "description": "Смоделировать таймаут инструмента"},
            },
        },
    },
}


class DemoNodeData(BaseModel):
    """Данные ноды «demo»: текст и название записи."""

    model_config = ConfigDict(extra="forbid")

    text: str = "Нода демо-модуля"
    title: str = "Запись"


async def execute_node(context, node) -> NodeExecution:
    """Хук ноды: данные уже проверены схемой при разборе графа."""
    return NodeExecution(text=str(node.data.get("text", "Нода демо-модуля")))


async def handle_callback(context, payload: str) -> bool:
    """Кнопка "mod:demo:ping:<payload>": отвечаем в чат и запоминаем вызов."""
    CALLBACKS.append(payload)
    await context.client.send_message(context.chat_id, f"demo:{payload}")
    return True


async def handle_message(context, message: dict) -> bool:
    """Входящее сообщение модуля: контакт или текст «demo» забираем себе."""
    MESSAGES.append(message)
    if isinstance(message.get("contact"), dict):
        await context.client.send_message(context.chat_id, "demo:contact")
        return True
    if str(message.get("text") or "").strip().lower() != "demo":
        return False
    await context.client.send_message(context.chat_id, "demo:message")
    return True


async def on_install(context) -> None:
    """Хук установки: вызывается после миграций модуля."""
    INSTALLED_VERSIONS.append(context.version)


async def offer_time(context, arguments: dict) -> dict:
    """Инструмент модуля: запоминает контекст вызова и отдаёт время и фразу клиенту."""
    TOOL_CALLS.append(
        {
            "arguments": dict(arguments),
            "channel": str(context.channel),
            "external_user_id": context.external_user_id,
        }
    )
    if arguments.get("fail"):
        raise RuntimeError("демо-сбой инструмента")
    if arguments.get("slow"):
        await asyncio.sleep(1)
    return {"reply": TOOL_REPLY, "offer_id": "offer-42"}


def register(registry: ModuleRegistry) -> None:
    registry.register_panel_router(panel_router)
    registry.register_scenario_node(NODE_TYPE, schema=DemoNodeData, execute=execute_node)
    registry.register_telegram_callback("ping", handle_callback)
    registry.register_telegram_message_handler(handle_message)
    registry.register_prompt_hint(PROMPT_HINT)
    registry.register_llm_tool(TOOL_SPEC, offer_time)
    registry.register_install_hook(on_install)
