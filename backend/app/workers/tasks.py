"""Задачи arq: письма, индексация, диалоги, теги, рассылки, реактивация и очистка."""

import asyncio
import logging
from datetime import timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.errors import AppError, TelegramError
from app.core.queue import safe_enqueue
from app.modules.assistants.models import Assistant
from app.modules.auth.models import EmailConfirmationToken, RefreshToken
from app.modules.chat import repository as chat_repository
from app.modules.chat.models import RequestLog
from app.modules.engagement import repository as engagement_repository
from app.modules.engagement.models import BotUser, Broadcast
from app.modules.engagement.tagging import build_tagging_messages, parse_tags
from app.modules.knowledge.indexing import index_document as run_indexing
from app.modules.knowledge.models import Document
from app.modules.orchestrator.orchestrator import AssistantOrchestrator, OrchestratorDeps
from app.modules.telegram.handler import handle_update as process_update
from app.modules.telegram.models import ProcessedUpdate
from app.modules.workspaces.models import Workspace
from app.shared.email.messages import (
    build_confirmation_email,
    build_invite_email,
    confirmation_link,
    invite_link,
)
from app.shared.enums import (
    BroadcastRecipientStatus,
    BroadcastStatus,
    MessageRole,
    RequestStatus,
)
from app.shared.time import utcnow
from app.workers.context import WorkerDeps
from app.workers.jobs import JOB_SEND_BROADCAST, broadcast_job_id

logger = logging.getLogger(__name__)


async def send_invite_email(
    ctx: dict, *, to: str, workspace_name: str, role: str, token: str
) -> None:
    settings = get_settings()
    message = build_invite_email(
        to=to,
        workspace_name=workspace_name,
        role=role,
        link=invite_link(settings, token),
        settings=settings,
    )
    await ctx["deps"].email_sender.send(message)


async def send_confirmation_email(ctx: dict, *, to: str, full_name: str, token: str) -> None:
    settings = get_settings()
    message = build_confirmation_email(
        to=to,
        full_name=full_name,
        link=confirmation_link(settings, token),
        settings=settings,
    )
    await ctx["deps"].email_sender.send(message)


async def index_document(ctx: dict, document_id: str) -> None:
    deps = ctx["deps"]
    async with deps.session_factory() as session:
        document = await session.scalar(select(Document).where(Document.id == UUID(document_id)))
        if document is None:
            return
        await run_indexing(
            session,
            document,
            embedder_factory=deps.embedder_factory,
            vector_store=deps.vector_store,
        )


async def handle_update(ctx: dict, assistant_id: str, update: dict) -> None:
    await process_update(ctx["deps"], UUID(assistant_id), update)


async def process_api_request(ctx: dict, request_log_id: str) -> None:
    """Асинхронный запрос публичного API: результат остаётся в журнале для опроса по task_id.

    Задание захватывается атомарным переходом pending → processing: повторная доставка
    того же задания работу не начинает и списание не повторяет.
    """
    deps: WorkerDeps = ctx["deps"]
    settings = get_settings()
    async with deps.session_factory() as session:
        log_id = UUID(request_log_id)
        if not await _claim_api_task(session, log_id):
            logger.info("Задача API %s уже обработана или захвачена другим воркером", log_id)
            return
        log = await chat_repository.get_request_log(session, log_id)
        if log is None:
            return
        assistant = await session.get(Assistant, log.assistant_id)
        workspace = await session.get(Workspace, assistant.workspace_id) if assistant else None
        if assistant is None or workspace is None:
            await _fail_api_task(deps, log.id, "not_found", "Ассистент удалён")
            return
        orchestrator = AssistantOrchestrator(
            OrchestratorDeps(
                session=session,
                assistant=assistant,
                workspace=workspace,
                channel=log.channel,
                external_user_id=log.external_user_id or "",
                cache=deps.cache,
                chat_factory=deps.chat_client_factory,
                embedder_factory=deps.embedder_factory,
                vector_store=deps.vector_store,
                settings=settings,
                api_key_id=log.api_key_id,
                telegram_factory=deps.telegram_factory,
                external_knowledge_client=deps.external_knowledge_client,
            )
        )
        try:
            await orchestrator.answer(log.question, request_log=log)
        except AppError as exc:
            # Ответ не сформирован: оркестратор уже записал отказ в журнал, повторов нет.
            logger.info("Задача API %s: ответ не сформирован (%s)", log.id, exc.code)
        except Exception:
            logger.exception("Задача API %s: неожиданная ошибка", request_log_id)
            await _fail_api_task(deps, log.id, "internal_error", "Внутренняя ошибка обработки")


