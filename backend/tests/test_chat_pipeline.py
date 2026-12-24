"""Тест-чат и проверка доставки в Telegram: пайплайн, fallback, права."""

import logging

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.modules.chat.models import RequestLog
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPLY,
    NEUTRAL_ERROR,
    NEUTRAL_NO_LLM,
)
from app.shared.enums import Channel, RequestStatus
from tests.conftest import (
    VALID_BOT_TOKEN,
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("SCORE_THRESHOLD", "0.55")
    get_settings.cache_clear()
    yield


async def setup(client: AsyncClient, superadmin: dict) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "Тест-чат")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        system_prompt="Ты помогаешь с доставкой.",
        tone="friendly",
        language="ru",
    )
    return workspace, assistant


async def post_test_chat(
    client: AsyncClient, token: str, workspace_id: str, assistant_id: str, payload
):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/test-chat",
        json=payload,
        headers=auth_headers(token),
    )


async def test_relevant_answer_with_sources(
    client: AsyncClient, superadmin: dict, chat, vector_store
) -> None:
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = [
        {
            "score": 0.91,
            "payload": {
                "filename": "delivery.txt",
                "page": 2,
                "text": "Доставка занимает 2–5 дней.",
            },
        }
    ]
    chat.answer = "Доставка занимает 2–5 дней."
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {
            "message": "Сколько идёт доставка?",
            "history": [{"role": "user", "content": "Здравствуйте"}],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "Доставка занимает 2–5 дней."
    assert body["fallback"] is False
    assert body["escalated"] is False
    assert body["sources"] == [
        {"filename": "delivery.txt", "page": 2, "score": 0.91, "origin": "local"}
    ]
    system_prompt = chat.messages[-1][0]["content"]
    assert "Помощник" in system_prompt
    assert "Доставка занимает 2–5 дней." in system_prompt
    assert "по-русски" in system_prompt
    assert "строго по теме вопроса пользователя" in system_prompt
    assert chat.messages[-1][1] == {"role": "user", "content": "Здравствуйте"}


async def test_low_score_gives_fallback(
    client: AsyncClient, superadmin: dict, chat, vector_store
) -> None:
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = [
        {
            "score": 0.2,
            "payload": {"filename": "old.txt", "page": 1, "text": "Старая информация"},
        }
    ]
    chat.answer = "Похоже, что доставка занимает около недели."
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {"message": "Сколько идёт доставка?"},
    )
    body = response.json()
    assert body["fallback"] is True
    assert body["answer"] == "Похоже, что доставка занимает около недели."
    assert "администратор" not in body["answer"]
    assert body["sources"][0]["filename"] == "old.txt"
    system_prompt = chat.messages[-1][0]["content"]
    assert "Ответь по смыслу вопроса" in system_prompt
    assert "без упоминания базы знаний" in system_prompt


async def test_no_knowledge_base_answers_by_prompt(
    client: AsyncClient, superadmin: dict, chat, vector_store
) -> None:
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.answer = "Здравствуйте! Уточните, пожалуйста, вопрос."
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {"message": "Привет"},
    )
    body = response.json()
    assert body["answer"] == "Здравствуйте! Уточните, пожалуйста, вопрос."
    assert body["fallback"] is False
    assert body["sources"] == []


async def test_human_request_detected_without_llm(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace, assistant = await setup(client, superadmin)
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {"message": "Позовите, пожалуйста, оператора"},
    )
    body = response.json()
    assert body["escalated"] is True
    assert body["answer"] == HUMAN_TRANSFER_REPLY
    assert chat.messages == []


