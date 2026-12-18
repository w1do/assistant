"""Создание заявки: дедуп повторов, сохранение и доставка карточки администраторам."""

import json
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistants.models import Assistant
from app.modules.leads import repository
from app.modules.leads.delivery import deliver_lead
from app.modules.leads.models import Lead
from app.modules.telegram.deps import TelegramClientFactory
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)

# Окно повтора: одинаковое обращение в нём — та же заявка, второй раз админам не шлём.
DEDUP_WINDOW_MINUTES = 10
MAX_TEXT_LENGTH = 255
MAX_COMMENT_LENGTH = 4000
# Ключи собранных полей сценария, которые раскладываются по колонкам заявки; остальные
# поля остаются в `details` и показываются в карточке отдельной строкой.
CONTACT_KEYS = ("contact", "phone", "tel", "email", "телефон", "контакт", "почта")
NAME_KEYS = ("name", "client_name", "имя", "фио")
SERVICE_KEYS = ("service", "услуга")
TIME_KEYS = ("time", "preferred_time", "date", "время", "дата")
DELIVERED_STATUSES = (LeadDeliveryStatus.DELIVERED, LeadDeliveryStatus.PARTIAL)


@dataclass(frozen=True)
class LeadCommand:
    """Что известно о заявке на момент обращения клиента."""

    source: LeadSource
    channel: Channel
    external_user_id: str = ""
    client_name: str | None = None
    contact: str | None = None
    service: str | None = None
    preferred_time: str | None = None
    comment: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    conversation_id: UUID | None = None
    bot_user_id: UUID | None = None
    # Панельный тест-чат создаёт заявку, но не тревожит администраторов.
    deliver: bool = True


@dataclass(frozen=True)
class LeadOutcome:
    """Итог создания: заявка и признак, что это новый повтор (не дубль)."""

    lead: Lead
    created: bool


@dataclass(frozen=True)
class LeadFields:
    """Поля заявки, разложенные по колонкам."""

    client_name: str | None = None
    contact: str | None = None
    service: str | None = None
    preferred_time: str | None = None
    comment: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def lead_fields_from_arguments(arguments: dict[str, Any]) -> LeadFields | None:
    """Разбор аргументов инструмента `create_lead`; `None` — данных не хватает.

    Минимум для заявки — услуга и хотя бы один способ связи: контакт или удобное время.
    """
    if not isinstance(arguments, dict):
        return None
    service = _text(arguments.get("service"))
    contact = _text(arguments.get("contact"))
    preferred_time = _text(arguments.get("preferred_time"))
    if not service or not (contact or preferred_time):
        return None
    details = arguments.get("details")
    return LeadFields(
        client_name=_text(arguments.get("client_name")),
        contact=contact,
        service=service,
        preferred_time=preferred_time,
        comment=_text(arguments.get("comment"), limit=MAX_COMMENT_LENGTH),
        details=dict(details) if isinstance(details, dict) else {},
    )


def lead_fields_from_collected(collected: dict[str, str]) -> LeadFields:
    """Собранные поля сценария: известные ключи — по колонкам, остальные — в `details`."""
    fields = LeadFields(details=dict(collected))
    for key, value in collected.items():
        text = _text(value)
        if text is None:
            continue
        lowered = key.strip().lower()
        if fields.contact is None and _matches(lowered, CONTACT_KEYS):
            fields = _replace(fields, contact=text)
        elif fields.client_name is None and _matches(lowered, NAME_KEYS):
            fields = _replace(fields, client_name=text)
        elif fields.service is None and _matches(lowered, SERVICE_KEYS):
            fields = _replace(fields, service=text)
        elif fields.preferred_time is None and _matches(lowered, TIME_KEYS):
            fields = _replace(fields, preferred_time=text)
    return fields