async def _claim_api_task(session: AsyncSession, log_id: UUID) -> bool:
    """Захват задания: только один воркер переводит pending в processing."""
    claimed = await session.execute(
        update(RequestLog)
        .where(RequestLog.id == log_id, RequestLog.status == RequestStatus.PENDING)
        .values(status=RequestStatus.PROCESSING)
        .returning(RequestLog.id)
        .execution_options(synchronize_session=False)
    )
    won = claimed.scalar_one_or_none() is not None
    await session.commit()
    return won


async def _fail_api_task(deps: WorkerDeps, log_id: UUID, code: str, message: str) -> None:
    """Закрывает задачу отдельной сессией: сессия обработки могла остаться сломанной."""
    async with deps.session_factory() as session:
        log = await session.get(RequestLog, log_id)
        if log is None or log.status != RequestStatus.PROCESSING:
            return
        log.status = RequestStatus.FAILED
        log.error_code = code
        log.error_message = message[:500]
        await session.commit()


async def fail_stale_api_tasks(ctx: dict) -> None:
    """Закрывает задачи публичного API, зависшие в pending/processing дольше TTL."""
    deps: WorkerDeps = ctx["deps"]
    settings = get_settings()
    threshold = utcnow() - timedelta(minutes=settings.api_task_ttl_minutes)
    async with deps.session_factory() as session:
        result = await session.execute(
            update(RequestLog)
            .where(
                RequestLog.status.in_((RequestStatus.PENDING, RequestStatus.PROCESSING)),
                RequestLog.api_key_id.is_not(None),
                RequestLog.created_at < threshold,
            )
            .values(
                status=RequestStatus.FAILED,
                error_code="timeout",
                error_message="Задача не обработана за отведённое время",
            )
            .execution_options(synchronize_session=False)
        )
        closed = cast(CursorResult[Any], result).rowcount or 0
        await session.commit()
    if closed:
        logger.warning(
            "Закрыто зависших задач API: %d (TTL %d мин)", closed, settings.api_task_ttl_minutes
        )


async def tag_bot_user(ctx: dict, bot_user_id: str) -> None:
    deps = ctx["deps"]
    settings = get_settings()
    if not settings.opencode_go_api_key:
        logger.warning("Тегирование пропущено: нет глобального OPENCODE_GO_API_KEY")
        return
    async with deps.session_factory() as session:
        bot_user = await session.get(BotUser, UUID(bot_user_id))
        if bot_user is None:
            return
        messages = await chat_repository.messages_for_bot_user(
            session, bot_user.id, settings.history_limit
        )
        texts = [message.content for message in messages if message.role == MessageRole.USER]
        if not texts:
            return
        try:
            chat = deps.tagging_client_factory()
            answer = await chat.chat(
                build_tagging_messages(texts), model=settings.llm_tagging_model
            )
        except AppError:
            logger.warning("Тегирование: LLM недоступен для пользователя %s", bot_user.id)
            return
        tags = parse_tags(answer)
        if tags:
            bot_user.tags = tags
            await session.commit()


async def send_broadcast(ctx: dict, broadcast_id: str) -> None:
    """Отправляет рассылку и в любом случае закрывает её статусом, а не бросает queued."""
    deps: WorkerDeps = ctx["deps"]
    try:
        await _run_broadcast(deps, broadcast_id)
    except Exception:
        # Исключение не отдаём arq: повтор упадёт так же, а рассылка останется висеть.
        logger.exception("Рассылка %s упала с исключением, перевожу в failed", broadcast_id)
        await _fail_broadcast(deps, broadcast_id)