async def test_no_llm_key_escalates(
    client: AsyncClient,
    superadmin: dict,
    monkeypatch,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Без ключа LLM тест-чат отвечает заглушкой, а журнал фиксирует отказ."""
    workspace, assistant = await setup(client, superadmin)
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    get_settings.cache_clear()
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {"message": "Есть ли скидки?"},
    )
    body = response.json()
    assert body["escalated"] is True
    assert body["answer"] == NEUTRAL_NO_LLM

    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "llm_not_configured"


async def test_test_chat_writes_success_log(
    client: AsyncClient,
    superadmin: dict,
    chat,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Успешный ответ тест-чата виден в журнале запросов панели."""
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.answer = "Доставка занимает 2–5 дней."
    response = await post_test_chat(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        {"message": "Сколько идёт доставка?"},
    )
    assert response.status_code == 200, response.text

    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.channel == Channel.API
    assert log.status == RequestStatus.SUCCEEDED
    assert log.answer == "Доставка занимает 2–5 дней."
    assert log.error_code is None
    assert log.duration_ms is not None


async def test_test_chat_logs_pipeline_error(
    client: AsyncClient,
    superadmin: dict,
    chat,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Отказ пайплайна попадает в журнал с кодом ошибки и в лог с трейсбеком."""
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.error = LLMProviderError()
    with caplog.at_level(logging.WARNING, logger="app.modules.chat.router"):
        response = await post_test_chat(
            client,
            superadmin["token"],
            workspace["id"],
            assistant["id"],
            {"message": "Сколько идёт доставка?"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == NEUTRAL_ERROR
    assert body["escalated"] is True

    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "llm_provider_error"
    assert log.error_message
    assert log.answer is None
    assert log.duration_ms is not None

    [record] = [item for item in caplog.records if item.name == "app.modules.chat.router"]
    assert "llm_provider_error" in record.getMessage()
    assert record.exc_info is not None


async def test_test_chat_logs_unexpected_error(
    app,
    client: AsyncClient,
    superadmin: dict,
    chat,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Сбой внешнего клиента без доменной ошибки: 500 без деталей, причина только в логе."""
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.error = RuntimeError("Qdrant 401 Unauthorized")
    with caplog.at_level(logging.ERROR, logger="app.modules.chat.router"):
        # Транспорт без проброса исключений: проверяем именно ответ 500 приложения.
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
        ) as raw_client:
            response = await post_test_chat(
                raw_client,
                superadmin["token"],
                workspace["id"],
                assistant["id"],
                {"message": "Сколько идёт доставка?"},
            )
    assert response.status_code == 500, response.text
    assert response.json()["error"]["code"] == "internal_error"
    assert "Qdrant" not in response.text
    assert "RuntimeError" not in response.text

    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "internal_error"
    assert log.error_message == "Внутренняя ошибка"
    assert "Qdrant" not in log.error_message
    assert log.duration_ms is not None

    [record] = [item for item in caplog.records if item.name == "app.modules.chat.router"]
    assert "RuntimeError" in record.getMessage()
    assert record.exc_info is not None


async def test_test_chat_does_not_store_long_external_error(
    app,
    client: AsyncClient,
    superadmin: dict,
    chat,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Длинный текст внешней ошибки не попадает в журнал и ответ."""
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.error = RuntimeError("Qdrant: " + "x" * 900)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as raw_client:
        response = await post_test_chat(
            raw_client,
            superadmin["token"],
            workspace["id"],
            assistant["id"],
            {"message": "Сколько идёт доставка?"},
        )
    assert response.status_code == 500, response.text
    assert "Qdrant" not in response.text

    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "internal_error"
    assert log.error_message == "Внутренняя ошибка"
    assert "Qdrant" not in log.error_message
    assert log.duration_ms is not None


async def test_test_chat_rate_limited(
    client: AsyncClient,
    superadmin: dict,
    chat,
    vector_store,
    monkeypatch,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    vector_store.search_results = []
    chat.answer = "Ответ."
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    get_settings.cache_clear()

    first = await post_test_chat(
        client, superadmin["token"], workspace["id"], assistant["id"], {"message": "Привет"}
    )
    assert first.status_code == 200, first.text
    limited = await post_test_chat(
        client, superadmin["token"], workspace["id"], assistant["id"], {"message": "Привет"}
    )
    assert limited.status_code == 429, limited.text
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.json()["error"]["details"]["retry_after"] == 60


async def test_editor_can_use_test_chat(client: AsyncClient, superadmin: dict, chat) -> None:
    editor = await register_and_login(client, email="chat-editor@example.com")
    workspace, assistant = await setup(client, superadmin)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    allowed = await post_test_chat(
        client, editor["token"], workspace["id"], assistant["id"], {"message": "Привет"}
    )
    assert allowed.status_code == 200

    outsider = await register_and_login(client, email="chat-outsider@example.com")
    denied = await post_test_chat(
        client, outsider["token"], workspace["id"], assistant["id"], {"message": "Привет"}
    )
    assert denied.status_code == 403


async def test_test_telegram_delivery(client: AsyncClient, superadmin: dict, telegram) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Доставка")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Проверка",
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[111, 222],
    )
    telegram.blocked_chat_ids = {111}
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-telegram",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["delivered_to"] == [222]
    assert body["failed"][0]["chat_id"] == 111
    assert body["failed"][0]["error"]
    assert any("Тестовое сообщение" in text for text in telegram.messages_to(222))
    [payload] = [
        item
        for method, item in telegram.calls
        if method == "sendMessage" and item.get("chat_id") == 222
    ]
    assert payload["parse_mode"] == "HTML"
    assert payload["text"] == "Тестовое сообщение от ассистента «Проверка». Связь работает."


async def test_test_telegram_requires_token(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Без токена")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Без токена"
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-telegram",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


async def test_incompatible_index_skips_kb_search(
    client: AsyncClient, superadmin: dict, chat, vector_store, embedder, caplog
) -> None:
    """Индекс другой модели эмбеддингов: поиск пропускается, ответ остаётся без контекста БЗ."""
    workspace, assistant = await setup(client, superadmin)
    uploaded = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/documents",
        headers=auth_headers(superadmin["token"]),
        files=[("files", ("kb.txt", "Доставка от двух до пяти дней.".encode(), "text/plain"))],
    )
    assert uploaded.status_code == 201, uploaded.text
    embed_calls_after_upload = len(embedder.calls)

    vector_store.search_results = [
        {
            "score": 0.95,
            "payload": {"filename": "kb.txt", "page": 1, "text": "Доставка 2–5 дней."},
        }
    ]
    changed = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}",
        json={"llm_embedding_model": "другая-модель"},
        headers=auth_headers(superadmin["token"]),
    )
    assert changed.status_code == 200
    assert changed.json()["embedding_reindex_required"] is True

    chat.answer = "Отвечу без базы знаний."
    with caplog.at_level(logging.WARNING):
        response = await post_test_chat(
            client,
            superadmin["token"],
            workspace["id"],
            assistant["id"],
            {"message": "Сколько идёт доставка?"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sources"] == []
    assert body["answer"] == "Отвечу без базы знаний."
    # Вектор вопроса не вычислялся: несовместимый поиск пропущен целиком.
    assert len(embedder.calls) == embed_calls_after_upload
    assert any(workspace["id"] in record.getMessage() for record in caplog.records)
