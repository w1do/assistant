"""Доменные перечисления."""

from enum import StrEnum


class Role(StrEnum):
    """Роль в Workspace; `SUPER_ADMIN` — платформенный флаг пользователя."""

    SUPER_ADMIN = "super_admin"
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"


class AssistantTone(StrEnum):
    FRIENDLY = "friendly"
    FORMAL = "formal"
    NEUTRAL = "neutral"
    PLAYFUL = "playful"


class AssistantLanguage(StrEnum):
    RU = "ru"
    EN = "en"
    AUTO = "auto"


class WebhookStatus(StrEnum):
    NONE = "none"
    OK = "ok"
    ERROR = "error"


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ScenarioStatus(StrEnum):
    """Статус сценария ответов: черновик не участвует в маршрутизации."""

    DRAFT = "draft"
    PUBLISHED = "published"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class Channel(StrEnum):
    """Канал, через который пользователь общается с ассистентом."""

    TELEGRAM = "telegram"
    API = "api"
    AVITO = "avito"
    MAX = "max"


class ModuleSource(StrEnum):
    """Откуда взят пакет модуля: локальный каталог или закрытый GitLab."""

    LOCAL = "local"
    GITLAB = "gitlab"


class ModuleStatus(StrEnum):
    """Статус установки модуля на проект."""

    INSTALLING = "installing"
    INSTALLED = "installed"
    FAILED = "failed"
    UNINSTALLED = "uninstalled"


class LeadSource(StrEnum):
    """Откуда пришла заявка: свободный диалог с моделью или сценарий ответов."""

    CHAT = "chat"
    SCENARIO = "scenario"


class LeadStatus(StrEnum):
    """Решение администратора по заявке; `new` — ещё никто не решал."""

    NEW = "new"
    CONFIRMED = "confirmed"
    DECLINED = "declined"


class LeadDeliveryStatus(StrEnum):
    """Итог доставки карточки заявки администраторам бота."""

    # Заявка сохранена, карточка ещё не отправлялась.
    PENDING = "pending"
    DELIVERED = "delivered"
    # Часть администраторов карточку не получила.
    PARTIAL = "partial"
    FAILED = "failed"
    # У ассистента не заданы администраторы.
    NO_ADMINS = "no_admins"


class RequestStatus(StrEnum):
    """Статус обработки запроса к ассистенту и асинхронной задачи по task_id."""

    PENDING = "pending"
    # Задача захвачена воркером: повторная доставка того же задания работу не начинает.
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class BalanceTransactionKind(StrEnum):
    """Движение по балансу аккаунта."""

    TOPUP = "topup"
    BONUS = "bonus"
    CHARGE = "charge"


class PromoCodeKind(StrEnum):
    """Тип промокода: бонус к пополнению или скидка на стоимость запроса."""

    BONUS = "bonus"
    DISCOUNT = "discount"


class BroadcastStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    SENDING = "sending"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BroadcastRecipientStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BLOCKED = "blocked"


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Значения enum для хранения в БД (SQLAlchemy Enum по умолчанию пишет имена)."""
    return [member.value for member in enum_cls]


role_values = enum_values
