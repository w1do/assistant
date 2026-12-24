"""Общие фикстуры: SQLite в памяти, фейки LLM/Qdrant/Telegram/очереди и HTTP-клиент."""

import hashlib
import json
import re
import time
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.db import Base, get_session
from app.core.queue import get_job_queue
from app.main import create_app
from app.modules.telegram.client import TelegramClient
from app.modules.telegram.deps import get_telegram_client_factory
from app.modules.users import repository as users_repository
from app.modules.workspaces.models import Invite, Membership, Workspace  # noqa: F401
from app.shared.cache import get_cache
from app.shared.llm.base import ChatResult, ImagePart, ToolCall
from app.shared.llm.deps import get_chat_client_factory, get_embedder_factory
from app.shared.rag_search.base import (
    ExternalCheckResult,
    ExternalKnowledgeHit,
    ExternalSearchResult,
)
from app.shared.rag_search.deps import get_rag_search_client
from app.shared.vector.base import ChunkPoint
from app.shared.vector.deps import get_vector_store
from app.workers.context import WorkerDeps
from app.workers.tasks import (
    handle_update,
    index_document,
    process_api_request,
    send_broadcast,
    send_confirmation_email,
    send_invite_email,
    tag_bot_user,
)

DEFAULT_PASSWORD = "password123"
VALID_BOT_TOKEN = "123456:VALID_TEST_TOKEN"


class FakeEmbedder:
    def __init__(self, dim: int = 8) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []
        self.error: Exception | None = None

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [
            [
                float((sum(ord(char) for char in text) + position) % 7 + 1)
                for position in range(self.dim)
            ]
            for text in texts
        ]


class FakeChat:
    def __init__(self, answer: str = "Ответ ассистента.") -> None:
        self.answer = answer
        # Ответы по очереди: нужны там, где модель вызывается дважды (регенерация).
        self.answers: list[str] = []
        self.messages: list[list[dict[str, str]]] = []
        self.models: list[str] = []
        self.tools: list[list[dict]] = []
        # Вызовы инструментов, которые фейк вернёт в ответ на следующее сообщение.
        self.tool_calls: list[ToolCall] = []
        # Вызовы по шагам: многошаговому циклу нужен свой набор на каждый ответ модели.
        self.tool_call_queue: list[list[ToolCall]] = []
        # Разбор картинок: что вернуть и что фейк получил (модули проверяют чек).
        self.vision_reply = "{}"
        self.vision_calls: list[dict[str, Any]] = []
        # Ответы и сбои по конкретной модели: нужны перебору запасных vision-моделей.
        self.vision_replies: dict[str, str] = {}
        self.vision_errors: dict[str, Exception] = {}
        self.error: Exception | None = None

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str:
        self.messages.append(messages)
        self.models.append(model)
        if self.error is not None:
            raise self.error
        return self._next_answer()

    async def chat_with_tools(
        self, messages: list[dict[str, str]], *, model: str, tools: list[dict]
    ) -> ChatResult:
        self.messages.append(messages)
        self.models.append(model)
        self.tools.append(tools)
        if self.error is not None:
            raise self.error
        calls = self.tool_call_queue.pop(0) if self.tool_call_queue else self.tool_calls
        return ChatResult(content=self._next_answer(), tool_calls=list(calls))

    def _next_answer(self) -> str:
        return self.answers.pop(0) if self.answers else self.answer

    async def chat_vision(
        self,
        *,
        system: str,
        text: str,
        images: Sequence[ImagePart],
        model: str,
        max_tokens: int = 800,
    ) -> str:
        self.vision_calls.append(
            {
                "system": system,
                "text": text,
                "images": list(images),
                "model": model,
                "max_tokens": max_tokens,
            }
        )
        self.models.append(model)
        error = self.vision_errors.get(model, self.error)
        if error is not None:
            raise error
        return self.vision_replies.get(model, self.vision_reply)


