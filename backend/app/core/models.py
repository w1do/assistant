"""Регистрация всех моделей в Base.metadata для частично поднятых процессов.

Воркер arq импортирует только те модули, которые нужны его задачам, поэтому модели
подключаются явно: SQLAlchemy резолвит внешние ключи по Base.metadata, и без таблицы
из неподключённого модуля flush падает с NoReferencedTableError (так зависала рассылка
на broadcasts.created_by_id → users.id).
"""

from app.core.modules.models import AssistantModule, InstalledModule
from app.modules.assistants.models import Assistant
from app.modules.audit.models import AuditLog
from app.modules.auth.models import EmailConfirmationToken, RefreshToken
from app.modules.billing.models import (
    BalanceTransaction,
    BillingSetting,
    PromoCode,
    PromoRedemption,
)
from app.modules.chat.models import Conversation, GuardEvent, Message, RequestLog
from app.modules.engagement.models import BotUser, Broadcast, BroadcastRecipient
from app.modules.knowledge.models import Document
from app.modules.leads.models import Lead
from app.modules.public_api.models import ApiKey
from app.modules.scenarios.models import (
    IntentLog,
    Scenario,
    ScenarioActivation,
    ScenarioDialogState,
    ScenarioVersion,
)
from app.modules.telegram.models import ProcessedUpdate
from app.modules.users.models import User
from app.modules.workspaces.models import Invite, Membership, Workspace

__all__ = [
    "ApiKey",
    "Assistant",
    "AssistantModule",
    "AuditLog",
    "BalanceTransaction",
    "BillingSetting",
    "BotUser",
    "Broadcast",
    "BroadcastRecipient",
    "Conversation",
    "Document",
    "EmailConfirmationToken",
    "GuardEvent",
    "InstalledModule",
    "IntentLog",
    "Invite",
    "Lead",
    "Membership",
    "Message",
    "ProcessedUpdate",
    "PromoCode",
    "PromoRedemption",
    "RefreshToken",
    "RequestLog",
    "Scenario",
    "ScenarioActivation",
    "ScenarioDialogState",
    "ScenarioVersion",
    "User",
    "Workspace",
]
