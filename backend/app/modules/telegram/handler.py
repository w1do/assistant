"""Обработка обновлений Telegram: сообщения, /start, блокировки, эскалация."""

import logging
import time
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import get_cipher
from app.core.errors import (
    AppError,
    InsufficientFundsError,
    LLMNotConfiguredError,
    TelegramError,
)
from app.core.modules import runtime as module_runtime
from app.core.modules.registry import MODULE_CALLBACK_PREFIX
from app.core.queue import JobQueue, safe_enqueue
from app.modules.assistants.models import Assistant
from app.modules.billing import service as billing
from app.modules.billing.notifications import notify_balance_exhausted
from app.modules.chat import repository as chat_repository
from app.modules.chat.escalation import notify_admins
from app.modules.chat.prompts import (
    NEUTRAL_ERROR,
    NEUTRAL_ERROR_UNAVAILABLE,
    NEUTRAL_NO_BALANCE,
    NEUTRAL_NO_LLM,
    NEUTRAL_NO_LLM_UNAVAILABLE,
    build_welcome_message,
)
from app.modules.engagement import repository as engagement_repository
from app.modules.engagement.models import BotUser
from app.modules.leads.delivery import CALLBACK_PREFIX as LEAD_CALLBACK_PREFIX
from app.modules.leads.delivery import CALLBACK_STALE_ANSWER as LEAD_CALLBACK_STALE_ANSWER
from app.modules.orchestrator.dto import build_reply_dto
from app.modules.orchestrator.orchestrator import (
    AssistantOrchestrator,
    OrchestratorDeps,
    reply_from_turn,
    save_reply_history,
)
from app.modules.scenarios import runtime as scenario_runtime
from app.modules.telegram.client import TelegramClientProtocol
from app.modules.telegram.delivery import (
    deliver_reply,
    escalation_reply_text,
    reply_text,
    save_assistant_message,
)
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.workspaces.models import Workspace
from app.shared.cache import Cache
from app.shared.enums import Channel, RequestStatus
from app.shared.time import utcnow
from app.shared.vector.base import VectorStore
from app.workers.jobs import JOB_TAG_BOT_USER

logger = logging.getLogger(__name__)

NOT_TEXT_REPLY = "Пока понимаю только текст — напишите вопрос словами, и я помогу."


class HandlerDeps(Protocol):
    session_factory: Any
    telegram_factory: TelegramClientFactory
    embedder_factory: Any
    chat_client_factory: Any
    vector_store: VectorStore
    external_knowledge_client: Any
    cache: Cache
    job_queue: JobQueue