class FakeVectorStore:
    def __init__(self) -> None:
        self.collections: dict[str, int] = {}
        self.points: list[ChunkPoint] = []
        self.search_results: list[dict[str, Any]] = []
        self.deleted_documents: list[tuple[str, str]] = []
        self.deleted_assistants: list[tuple[str, str]] = []
        self.deleted_collections: list[str] = []
        self.error: Exception | None = None

    async def ensure_collection(self, workspace_id, dim: int) -> None:
        self.collections[str(workspace_id)] = dim

    async def upsert(self, workspace_id, points: list[ChunkPoint]) -> None:
        self.points.extend(points)

    async def delete_document(self, workspace_id, document_id) -> None:
        self.deleted_documents.append((str(workspace_id), str(document_id)))
        self.points = [
            point for point in self.points if point.payload.get("document_id") != str(document_id)
        ]

    async def delete_assistant(self, workspace_id, assistant_id) -> None:
        self.deleted_assistants.append((str(workspace_id), str(assistant_id)))
        self.points = [
            point for point in self.points if point.payload.get("assistant_id") != str(assistant_id)
        ]

    async def delete_collection(self, workspace_id) -> None:
        self.deleted_collections.append(str(workspace_id))
        self.points = []

    async def search(self, workspace_id, *, assistant_id, vector, limit: int = 5):
        del workspace_id, vector, limit
        if self.error is not None:
            raise self.error
        return list(self.search_results)


class FakeExternalKnowledgeClient:
    """Фейк rag-search: настраиваемые хиты, предупреждение, ошибка и результат проверки."""

    def __init__(self) -> None:
        self.hits: list[ExternalKnowledgeHit] = []
        self.warning: str | None = None
        self.error: Exception | None = None
        self.check_error: Exception | None = None
        self.check_result = ExternalCheckResult(
            ok=True,
            status="ok",
            message="Подключение установлено",
        )
        self.search_calls: list[dict[str, Any]] = []
        self.check_calls: list[dict[str, Any]] = []

    async def search(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
        query: str,
        limit: int,
    ) -> ExternalSearchResult:
        self.search_calls.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "project_id": project_id,
                "query": query,
                "limit": limit,
            }
        )
        if self.error is not None:
            raise self.error
        return ExternalSearchResult(hits=list(self.hits), warning=self.warning)

    async def check_connection(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
    ) -> ExternalCheckResult:
        self.check_calls.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "project_id": project_id,
            }
        )
        if self.check_error is not None:
            raise self.check_error
        return self.check_result


class FakeEmailSender:
    def __init__(self) -> None:
        self.messages: list[Any] = []

    async def send(self, message) -> None:
        self.messages.append(message)

    def last_body(self) -> str:
        assert self.messages, "письма не отправлялись"
        return self.messages[-1].get_content()

    def last_subject(self) -> str:
        return str(self.messages[-1]["Subject"])


class FakeCache:
    """In-memory реализация Cache с TTL для тестов rate limit и кулдаунов."""

    def __init__(self) -> None:
        self._values: dict[str, tuple[str, float]] = {}
        self._counters: dict[str, tuple[int, float]] = {}

    def _alive(self, key: str) -> bool:
        item = self._values.get(key)
        if item is None:
            return False
        if item[1] <= time.monotonic():
            self._values.pop(key, None)
            return False
        return True

    async def get(self, key: str) -> str | None:
        return self._values[key][0] if self._alive(key) else None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._values[key] = (value, time.monotonic() + ttl_seconds)

    async def set_if_absent(self, key: str, value: str, ttl_seconds: int) -> bool:
        if self._alive(key):
            return False
        self._values[key] = (value, time.monotonic() + ttl_seconds)
        return True

    async def incr(self, key: str, ttl_seconds: int) -> int:
        counter = self._counters.get(key)
        if counter is None or counter[1] <= time.monotonic():
            self._counters[key] = (1, time.monotonic() + ttl_seconds)
            return 1
        self._counters[key] = (counter[0] + 1, counter[1])
        return counter[0] + 1

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self._values.pop(key, None)

    async def close(self) -> None:
        return None


class InlineJobQueue:
    """Синхронная очередь для тестов: задача выполняется сразу в том же процессе."""

    def __init__(self, handlers: dict[str, Callable], ctx: dict) -> None:
        self._handlers = handlers
        self._ctx = ctx
        self.calls: list[tuple[str, tuple, dict]] = []
        self.errors: list[tuple[str, Exception]] = []

    async def enqueue(self, job: str, *args, **kwargs) -> bool:
        self.calls.append((job, args, kwargs))
        if job not in self._handlers:
            return True
        handler = self._handlers[job]
        # Аргументы с подчёркиванием — опции arq (_job_id и т.п.), задаче они не передаются.
        call_kwargs = {key: value for key, value in kwargs.items() if not key.startswith("_")}
        try:
            await handler(self._ctx, *args, **call_kwargs)
        except Exception as exc:  # задача упала — в проде это увидит arq, а не запрос
            self.errors.append((job, exc))
        return True

    def jobs(self, name: str) -> list[tuple[tuple, dict]]:
        return [(args, kwargs) for job, args, kwargs in self.calls if job == name]