async def _run_broadcast(deps: WorkerDeps, broadcast_id: str) -> None:
    settings = get_settings()
    async with deps.session_factory() as session:
        broadcast = await session.get(Broadcast, UUID(broadcast_id))
        if broadcast is None:
            logger.warning("Рассылка %s не найдена в базе", broadcast_id)
            return
        if broadcast.status in {
            BroadcastStatus.DONE,
            BroadcastStatus.FAILED,
            BroadcastStatus.CANCELLED,
        }:
            logger.info(
                "Рассылка %s в статусе %s, отправка не нужна", broadcast.id, broadcast.status
            )
            return
        assistant = await session.get(Assistant, broadcast.assistant_id)
        token = (
            get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
            if assistant is not None
            else None
        )
        if token is None:
            broadcast.status = BroadcastStatus.FAILED
            broadcast.finished_at = utcnow()
            await session.commit()
            logger.warning("Рассылка %s: у ассистента нет токена", broadcast.id)
            return

        client = deps.telegram_factory(token)
        broadcast.status = BroadcastStatus.SENDING
        broadcast.started_at = utcnow()
        await session.commit()

        # Только pending: повторный запуск задачи досылает остаток, не дублируя отправленное.
        recipients = await engagement_repository.pending_recipients(session, broadcast.id)
        logger.info(
            "Рассылка %s: старт, получателей %d из %d",
            broadcast.id,
            len(recipients),
            broadcast.total,
        )
        delay = 1 / max(1, settings.broadcast_messages_per_second)
        for recipient, bot_user in recipients:
            await session.refresh(broadcast)
            if broadcast.status == BroadcastStatus.CANCELLED:
                logger.info("Рассылка %s отменена во время отправки", broadcast.id)
                break
            if bot_user.is_blocked:
                recipient.status = BroadcastRecipientStatus.BLOCKED
                broadcast.blocked += 1
                await session.commit()
                continue
            try:
                await client.send_message(bot_user.telegram_user_id, broadcast.text)
            except TelegramError as exc:
                if "blocked" in exc.message.lower():
                    recipient.status = BroadcastRecipientStatus.BLOCKED
                    recipient.error = exc.message[:500]
                    bot_user.is_blocked = True
                    broadcast.blocked += 1
                else:
                    recipient.status = BroadcastRecipientStatus.FAILED
                    recipient.error = exc.message[:500]
                    broadcast.failed += 1
                logger.warning(
                    "Рассылка %s: получатель %s не получил сообщение: %s",
                    broadcast.id,
                    bot_user.telegram_user_id,
                    exc.message,
                )
            else:
                recipient.status = BroadcastRecipientStatus.SENT
                broadcast.sent += 1
            await session.commit()
            await asyncio.sleep(delay)

        await session.refresh(broadcast)
        if broadcast.status != BroadcastStatus.CANCELLED:
            broadcast.status = BroadcastStatus.DONE
            broadcast.finished_at = utcnow()
            await session.commit()
        logger.info(
            "Рассылка %s: завершена, sent=%d failed=%d blocked=%d",
            broadcast.id,
            broadcast.sent,
            broadcast.failed,
            broadcast.blocked,
        )


async def _fail_broadcast(deps: WorkerDeps, broadcast_id: str) -> None:
    """Помечает рассылку failed отдельной сессией: сессия отправки могла остаться сломанной."""
    async with deps.session_factory() as session:
        broadcast = await session.get(Broadcast, UUID(broadcast_id))
        if broadcast is None or broadcast.status in {
            BroadcastStatus.DONE,
            BroadcastStatus.CANCELLED,
        }:
            return
        broadcast.status = BroadcastStatus.FAILED
        broadcast.finished_at = utcnow()
        await session.commit()


