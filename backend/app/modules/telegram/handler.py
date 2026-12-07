"""Обработка обновлений Telegram: сообщения, /start, блокировки, эскалация."""

import logging
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import get_cipher
from app.core.errors import AppError, LLMNotConfiguredError, TelegramError
from app.core.queue import JobQueue, safe_enqueue
from app.modules.assistants.models import Assistant
from app.modules.chat import repository as chat_repository
from app.modules.chat.escalation import EscalationOutcome, notify_admins
from app.modules.chat.pipeline import ChatPipeline
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPEAT_REPLY,
    HUMAN_TRANSFER_UNAVAILABLE,
    NEUTRAL_ERROR,
    NEUTRAL_ERROR_UNAVAILABLE,
    NEUTRAL_NO_LLM,
    NEUTRAL_NO_LLM_UNAVAILABLE,
    build_welcome_message,
)
from app.modules.engagement import repository as engagement_repository
from app.modules.engagement.models import BotUser
from app.modules.scenarios.runtime import (
    ScenarioDeps,
    handle_scenario_callback,
    handle_scenario_message,
)
from app.modules.telegram.client import TelegramClient
from app.modules.workspaces.models import Workspace
from app.shared.cache import Cache
from app.shared.enums import MessageRole
from app.shared.time import utcnow
from app.shared.vector.base import VectorStore
from app.workers.jobs import JOB_TAG_BOT_USER

logger = logging.getLogger(__name__)

NOT_TEXT_REPLY = "Пока понимаю только текст — напишите вопрос словами, и я помогу."


def _escalation_reply(
    outcome: EscalationOutcome,
    *,
    notified: str,
    unavailable: str,
    already: str | None = None,
) -> str:
    """Текст пользователю по факту доставки: не обещаем передачу, которой не было."""
    if outcome.delivered:
        return notified
    if outcome.skip_reason == "cooldown":
        return already or notified
    logger.warning(
        "Эскалация: администратор не получил уведомление (%s), сообщаем о недоступности",
        outcome.skip_reason or "все отправки упали",
    )
    return unavailable


class HandlerDeps(Protocol):
    session_factory: Any
    telegram_factory: Any
    embedder_factory: Any
    chat_client_factory: Any
    vector_store: VectorStore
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

        if not isinstance(text, str):
            await _reply(session, client, chat_id, bot_user, NOT_TEXT_REPLY)
            await _save_assistant_message(session, assistant, bot_user, NOT_TEXT_REPLY, settings)
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        if text.strip().startswith("/start"):
            greeting = build_welcome_message(assistant)
            await _reply(session, client, chat_id, bot_user, greeting)
            await _save_assistant_message(session, assistant, bot_user, greeting, settings)
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        conversation = await chat_repository.get_or_create_conversation(
            session, assistant_id=assistant.id, bot_user_id=bot_user.id
        )
        history = await chat_repository.history_dicts(
            session, conversation.id, settings.history_limit
        )
        await chat_repository.create_message(
            session,
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content=text,
        )
        await session.commit()

        # Сначала сценарии: активный диалог или классификатор интентов. Если сценарий
        # не сработал, ниже сообщение обрабатывает RAG-пайплайн как прежде.
        if await handle_scenario_message(
            ScenarioDeps(
                session=session,
                assistant=assistant,
                workspace=workspace,
                bot_user=bot_user,
                chat_id=chat_id,
                client=client,
                cache=deps.cache,
                chat_factory=deps.chat_client_factory,
                settings=settings,
            ),
            text,
        ):
            await _maybe_enqueue_tagging(deps, bot_user, settings)
            return

        await _typing(client, chat_id)
        pipeline = ChatPipeline(
            settings=settings,
            embedder_factory=deps.embedder_factory,
            chat_factory=deps.chat_client_factory,
            vector_store=deps.vector_store,
        )
        try:
            result = await pipeline.answer(
                assistant=assistant,
                workspace=workspace,
                question=text,
                history=history,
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
            answer = _escalation_reply(
                outcome, notified=NEUTRAL_NO_LLM, unavailable=NEUTRAL_NO_LLM_UNAVAILABLE
            )
            await _reply(session, client, chat_id, bot_user, answer)
            await _save_assistant_message(
                session, assistant, bot_user, answer, settings, is_escalation=True
            )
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
            answer = _escalation_reply(
                outcome, notified=NEUTRAL_ERROR, unavailable=NEUTRAL_ERROR_UNAVAILABLE
            )
            await _reply(session, client, chat_id, bot_user, answer)
            await _save_assistant_message(
                session, assistant, bot_user, answer, settings, is_escalation=True
            )
        else:
            answer = result.answer
            if result.escalated:
                outcome = await notify_admins(
                    client=client,
                    assistant=assistant,
                    bot_user=bot_user,
                    question=text,
                    reason=result.escalation_reason or "human_request",
                    cache=deps.cache,
                    settings=settings,
                )
                answer = _escalation_reply(
                    outcome,
                    notified=result.answer,
                    already=HUMAN_TRANSFER_REPEAT_REPLY,
                    unavailable=HUMAN_TRANSFER_UNAVAILABLE,
                )
            await _reply(session, client, chat_id, bot_user, answer)
            await _save_assistant_message(
                session,
                assistant,
                bot_user,
                answer,
                settings,
                sources=[
                    {"filename": source.filename, "page": source.page, "score": source.score}
                    for source in result.sources
                ],
                is_fallback=result.fallback,
                is_escalation=result.escalated,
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


async def _handle_scenario_callback(
    deps: HandlerDeps,
    session: AsyncSession,
    assistant: Assistant,
    workspace: Workspace,
    client: TelegramClient,
    callback: dict,
    settings: Settings,
) -> None:
    """Кнопка сценария: переход по нажатию, без ответа RAG-пайплайна."""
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
    handled = await handle_scenario_callback(
        ScenarioDeps(
            session=session,
            assistant=assistant,
            workspace=workspace,
            bot_user=bot_user,
            chat_id=chat_id,
            client=client,
            cache=deps.cache,
            chat_factory=deps.chat_client_factory,
            settings=settings,
        ),
        data,
    )
    callback_id = callback.get("id")
    if isinstance(callback_id, str):
        try:
            await client.answer_callback_query(callback_id)
        except TelegramError:
            logger.debug("Не удалось погасить callback_query %s", callback_id)
    if handled:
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


async def _typing(client: TelegramClient, chat_id: int) -> None:
    try:
        await client.send_chat_action(chat_id, "typing")
    except TelegramError:
        logger.debug("Не удалось отправить typing в чат %s", chat_id)


async def _reply(
    session: AsyncSession,
    client: TelegramClient,
    chat_id: int,
    bot_user: BotUser,
    text: str,
) -> bool:
    try:
        await client.send_message(chat_id, text)
    except TelegramError as exc:
        if "blocked" in exc.message.lower():
            bot_user.is_blocked = True
            await session.commit()
        logger.warning("Telegram не доставил сообщение в чат %s", chat_id)
        return False
    return True


async def _save_assistant_message(
    session: AsyncSession,
    assistant: Assistant,
    bot_user: BotUser,
    text: str,
    settings: Settings,
    *,
    sources: list[dict] | None = None,
    is_fallback: bool = False,
    is_escalation: bool = False,
) -> None:
    conversation = await chat_repository.get_or_create_conversation(
        session, assistant_id=assistant.id, bot_user_id=bot_user.id
    )
    await chat_repository.create_message(
        session,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=text,
        sources=sources or [],
        is_fallback=is_fallback,
        is_escalation=is_escalation,
    )
    await session.commit()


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
