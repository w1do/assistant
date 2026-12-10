"""Модуль «Записи»: календарь слотов, предоплата с проверкой чека и бот записи.

Пакет регистрирует в ядре маршруты панели и публичного API, ноду сценария
«booking», кнопки Telegram `mod:booking:...`, приём входящих сообщений (шаги
диалога записи и чеки об оплате), инструменты записи для консультанта, подсказку
для системного промпта и задачи по расписанию.
"""

from arq import cron

from app.core.modules.registry import ModuleRegistry

from . import bot, llm_tools, scheduled
from .models import (  # noqa: F401 - модели обязаны попасть в Base.metadata ядра
    BookingAppointment,
    BookingAppointmentEvent,
    BookingSettings,
    BookingSlot,
)
from .public_routes import router as public_router
from .routes import router as panel_router

# Напоминания и автоосвобождение — каждые 5 минут, истечение оплаты — каждую минуту,
# сетка — раз в сутки ночью.
REMINDER_MINUTES = set(range(0, 60, 5))
EVERY_MINUTE = set(range(60))
GRID_REFILL_HOUR = 3
# Что модель должна знать о записи: всё решает модуль, а не диалог с ассистентом.
PROMPT_HINT = (
    "Запись на время ведёт сам консультант инструментами модуля: посмотри свободные "
    "окна (booking_free_slots), согласуй с клиентом время и удержи его (booking_hold) — "
    "инструмент вернёт сумму предоплаты, реквизиты, получателя и срок оплаты, назови их "
    "целиком и попроси прислать чек. Подтверждение приходит после проверки чека, "
    "администратор в записи не участвует: не обещай согласований, не называй время "
    "забронированным до успешного удержания и не присылай заглушки вместо реквизитов. "
    "Состояние записи клиента показывает booking_status."
)


def register(registry: ModuleRegistry) -> None:
    registry.register_panel_router(panel_router)
    registry.register_public_router(public_router)
    registry.register_scenario_node(
        bot.NODE_TYPE, schema=bot.BookingNodeData, execute=bot.execute_node
    )
    registry.register_telegram_callback("", bot.handle_callback)
    registry.register_telegram_message_handler(bot.handle_message)
    registry.register_prompt_hint(PROMPT_HINT)
    for spec, handler in llm_tools.TOOLS:
        registry.register_llm_tool(spec, handler)
    registry.register_cron_job(cron(scheduled.send_reminders, minute=REMINDER_MINUTES))
    registry.register_cron_job(cron(scheduled.expire_unpaid, minute=EVERY_MINUTE))
    registry.register_cron_job(cron(scheduled.release_finished_slots, minute=REMINDER_MINUTES))
    registry.register_cron_job(cron(scheduled.refill_grid, hour=GRID_REFILL_HOUR, minute=0))