async def recover_stale_broadcasts(ctx: dict) -> None:
    """Возвращает в очередь рассылки, зависшие в queued/sending дольше порога.

    Задача ставится с постоянным job id, поэтому второй экземпляр не появится, если
    arq уже знает эту задачу. Отправка идёт только по pending-получателям, поэтому
    доставленные сообщения повторно не уходят.
    """
    deps: WorkerDeps = ctx["deps"]
    settings = get_settings()
    threshold = utcnow() - timedelta(minutes=settings.broadcast_stale_minutes)
    async with deps.session_factory() as session:
        stuck = list(
            (
                await session.scalars(
                    select(Broadcast).where(
                        Broadcast.status.in_((BroadcastStatus.QUEUED, BroadcastStatus.SENDING)),
                        Broadcast.created_at < threshold,
                        or_(
                            Broadcast.started_at.is_(None),
                            Broadcast.started_at < threshold,
                        ),
                    )
                )
            ).all()
        )
    for broadcast in stuck:
        job_id = broadcast_job_id(str(broadcast.id))
        requeued = await safe_enqueue(
            deps.job_queue, JOB_SEND_BROADCAST, str(broadcast.id), _job_id=job_id
        )
        if requeued:
            logger.warning(
                "Рассылка %s зависла в статусе %s дольше %d мин: задача %s поставлена заново",
                broadcast.id,
                broadcast.status,
                settings.broadcast_stale_minutes,
                job_id,
            )
        else:
            logger.info(
                "Рассылка %s зависла, но задача %s уже в очереди или в работе",
                broadcast.id,
                job_id,
            )


async def reactivation_job(ctx: dict) -> None:
    deps = ctx["deps"]
    settings = get_settings()
    now = utcnow()
    async with deps.session_factory() as session:
        assistants = list(
            (
                await session.scalars(
                    select(Assistant).where(
                        Assistant.reactivation_enabled.is_(True),
                        Assistant.is_active.is_(True),
                    )
                )
            ).all()
        )
        for assistant in assistants:
            token = get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
            if token is None:
                continue
            threshold = now - timedelta(days=assistant.reactivation_days)
            users = list(
                (
                    await session.scalars(
                        select(BotUser).where(
                            BotUser.assistant_id == assistant.id,
                            BotUser.is_blocked.is_(False),
                            BotUser.last_message_at.is_not(None),
                            BotUser.last_message_at < threshold,
                        )
                    )
                ).all()
            )
            if not users:
                continue
            client = deps.telegram_factory(token)
            text = assistant.reactivation_text or settings.reactivation_default_text
            for bot_user in users:
                if (
                    bot_user.last_reactivation_at is not None
                    and bot_user.last_message_at is not None
                    and bot_user.last_reactivation_at >= bot_user.last_message_at
                ):
                    continue
                try:
                    await client.send_message(bot_user.telegram_user_id, text)
                except TelegramError as exc:
                    if "blocked" in exc.message.lower():
                        bot_user.is_blocked = True
                        await session.commit()
                    continue
                bot_user.last_reactivation_at = utcnow()
                await session.commit()
                await asyncio.sleep(1 / max(1, settings.broadcast_messages_per_second))


async def cleanup_expired_tokens(ctx: dict) -> None:
    deps = ctx["deps"]
    settings = get_settings()
    now = utcnow()
    day_ago = now - timedelta(hours=24)
    updates_before = now - timedelta(days=settings.processed_update_retention_days)
    async with deps.session_factory() as session:
        await session.execute(
            delete(RefreshToken).where(
                or_(
                    RefreshToken.expires_at < day_ago,
                    and_(
                        RefreshToken.revoked_at.is_not(None),
                        RefreshToken.revoked_at < day_ago,
                    ),
                )
            )
        )
        await session.execute(
            delete(EmailConfirmationToken).where(
                or_(
                    EmailConfirmationToken.expires_at < now,
                    and_(
                        EmailConfirmationToken.used_at.is_not(None),
                        EmailConfirmationToken.used_at < day_ago,
                    ),
                )
            )
        )
        await session.execute(
            delete(ProcessedUpdate).where(ProcessedUpdate.created_at < updates_before)
        )
        await session.commit()
