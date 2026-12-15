"""Единый ответ ассистента: части для канала и DTO для публичного API."""

import re
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import Field

from app.modules.chat.pipeline import ChatSource
from app.modules.scenarios.engine import NodeActionKind
from app.shared.enums import Channel, LeadDeliveryStatus
from app.shared.schemas import APIModel

_LINK_RE = re.compile(r"""https?://[^\s<>"')]+""")
LINK_TRAILING = ".,;:!?"


class ReplyButtonDTO(APIModel):
    id: str
    label: str


class ReplyLinkDTO(APIModel):
    url: str


class ReplyActionDTO(APIModel):
    """Действие сценария: передать оператору или собрать контакт/заявку."""

    kind: NodeActionKind
    node_id: str | None = None


class ReplySourceDTO(APIModel):
    filename: str
    page: int | None = None
    score: float
    origin: str = "local"


class AssistantReplyDTO(APIModel):
    """Ответ ассистента в терминах API: текст, кнопки, ссылки и действия сценария."""

    text: str
    buttons: list[ReplyButtonDTO] = Field(default_factory=list)
    links: list[ReplyLinkDTO] = Field(default_factory=list)
    actions: list[ReplyActionDTO] = Field(default_factory=list)
    scenario_id: UUID | None = None
    node_id: str | None = None
    sources: list[ReplySourceDTO] = Field(default_factory=list)
    fallback: bool = False
    # Заявка, созданная моделью или сценарием в этом ходе, и итог её доставки админам.
    lead_id: UUID | None = None
    lead_delivery_status: LeadDeliveryStatus | None = None


@dataclass(frozen=True)
class ReplyButton:
    id: str
    label: str


@dataclass(frozen=True)
class ReplyPart:
    """Одно сообщение ответа: текст ноды и её кнопки.

    `buttons` маркируются префиксом сценария, у `direct_buttons` данные кнопки
    готовы заранее — их объявил модуль.
    """

    text: str
    node_id: str | None = None
    buttons: tuple[ReplyButton, ...] = ()
    direct_buttons: tuple[ReplyButton, ...] = ()
    action: NodeActionKind = NodeActionKind.NONE


@dataclass(frozen=True)
class AssistantReply:
    """Результат одного хода диалога, одинаковый для всех каналов."""

    conversation_id: UUID
    channel: Channel
    external_user_id: str
    parts: tuple[ReplyPart, ...]
    scenario_id: UUID | None = None
    awaiting_node_id: str | None = None
    sources: tuple[ChatSource, ...] = ()
    fallback: bool = False
    escalated: bool = False
    escalation_reason: str | None = None
    handoff: bool = False
    collected: dict[str, str] = field(default_factory=dict)
    lead_id: UUID | None = None
    lead_delivery_status: LeadDeliveryStatus | None = None
    request_log_id: UUID | None = None
    tool_context: tuple[dict, ...] = ()


def build_reply_dto(reply: AssistantReply) -> AssistantReplyDTO:
    """Сериализация ответа для API: кнопки актуальны только у ноды, ждущей ввода."""
    parts = list(reply.parts)
    text = "\n\n".join(part.text for part in parts if part.text.strip())
    active = next(
        (
            part
            for part in parts
            if part.node_id is not None and part.node_id == reply.awaiting_node_id
        ),
        None,
    )
    active_direct = next(
        (part for part in parts if part.node_id is not None and part.direct_buttons),
        None,
    )
    actions = [
        ReplyActionDTO(kind=part.action, node_id=part.node_id)
        for part in parts
        if part.action != NodeActionKind.NONE
    ]
    if reply.handoff and not any(action.kind == NodeActionKind.HANDOFF for action in actions):
        actions.append(ReplyActionDTO(kind=NodeActionKind.HANDOFF))
    return AssistantReplyDTO(
        text=text,
        buttons=[
            ReplyButtonDTO(id=button.id, label=button.label)
            for button in (
                list(active.buttons if active else ())
                + list(active_direct.direct_buttons if active_direct else ())
            )
        ],
        links=[ReplyLinkDTO(url=url) for url in _links(text)],
        actions=actions,
        scenario_id=reply.scenario_id,
        node_id=reply.awaiting_node_id or (parts[-1].node_id if parts else None),
        sources=[
            ReplySourceDTO(
                filename=source.filename,
                page=source.page,
                score=source.score,
                origin=source.origin,
            )
            for source in reply.sources
        ],
        fallback=reply.fallback,
        lead_id=reply.lead_id,
        lead_delivery_status=reply.lead_delivery_status,
    )


def _links(text: str) -> list[str]:
    found: list[str] = []
    for match in _LINK_RE.findall(text):
        url = match.rstrip(LINK_TRAILING)
        if url not in found:
            found.append(url)
    return found