class TelegramMock:
    """Мок Telegram Bot API на httpx.MockTransport."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.webhook_fails = False
        self.webhook_url: str | None = None
        self.webhook_info_url: str | None = None
        self.webhook_info_fails = False
        self.pending_update_count = 0
        self.last_error_message: str | None = None
        self.blocked_chat_ids: set[int] = set()
        self.failing_chat_ids: set[int] = set()
        self.html_rejecting_chat_ids: set[int] = set()
        self.rate_limited_once: set[int] = set()
        self.failed_sends: list[tuple[int, str]] = []
        # Файлы: содержимое ответа на скачивание и запрошенные пути `/file/bot...`.
        self.file_content = b"\x89PNG\r\n\x1a\n"
        self.file_paths: dict[str, str] = {}
        self.downloads: list[str] = []
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    def factory(self, token: str) -> TelegramClient:
        assert self._client is not None
        return TelegramClient(token, base_url="https://telegram.test", http_client=self._client)

    @property
    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]

    def messages_to(self, chat_id: int) -> list[str]:
        return [
            str(payload.get("text", ""))
            for method, payload in self.calls
            if method == "sendMessage" and payload.get("chat_id") == chat_id
        ]

    @staticmethod
    def bot_id_for(token: str) -> int:
        return int(hashlib.sha256(token.encode("utf-8")).hexdigest()[:8], 16)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        file_match = re.match(r"^/file/bot([^/]+)/(.+)$", request.url.path)
        if file_match is not None:
            token, file_path = file_match.groups()
            if not re.match(r"^\d+:[A-Za-z0-9_-]+$", token):
                return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
            self.downloads.append(file_path)
            return httpx.Response(200, content=self.file_content)
        match = re.match(r"^/bot([^/]+)/(\w+)$", request.url.path)
        if match is None:
            return httpx.Response(404, json={"ok": False, "description": "Not Found"})
        token, method = match.groups()
        payload = json.loads(request.content or b"{}")
        if not re.match(r"^\d+:[A-Za-z0-9_-]+$", token):
            return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
        if method == "getFile":
            self.calls.append((method, payload))
            file_id = str(payload.get("file_id") or "")
            file_path = self.file_paths.get(file_id, f"documents/{file_id}.jpg")
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "file_id": file_id,
                        "file_path": file_path,
                        "file_size": len(self.file_content),
                    },
                },
            )
        if method == "getMe":
            self.calls.append((method, payload))
            bot_id = self.bot_id_for(token)
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {"id": bot_id, "username": f"bot_{bot_id % 100000}"},
                },
            )
        if method == "setWebhook":
            self.calls.append((method, payload))
            if self.webhook_fails:
                return httpx.Response(
                    400, json={"ok": False, "description": "Bad Request: webhook failed"}
                )
            self.webhook_url = str(payload.get("url", ""))
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "getWebhookInfo":
            self.calls.append((method, payload))
            if self.webhook_info_fails:
                return httpx.Response(
                    400, json={"ok": False, "description": "Bad Request: method not supported"}
                )
            url = self.webhook_info_url if self.webhook_info_url is not None else self.webhook_url
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "url": url or "",
                        "pending_update_count": self.pending_update_count,
                        "last_error_message": self.last_error_message,
                        "last_error_date": 1 if self.last_error_message else None,
                    },
                },
            )
        if method == "sendMessage":
            chat_id = payload.get("chat_id")
            if chat_id in self.blocked_chat_ids:
                self.failed_sends.append((chat_id, "blocked"))
                return httpx.Response(
                    403,
                    json={
                        "ok": False,
                        "description": "Forbidden: bot was blocked by the user",
                    },
                )
            if chat_id in self.failing_chat_ids:
                self.failed_sends.append((chat_id, "failed"))
                return httpx.Response(
                    400,
                    json={"ok": False, "description": "Bad Request: chat not found"},
                )
            if chat_id in self.html_rejecting_chat_ids and payload.get("parse_mode"):
                self.failed_sends.append((chat_id, "parse_entities"))
                return httpx.Response(
                    400,
                    json={
                        "ok": False,
                        "description": "Bad Request: can't parse entities: unsupported tag",
                    },
                )
            if chat_id in self.rate_limited_once:
                self.rate_limited_once.discard(chat_id)
                return httpx.Response(
                    429,
                    json={
                        "ok": False,
                        "description": "Too Many Requests: retry after 0",
                        "parameters": {"retry_after": 0},
                    },
                )
            self.calls.append((method, payload))
            return httpx.Response(200, json={"ok": True, "result": True})
        self.calls.append((method, payload))
        return httpx.Response(200, json={"ok": True, "result": True})


@pytest.fixture(autouse=True)
def media_root(tmp_path, monkeypatch) -> Any:
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path / "media"))
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "10000")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    # Размерность фейкового эмбеддера: совпадает с EMBEDDING_DIM, чтобы сигнатура
    # индекса не требовала переиндексации в базовых сценариях.
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    # Базовый прогон идёт в grace-периоде биллинга: списание и блокировка по балансу
    # выключены, поэтому новые аккаунты отвечают без пополнения. Тесты биллинга
    # включают BILLING_ENFORCED=true и кладут баланс сами.
    monkeypatch.setenv("BILLING_ENFORCED", "false")
    get_settings.cache_clear()
    get_cipher.cache_clear()
    yield tmp_path / "media"
    get_settings.cache_clear()
    get_cipher.cache_clear()


@pytest.fixture
def billing_enforced(monkeypatch) -> Any:
    """Включает списание и блокировку по балансу для тестов биллинга."""
    monkeypatch.setenv("BILLING_ENFORCED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def chat() -> FakeChat:
    return FakeChat()


@pytest.fixture
def tagging_chat() -> FakeChat:
    return FakeChat(answer='["доставка", "vip"]')


@pytest.fixture
def vector_store() -> FakeVectorStore:
    return FakeVectorStore()


@pytest.fixture
def external_knowledge_client() -> FakeExternalKnowledgeClient:
    return FakeExternalKnowledgeClient()


@pytest.fixture
def email_outbox() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def cache() -> FakeCache:
    return FakeCache()


@pytest_asyncio.fixture
async def telegram() -> AsyncIterator[TelegramMock]:
    mock = TelegramMock()
    await mock.start()
    yield mock
    await mock.close()


@pytest_asyncio.fixture
async def worker_deps(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: FakeEmbedder,
    chat: FakeChat,
    tagging_chat: FakeChat,
    vector_store: FakeVectorStore,
    email_outbox: FakeEmailSender,
    telegram: TelegramMock,
    cache: FakeCache,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> WorkerDeps:
    return WorkerDeps(
        session_factory=session_factory,
        embedder_factory=lambda api_key: embedder,
        chat_client_factory=lambda credentials: chat,
        tagging_client_factory=lambda: tagging_chat,
        vector_store=vector_store,
        email_sender=email_outbox,
        telegram_factory=telegram.factory,
        cache=cache,
        job_queue=None,
        external_knowledge_client=external_knowledge_client,
    )


@pytest_asyncio.fixture
async def job_queue(worker_deps: WorkerDeps) -> InlineJobQueue:
    ctx = {"deps": worker_deps}
    queue = InlineJobQueue(
        handlers={
            "send_invite_email": send_invite_email,
            "send_confirmation_email": send_confirmation_email,
            "index_document": index_document,
            "handle_update": handle_update,
            "process_api_request": process_api_request,
            "tag_bot_user": tag_bot_user,
            "send_broadcast": send_broadcast,
        },
        ctx=ctx,
    )
    worker_deps.job_queue = queue
    return queue


@pytest_asyncio.fixture
async def app(
    media_root,
    session_factory: async_sessionmaker[AsyncSession],
    job_queue: InlineJobQueue,
    vector_store: FakeVectorStore,
    telegram: TelegramMock,
    cache: FakeCache,
    embedder: FakeEmbedder,
    chat: FakeChat,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> AsyncIterator[FastAPI]:
    application = create_app()

    async def override_get_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_session] = override_get_session
    application.dependency_overrides[get_job_queue] = lambda: job_queue
    application.dependency_overrides[get_vector_store] = lambda: vector_store
    application.dependency_overrides[get_telegram_client_factory] = lambda: telegram.factory
    application.dependency_overrides[get_cache] = lambda: cache
    application.dependency_overrides[get_embedder_factory] = lambda: lambda api_key: embedder
    application.dependency_overrides[get_chat_client_factory] = lambda: lambda credentials: chat
    application.dependency_overrides[get_rag_search_client] = lambda: external_knowledge_client
    yield application


@pytest_asyncio.fixture
async def client(
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        http_client.session_factory = session_factory
        yield http_client


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def register_user(
    client: AsyncClient,
    *,
    email: str,
    password: str = DEFAULT_PASSWORD,
    full_name: str = "Тестовый пользователь",
) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def confirm_user_email(client: AsyncClient, email: str) -> None:
    """Помечает email подтверждённым в БД для общих сценариев фикстур."""
    session_factory: async_sessionmaker[AsyncSession] = client.session_factory
    async with session_factory() as session:
        user = await users_repository.get_by_email(session, email)
        assert user is not None, f"Пользователь {email} не найден"
        user.is_email_confirmed = True
        await session.commit()


async def register_and_login(
    client: AsyncClient,
    *,
    email: str,
    password: str = DEFAULT_PASSWORD,
    full_name: str = "Тестовый пользователь",
) -> dict[str, Any]:
    user = await register_user(client, email=email, password=password, full_name=full_name)
    if not user["is_email_confirmed"]:
        await confirm_user_email(client, email)
        user["is_email_confirmed"] = True
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "remember_me": False},
    )
    assert login.status_code == 200, login.text
    return {
        "id": user["id"],
        "email": email,
        "password": password,
        "full_name": full_name,
        "token": login.json()["access_token"],
        "user": user,
    }


@pytest_asyncio.fixture
async def superadmin(client: AsyncClient) -> dict[str, Any]:
    """Первый зарегистрированный пользователь — super-admin."""
    return await register_and_login(client, email="super@example.com", full_name="Super Admin")


async def create_workspace(client: AsyncClient, token: str, name: str) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/workspaces", json={"name": name}, headers=auth_headers(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def invite_member(
    client: AsyncClient,
    *,
    owner_token: str,
    workspace_id: str,
    email: str,
    role: str,
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/invites",
        json={"email": email, "role": role},
        headers=auth_headers(owner_token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def accept_invite(client: AsyncClient, *, token: str, invite_token: str) -> Any:
    return await client.post(f"/api/v1/invites/{invite_token}/accept", headers=auth_headers(token))


async def add_member(
    client: AsyncClient,
    *,
    owner_token: str,
    workspace_id: str,
    user: dict[str, Any],
    role: str,
) -> None:
    """Добавляет участника через приглашение (публичный сценарий, без моков)."""
    await confirm_user_email(client, user["email"])
    invite = await invite_member(
        client,
        owner_token=owner_token,
        workspace_id=workspace_id,
        email=user["email"],
        role=role,
    )
    response = await accept_invite(client, token=user["token"], invite_token=invite["token"])
    assert response.status_code == 200, response.text


async def create_assistant(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    *,
    name: str = "Ассистент",
    bot_token: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, **extra}
    if bot_token is not None:
        payload["bot_token"] = bot_token
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants",
        json=payload,
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def create_api_key(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    assistant_id: str,
) -> dict[str, Any]:
    """Ключ API из карточки ассистента: полное значение приходит только в этом ответе."""
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/api-keys",
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def top_up_balance(
    client: AsyncClient,
    superadmin_token: str,
    workspace_id: str,
    *,
    amount_minor: int,
    promo_code: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"amount_minor": amount_minor}
    if promo_code is not None:
        payload["promo_code"] = promo_code
    response = await client.post(
        f"/api/v1/admin/accounts/{workspace_id}/balance",
        json=payload,
        headers=auth_headers(superadmin_token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def extract_token_from_link(body: str, path: str) -> str:
    match = re.search(rf"{re.escape(path)}/([A-Za-z0-9_\-]+)", body)
    assert match is not None, f"в письме нет ссылки {path}: {body}"
    return match.group(1)