async def handle_update(deps: HandlerDeps, assistant_id: UUID, update: dict) -> None:
    settings = get_settings()
    cipher = get_cipher()
    async with deps.session_factory() as session:
        assistant = await session.get(Assistant, assistant_id)
        if assistant is None or not assistant.is_active:
            return
        token = cipher.decrypt_or_none(assistant.bot_token_encrypted)
        if not token:
            logger.warning("Webhook: у ассистента %s нет токена", assistant_id)
            return
        workspace = await session.get(Workspace, assistant.workspace_id)
        if workspace is None:
            return
        client = deps.telegram_factory(token)

        if isinstance(update.get("my_chat_member"), dict):
            await _apply_membership(session, assistant, update["my_chat_member"])
            return

        callback = update.get("callback_query")
        if isinstance(callback, dict):
            await _handle_scenario_callback(
                deps, session, assistant, workspace, client, callback, settings
            )
            return

        message = update.get("message")
        if not isinstance(message, dict):
            return
        user_payload = message.get("from")
        if not isinstance(user_payload, dict) or user_payload.get("is_bot"):
            return
        chat_id = message.get("chat", {}).get("id") or user_payload.get("id")
        if not isinstance(chat_id, int):
            return

        bot_user = await _upsert_bot_user(session, assistant, user_payload)
        text = message.get("text")
        await _count_message(session, bot_user)
        await session.commit()

        # Сообщение модуля (текст или контакт) обрабатывается до RAG-пайплайна.
        if await module_runtime.handle_telegram_message(
            session=session,
            assistant=assistant,
            workspace=workspace,
            client=client,
            bot_user=bot_user,
            chat_id=chat_id,
            message=message,
            cache=deps.cache,
            settings=settings,
        ):
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        if not isinstance(text, str):
            await reply_text(session, client, chat_id, bot_user, NOT_TEXT_REPLY)
            await save_assistant_message(session, assistant, bot_user, NOT_TEXT_REPLY)
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        if text.strip().startswith("/start"):
            greeting = build_welcome_message(assistant)
            await reply_text(session, client, chat_id, bot_user, greeting)
            await save_assistant_message(session, assistant, bot_user, greeting)
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        orchestrator = AssistantOrchestrator(
            OrchestratorDeps(
                session=session,
                assistant=assistant,
                workspace=workspace,
                channel=Channel.TELEGRAM,
                external_user_id=str(bot_user.telegram_user_id),
                cache=deps.cache,
                chat_factory=deps.chat_client_factory,
                embedder_factory=deps.embedder_factory,
                vector_store=deps.vector_store,
                settings=settings,
                bot_user_id=bot_user.id,
                chat_id=chat_id,
                telegram_factory=deps.telegram_factory,
                external_knowledge_client=getattr(deps, "external_knowledge_client", None),
            )
        )
        try:
            reply = await orchestrator.answer(
                text,
                on_thinking=lambda: _typing(client, chat_id),
                forwarded=is_forwarded(message),
            )
        except InsufficientFundsError:
            # Баланса нет: LLM не вызываем, пользователю — короткий отказ, владельцу — счёт.
            await reply_text(session, client, chat_id, bot_user, NEUTRAL_NO_BALANCE)
            await save_assistant_message(session, assistant, bot_user, NEUTRAL_NO_BALANCE)
            await notify_balance_exhausted(
                client=client, assistant=assistant, cache=deps.cache, settings=settings
            )
        except LLMNotConfiguredError:
            outcome = await notify_admins(
                client=client,
                assistant=assistant,
                bot_user=bot_user,
                question=text,
                reason="llm_not_configured",
                cache=deps.cache,
                settings=settings,
            )
            answer = escalation_reply_text(
                outcome, notified=NEUTRAL_NO_LLM, unavailable=NEUTRAL_NO_LLM_UNAVAILABLE
            )
            await reply_text(session, client, chat_id, bot_user, answer)
            await save_assistant_message(session, assistant, bot_user, answer, is_escalation=True)
        except AppError:
            logger.warning("Диалог: ошибка пайплайна у ассистента %s", assistant.id, exc_info=True)
            outcome = await notify_admins(
                client=client,
                assistant=assistant,
                bot_user=bot_user,
                question=text,
                reason="pipeline_error",
                cache=deps.cache,
                settings=settings,
            )
            answer = escalation_reply_text(
                outcome, notified=NEUTRAL_ERROR, unavailable=NEUTRAL_ERROR_UNAVAILABLE
            )
            await reply_text(session, client, chat_id, bot_user, answer)
            await save_assistant_message(session, assistant, bot_user, answer, is_escalation=True)
        else:
            await deliver_reply(
                session=session,
                assistant=assistant,
                bot_user=bot_user,
                client=client,
                chat_id=chat_id,
                reply=reply,
                question=text,
                cache=deps.cache,
                settings=settings,
            )
        await _maybe_enqueue_tagging(deps, bot_user, settings)


async def _apply_membership(session: AsyncSession, assistant: Assistant, payload: dict) -> None:
    status = payload.get("new_chat_member", {}).get("status")
    user = payload.get("from") or {}
    telegram_user_id = user.get("id")
    if status not in {"kicked", "left"} or not isinstance(telegram_user_id, int):
        return
    bot_user = await engagement_repository.get_by_telegram_id(
        session, assistant_id=assistant.id, telegram_user_id=telegram_user_id
    )
    if bot_user is None:
        return
    bot_user.is_blocked = True
    await session.commit()


