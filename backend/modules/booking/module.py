"""Модуль «Записи»: календарь слотов, заявки с подтверждением и бот записи.

Пакет регистрирует в ядре маршруты панели и публичного API, ноду сценария
«booking», кнопки Telegram `mod:booking:...`, приём входящих сообщений (шаги
диалога записи) и три задачи по расписанию.
"""

from arq import cron

from app.core.modules.registry import ModuleRegistry

from . import bot, scheduled
from .models import (  # noqa: F401 - модели обязаны попасть в Base.metadata ядра
    BookingAppointment,
    BookingAppointmentEvent,
    BookingSettings,
    BookingSlot,
)
from .public_routes import router as public_router
from .routes import router as panel_router

# Напоминания и автоосвобождение — каждые 5 минут, сетка — раз в сутки ночью.
REMINDER_MINUTES = set(range(0, 60, 5))
GRID_REFILL_HOUR = 3


def register(registry: ModuleRegistry) -> None:
    registry.register_panel_router(panel_router)
    registry.register_public_router(public_router)
    registry.register_scenario_node(
        bot.NODE_TYPE, schema=bot.BookingNodeData, execute=bot.execute_node
    )
    registry.register_telegram_callback("", bot.handle_callback)
    registry.register_telegram_message_handler(bot.handle_message)
    registry.register_cron_job(cron(scheduled.send_reminders, minute=REMINDER_MINUTES))
    registry.register_cron_job(cron(scheduled.release_finished_slots, minute=REMINDER_MINUTES))
    registry.register_cron_job(cron(scheduled.refill_grid, hour=GRID_REFILL_HOUR, minute=0))