class CreateLeadAction:
    """Сохраняет заявку и отправляет карточку каждому администратору ассистента.

    Кулдаун эскалации здесь не применяется: заявка — не повтор уведомления, а данные
    клиента. От повторов защищает дедуп одинакового обращения за 10 минут.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        factory: TelegramClientFactory | None = None,
    ) -> None:
        self._session = session
        self._factory = factory

    async def handle(self, *, assistant: Assistant, command: LeadCommand) -> LeadOutcome:
        duplicate = await self._duplicate(assistant, command)
        if duplicate is not None:
            logger.info(
                "Заявка %s: повтор обращения за %d минут, второй карточки нет",
                duplicate.id,
                DEDUP_WINDOW_MINUTES,
            )
            if command.deliver and duplicate.delivery_status not in DELIVERED_STATUSES:
                # Прошлая доставка не удалась — повторяем её на той же заявке.
                async with UnitOfWork(self._session):
                    await deliver_lead(duplicate, assistant=assistant, factory=self._factory)
            return LeadOutcome(lead=duplicate, created=False)

        lead = Lead(
            workspace_id=assistant.workspace_id,
            assistant_id=assistant.id,
            bot_user_id=command.bot_user_id,
            conversation_id=command.conversation_id,
            channel=command.channel,
            external_user_id=command.external_user_id or "",
            source=command.source,
            client_name=command.client_name,
            contact=command.contact,
            service=command.service,
            preferred_time=command.preferred_time,
            comment=command.comment,
            details=dict(command.details),
        )
        # Заявка сохраняется до отправки: сбой Telegram не должен её терять.
        async with UnitOfWork(self._session):
            repository.add_lead(self._session, lead)
        if command.deliver:
            async with UnitOfWork(self._session):
                await deliver_lead(lead, assistant=assistant, factory=self._factory)
        return LeadOutcome(lead=lead, created=True)

    async def _duplicate(self, assistant: Assistant, command: LeadCommand) -> Lead | None:
        """Та же пара ассистент + пользователь с тем же содержимым за последние 10 минут."""
        if not command.external_user_id:
            return None
        since = utcnow() - timedelta(minutes=DEDUP_WINDOW_MINUTES)
        candidates = await repository.leads_since(
            self._session,
            assistant_id=assistant.id,
            external_user_id=command.external_user_id,
            since=since,
        )
        fingerprint = _fingerprint(
            client_name=command.client_name,
            contact=command.contact,
            service=command.service,
            preferred_time=command.preferred_time,
            comment=command.comment,
            details=command.details,
        )
        for lead in candidates:
            if (
                _fingerprint(
                    client_name=lead.client_name,
                    contact=lead.contact,
                    service=lead.service,
                    preferred_time=lead.preferred_time,
                    comment=lead.comment,
                    details=lead.details,
                )
                == fingerprint
            ):
                return lead
        return None


def _fingerprint(
    *,
    client_name: str | None,
    contact: str | None,
    service: str | None,
    preferred_time: str | None,
    comment: str | None,
    details: dict | None,
) -> str:
    """Нормализованное содержимое заявки: регистр, пробелы и порядок полей не важны."""
    payload = {
        "client_name": _norm(client_name),
        "contact": _norm(contact),
        "service": _norm(service),
        "preferred_time": _norm(preferred_time),
        "comment": _norm(comment),
        "details": {
            str(key): _norm(value)
            for key, value in sorted((details or {}).items(), key=lambda item: str(item[0]))
        },
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _norm(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _text(value: Any, *, limit: int = MAX_TEXT_LENGTH) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split()).strip()
    return text[:limit] or None


def _matches(key: str, candidates: tuple[str, ...]) -> bool:
    return any(candidate in key for candidate in candidates)


def _replace(fields: LeadFields, **changes: Any) -> LeadFields:
    values: dict[str, Any] = {
        "client_name": fields.client_name,
        "contact": fields.contact,
        "service": fields.service,
        "preferred_time": fields.preferred_time,
        "comment": fields.comment,
        "details": fields.details,
    }
    values.update(changes)
    return LeadFields(**values)