def is_forwarded(message: dict) -> bool:
    """Сообщение переслано: Telegram 7.0 отдаёт `forward_origin`, старые поля — тоже."""
    return any(
        message.get(key)
        for key in (
            "forward_origin",
            "forward_from",
            "forward_from_chat",
            "forward_sender_name",
            "forward_date",
        )
    )


async def _handle_scenario_callback(
    deps: HandlerDeps,
    session: AsyncSession,
    assistant: Assistant,
    workspace: Workspace,
    client: TelegramClientProtocol,
    callback: dict,
    settings: Settings,
) -> None:
    """Кнопка сценария: переход по нажатию, без ответа RAG-пайплайна.

    Оркестратор ведёт сценарий только по тексту сообщения, поэтому нажатие кнопки
    повторяет его учёт вручную: проверка баланса до перехода, RequestLog канала
    telegram и списание цены после успешного ответа.
    """
    user_payload = callback.get("from")
    if not isinstance(user_payload, dict) or user_payload.get("is_bot"):
        return
    if not isinstance(user_payload.get("id"), int):
        return
    message = callback.get("message")
    chat_payload = message.get("chat") if isinstance(message, dict) else None
    chat_id = chat_payload.get("id") if isinstance(chat_payload, dict) else None
    data = callback.get("data")
    if not isinstance(chat_id, int) or not isinstance(data, str):
        return

    bot_user = await _upsert_bot_user(session, assistant, user_payload)
    await session.commit()

    if data.startswith(f"{LEAD_CALLBACK_PREFIX}:"):
        # Заявка информационная и кнопок не несёт: старое нажатие просто гасим.
        callback_id = callback.get("id")
        if isinstance(callback_id, str):
            try:
                await client.answer_callback_query(callback_id, LEAD_CALLBACK_STALE_ANSWER)
            except TelegramError:
                logger.debug("Не удалось погасить устаревшую кнопку заявки %s", callback_id)
        return

    if data.startswith(f"{MODULE_CALLBACK_PREFIX}:"):
        # Кнопка модуля: обработчик модуля сам решает, что показать пользователю.
        await module_runtime.handle_telegram_callback(
            session=session,
            assistant=assistant,
            workspace=workspace,
            client=client,
            bot_user=bot_user,
            chat_id=chat_id,
            data=data,
            cache=deps.cache,
            settings=settings,
            callback_id=callback.get("id"),
            message_id=message.get("message_id") if isinstance(message, dict) else None,
        )
        await _maybe_enqueue_tagging(deps, bot_user, settings)
        return

    quote: billing.PriceQuote | None = None
    if settings.billing_enforced:
        try:
            # Цена считается до исполнения сценария: баланса должно хватать именно на неё.
            quote = await billing.price_quote(session, workspace)
            billing.ensure_funds(workspace, quote.price_minor)
        except InsufficientFundsError:
            # Баланса нет: сценарий не двигаем, пользователю — отказ, владельцу — счёт.
            await reply_text(session, client, chat_id, bot_user, NEUTRAL_NO_BALANCE)
            await save_assistant_message(session, assistant, bot_user, NEUTRAL_NO_BALANCE)
            await notify_balance_exhausted(
                client=client, assistant=assistant, cache=deps.cache, settings=settings
            )
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

    started = time.monotonic()
    context = scenario_runtime.ScenarioContext(
        session=session,
        assistant=assistant,
        workspace=workspace,
        channel=Channel.TELEGRAM,
        external_user_id=str(bot_user.telegram_user_id),
        chat_id=chat_id,
        cache=deps.cache,
        chat_factory=deps.chat_client_factory,
        settings=settings,
        telegram_factory=deps.telegram_factory,
    )
    turn = await scenario_runtime.handle_scenario_callback(context, data)
    callback_id = callback.get("id")
    if isinstance(callback_id, str):
        try:
            await client.answer_callback_query(callback_id)
        except TelegramError:
            logger.debug("Не удалось погасить callback_query %s", callback_id)
    if turn is None:
        return

    log = await chat_repository.create_request_log(
        session,
        workspace_id=workspace.id,
        assistant_id=assistant.id,
        channel=Channel.TELEGRAM,
        external_user_id=str(bot_user.telegram_user_id),
        question=turn.question,
        status=RequestStatus.PENDING,
    )
    conversation = await chat_repository.get_or_create_conversation(
        session,
        assistant_id=assistant.id,
        channel=Channel.TELEGRAM,
        external_user_id=str(bot_user.telegram_user_id),
        bot_user_id=bot_user.id,
    )
    reply = reply_from_turn(
        turn,
        conversation.id,
        channel=Channel.TELEGRAM,
        external_user_id=str(bot_user.telegram_user_id),
    )
    await save_reply_history(session, reply)
    charge = billing.Charge.free()
    if settings.billing_enforced:
        try:
            charge = await billing.charge_request(
                session, workspace, request_log_id=log.id, quote=quote
            )
        except InsufficientFundsError as exc:
            # Баланс израсходовал параллельный запрос: журнал закрывается отказом,
            # пользователю уходит отказ, повтор задачи arq не нужен.
            await chat_repository.mark_request_failed(
                session, log, error_code=exc.code, error_message=exc.message, started=started
            )
            await reply_text(session, client, chat_id, bot_user, NEUTRAL_NO_BALANCE)
            await save_assistant_message(session, assistant, bot_user, NEUTRAL_NO_BALANCE)
            await notify_balance_exhausted(
                client=client, assistant=assistant, cache=deps.cache, settings=settings
            )
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return
    dto = build_reply_dto(reply)
    log.status = RequestStatus.SUCCEEDED
    log.answer = dto.text
    log.response_payload = dto.model_dump(mode="json")
    log.scenario_id = reply.scenario_id
    log.node_id = dto.node_id
    log.is_fallback = reply.fallback
    log.duration_ms = int((time.monotonic() - started) * 1000)
    log.base_price_minor = charge.base_price_minor
    log.price_minor = charge.price_minor
    log.charged_minor = charge.charged_minor
    await session.commit()
    await deliver_reply(
        session=session,
        assistant=assistant,
        bot_user=bot_user,
        client=client,
        chat_id=chat_id,
        reply=reply,
        question=turn.question,
        cache=deps.cache,
        settings=settings,
    )
    await _maybe_enqueue_tagging(deps, bot_user, settings)


