"""Детект запроса живого человека и уведомление администраторов бота."""

import logging
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.engagement.models import BotUser
from app.modules.telegram.client import TelegramClientProtocol
from app.shared.cache import Cache

logger = logging.getLogger(__name__)

HUMAN_REQUEST_MARKERS = (
    "оператор",
    "живой человек",
    "живого человека",
    "живому человеку",
    "менеджер",
    "позовите человека",
    "позови человека",
    "свяжите с человеком",
    "соедините с человеком",
    # Английское «human» ловится только в просьбе о человеке: иначе слово в
    # произвольном английском тексте даёт ложную эскалацию администратору.
    "talk to a human",
    "speak to a human",
    "talk to a person",
    "speak to a person",
    "talk to someone",
    "real human",
    "live human",
    "human being",
    # Английское «operator» — тоже только в просьбе, а не словом в любом тексте.
    "talk to an operator",
    "speak to an operator",
    "live operator",
    "human operator",
    "real person",
)

# Сбой инструментов модуля: администратор получает карточку, клиент — честный текст.
TOOL_FAILURE_REASON = "tool_failure"

REASON_LABELS = {
    "human_request": "пользователь просит живого человека",
    "llm_not_configured": "LLM не настроен",
    "pipeline_error": "техническая ошибка обработки",
    "scenario_handoff": "сценарий передал диалог оператору",
    TOOL_FAILURE_REASON: "инструмент модуля отказал дважды подряд",
}


@dataclass
class EscalationOutcome:
    delivered: list[int] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str | None = None


def requests_human(text: str) -> bool:
    normalized = text.strip().lower()
    return any(marker in normalized for marker in HUMAN_REQUEST_MARKERS)


def display_user(bot_user: BotUser | None) -> str:
    if bot_user is None:
        return "пользователь"
    name = " ".join(part for part in (bot_user.first_name, bot_user.last_name) if part).strip()
    parts = [name or "пользователь"]
    if bot_user.username:
        parts.append(f"@{bot_user.username}")
    else:
        parts.append(f"tg://user?id={bot_user.telegram_user_id}")
    return " · ".join(parts)


def build_admin_notification(
    *, assistant: Assistant, bot_user: BotUser | None, question: str, reason: str
) -> str:
    reason_label = REASON_LABELS.get(reason, reason)
    return (
        "🔔 Требуется внимание администратора\n"
        f"Ассистент: {assistant.name}\n"
        f"Пользователь: {display_user(bot_user)}\n"
        f"Причина: {reason_label}\n"
        f"Вопрос: {question.strip()[:1500]}"
    )


def escalation_key(assistant: Assistant, bot_user: BotUser | None) -> str:
    user_key = bot_user.telegram_user_id if bot_user else "unknown"
    return f"escalation:{assistant.id}:{user_key}"


async def notify_admins(
    *,
    client: TelegramClientProtocol,
    assistant: Assistant,
    bot_user: BotUser | None,
    question: str,
    reason: str,
    cache: Cache | None,
    settings: Settings,
) -> EscalationOutcome:
    """Уведомляет всех admin_ids; сбой одного не мешает остальным."""
    outcome = EscalationOutcome()
    if not assistant.admin_ids:
        logger.warning("Эскалация: у ассистента %s не заданы admin_ids", assistant.id)
        outcome.skipped = True
        outcome.skip_reason = "no_admins"
        return outcome

    if cache is not None:
        allowed = await cache.set_if_absent(
            escalation_key(assistant, bot_user),
            "1",
            settings.escalation_cooldown_seconds,
        )
        if not allowed:
            logger.info(
                "Эскалация ассистента %s: уведомление пропущено, кулдаун %d с ещё действует",
                assistant.id,
                settings.escalation_cooldown_seconds,
            )
            outcome.skipped = True
            outcome.skip_reason = "cooldown"
            return outcome

    text = build_admin_notification(
        assistant=assistant, bot_user=bot_user, question=question, reason=reason
    )
    for admin_id in assistant.admin_ids:
        try:
            await client.send_message(admin_id, text)
        except TelegramError as exc:
            logger.warning(
                "Эскалация ассистента %s: администратор %s не получил уведомление: %s",
                assistant.id,
                admin_id,
                exc.message,
            )
            outcome.failed.append({"chat_id": admin_id, "error": exc.message})
        else:
            outcome.delivered.append(admin_id)
    if outcome.delivered:
        logger.info(
            "Эскалация ассистента %s: уведомление доставлено администраторам %s",
            assistant.id,
            outcome.delivered,
        )
    return outcome