async def _upsert_bot_user(session: AsyncSession, assistant: Assistant, payload: dict) -> BotUser:
    telegram_user_id = int(payload["id"])
    bot_user = await engagement_repository.get_by_telegram_id(
        session, assistant_id=assistant.id, telegram_user_id=telegram_user_id
    )
    fields = {
        "username": payload.get("username"),
        "first_name": payload.get("first_name"),
        "last_name": payload.get("last_name"),
        "language_code": payload.get("language_code"),
    }
    if bot_user is None:
        return await engagement_repository.create_bot_user(
            session,
            assistant_id=assistant.id,
            telegram_user_id=telegram_user_id,
            **fields,
        )
    for key, value in fields.items():
        setattr(bot_user, key, value)
    return bot_user


async def _count_message(session: AsyncSession, bot_user: BotUser) -> None:
    bot_user.messages_count = (bot_user.messages_count or 0) + 1
    bot_user.last_message_at = utcnow()


async def _typing(client: TelegramClientProtocol, chat_id: int) -> None:
    try:
        await client.send_chat_action(chat_id, "typing")
    except TelegramError:
        logger.debug("Не удалось отправить typing в чат %s", chat_id)


async def _maybe_enqueue_tagging(deps: HandlerDeps, bot_user: BotUser, settings: Settings) -> None:
    every = settings.tagging_every_messages
    if every <= 0 or (bot_user.messages_count or 0) % every != 0:
        return
    allowed = await deps.cache.set_if_absent(
        f"tagging:{bot_user.id}",
        "1",
        settings.tagging_cooldown_seconds,
    )
    if not allowed:
        return
    await safe_enqueue(deps.job_queue, JOB_TAG_BOT_USER, str(bot_user.id))
