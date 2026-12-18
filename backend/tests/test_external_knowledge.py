"""Внешняя база знаний rag-search: настройки, проверка, клиент и поиск в пайплайне."""

import asyncio
import json
import logging
import socket
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.crypto import get_cipher
from app.modules.assistants.models import Assistant
from app.modules.chat.pipeline import ChatPipeline
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone
from app.shared.rag_search import deps as rag_search_deps
from app.shared.rag_search.base import (
    ExternalCheckResult,
    ExternalKnowledgeHit,
    RagSearchError,
)
from app.shared.rag_search.client import RagSearchClient
from app.shared.ssrf import BLOCKED_ADDRESS_MESSAGE
from tests.conftest import (
    FakeChat,
    FakeEmbedder,
    FakeExternalKnowledgeClient,
    FakeVectorStore,
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)

RAG_URL = "https://rag.test/api/v1"
RAG_PROJECT = "project-1"
RAG_KEY = "rag-secret-key-1234"
RAG_PUBLIC_IP = "93.184.216.34"
RAG_HOSTS = ("rag.test", "rag2.test", "override.test", "rebind.test")


class RagDns:
    """DNS-резолвер тестовых адресов rag-search вместо loop.getaddrinfo."""

    def __init__(self) -> None:
        self.answers: dict[str, list[str] | Exception] = {
            host: [RAG_PUBLIC_IP] for host in RAG_HOSTS
        }
        self.calls: list[tuple[str, int]] = []

    async def getaddrinfo(
        self,
        host: str,
        port: int,
        *,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple]:
        self.calls.append((host, port))
        answer = self.answers.get(host)
        if answer is None:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        if isinstance(answer, Exception):
            raise answer
        return [
            (
                socket.AF_INET6 if ":" in address else socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                (address, port, 0, 0) if ":" in address else (address, port),
            )
            for address in answer
        ]


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def rag_dns(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[RagDns]:
    dns = RagDns()
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", dns.getaddrinfo)
    yield dns


async def setup(client: AsyncClient, superadmin: dict) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "Внешняя БЗ")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
    )
    return workspace, assistant


def settings_url(workspace_id: str, assistant_id: str) -> str:
    return f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/external-knowledge"


def update_payload(**overrides: Any) -> dict[str, Any]:
    payload = {
        "enabled": True,
        "url": RAG_URL,
        "project_id": RAG_PROJECT,
        "api_key": RAG_KEY,
    }
    payload.update(overrides)
    return payload


async def configure(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    assistant_id: str,
    **overrides: Any,
) -> dict[str, Any]:
    response = await client.put(
        settings_url(workspace_id, assistant_id),
        json=update_payload(**overrides),
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_settings_defaults_and_secret_is_masked(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant = await setup(client, superadmin)
    url = settings_url(workspace["id"], assistant["id"])

    default = await client.get(url, headers=auth_headers(superadmin["token"]))
    assert default.status_code == 200
    assert default.json() == {
        "enabled": False,
        "url": None,
        "project_id": None,
        "api_key_masked": None,
    }

    saved = await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    assert saved["enabled"] is True
    assert saved["url"] == RAG_URL
    assert saved["project_id"] == RAG_PROJECT
    assert saved["api_key_masked"]
    assert RAG_KEY not in str(saved)
    assert RAG_KEY not in saved["api_key_masked"]

    async with session_factory() as session:
        row = await session.get(Assistant, UUID(assistant["id"]))
    assert row is not None
    assert row.external_kb_enabled is True
    assert row.external_kb_url == RAG_URL
    assert row.external_kb_project_id == RAG_PROJECT
    assert row.external_kb_api_key_encrypted
    assert RAG_KEY not in row.external_kb_api_key_encrypted
    assert get_cipher().decrypt_or_none(row.external_kb_api_key_encrypted) == RAG_KEY


async def test_put_without_key_keeps_saved_key(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant = await setup(client, superadmin)
    first = await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    url = settings_url(workspace["id"], assistant["id"])

    second = await client.put(
        url,
        json={"enabled": True, "url": "https://rag2.test/api/v1", "project_id": "project-2"},
        headers=auth_headers(superadmin["token"]),
    )
    assert second.status_code == 200, second.text
    assert second.json()["api_key_masked"] == first["api_key_masked"]

    third = await client.put(
        url,
        json={
            "enabled": True,
            "url": "https://rag2.test/api/v1",
            "project_id": "project-2",
            "api_key": "   ",
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert third.status_code == 200, third.text
    assert third.json()["api_key_masked"] == first["api_key_masked"]

    async with session_factory() as session:
        row = await session.get(Assistant, UUID(assistant["id"]))
    assert row is not None
    assert get_cipher().decrypt_or_none(row.external_kb_api_key_encrypted) == RAG_KEY


async def test_clear_api_key_and_conflict_with_new_key(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant = await setup(client, superadmin)
    await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    url = settings_url(workspace["id"], assistant["id"])

    conflict = await client.put(
        url,
        json=update_payload(clear_api_key=True),
        headers=auth_headers(superadmin["token"]),
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "validation_failed"

    cleared = await client.put(
        url,
        json={
            "enabled": False,
            "url": RAG_URL,
            "project_id": RAG_PROJECT,
            "clear_api_key": True,
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["api_key_masked"] is None

    async with session_factory() as session:
        row = await session.get(Assistant, UUID(assistant["id"]))
    assert row is not None
    assert row.external_kb_api_key_encrypted is None


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"enabled": True, "url": None, "project_id": None}, "url"),
        ({"enabled": True, "url": "ftp://rag.test/api", "project_id": RAG_PROJECT}, "url"),
        ({"enabled": True, "url": "not-a-url", "project_id": RAG_PROJECT}, "url"),
        ({"enabled": True, "url": RAG_URL, "project_id": RAG_PROJECT}, "api_key"),
    ],
)
async def test_settings_validation_errors(
    client: AsyncClient,
    superadmin: dict,
    payload: dict[str, Any],
    field: str,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    response = await client.put(
        settings_url(workspace["id"], assistant["id"]),
        json=payload,
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_failed"
    if "fields" in body.get("details", {}):
        assert field in body["details"]["fields"]
    else:
        assert body["details"].get("field") == field


async def test_settings_save_checks_public_url_via_guard(
    client: AsyncClient,
    superadmin: dict,
    rag_dns: RagDns,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    saved = await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    assert saved["url"] == RAG_URL
    assert rag_dns.calls == [("rag.test", 443)]


@pytest.mark.parametrize(
    ("url", "dns_answers"),
    [
        ("https://127.0.0.1/api/v1", {}),
        ("https://169.254.169.254/latest/meta-data", {}),
        ("https://[::ffff:127.0.0.1]/api/v1", {}),
        ("https://private.test/api/v1", {"private.test": ["10.0.0.5"]}),
    ],
)
async def test_settings_reject_unsafe_url(
    client: AsyncClient,
    superadmin: dict,
    rag_dns: RagDns,
    url: str,
    dns_answers: dict[str, list[str] | Exception],
) -> None:
    rag_dns.answers.update(dns_answers)
    workspace, assistant = await setup(client, superadmin)
    response = await client.put(
        settings_url(workspace["id"], assistant["id"]),
        json=update_payload(url=url),
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_failed"
    assert body["details"]["field"] == "url"
    current = await client.get(
        settings_url(workspace["id"], assistant["id"]),
        headers=auth_headers(superadmin["token"]),
    )
    assert current.json()["url"] is None


async def test_check_rejects_unsafe_override_url(
    client: AsyncClient,
    superadmin: dict,
    external_knowledge_client: FakeExternalKnowledgeClient,
    rag_dns: RagDns,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    rag_dns.answers["private.test"] = ["127.0.0.1"]
    response = await client.post(
        f"{settings_url(workspace['id'], assistant['id'])}/check",
        json={
            "url": "https://private.test/api/v1",
            "project_id": RAG_PROJECT,
            "api_key": RAG_KEY,
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["status"] == "invalid_url"
    assert external_knowledge_client.check_calls == []


async def test_check_rejects_saved_url_after_address_change(
    client: AsyncClient,
    superadmin: dict,
    external_knowledge_client: FakeExternalKnowledgeClient,
    rag_dns: RagDns,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    rag_dns.answers["rag.test"] = ["10.0.0.5"]
    response = await client.post(
        f"{settings_url(workspace['id'], assistant['id'])}/check",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["status"] == "invalid_url"
    assert external_knowledge_client.check_calls == []


async def test_check_connection_uses_saved_values_and_returns_statuses(
    client: AsyncClient,
    superadmin: dict,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    check_url = f"{settings_url(workspace['id'], assistant['id'])}/check"

    for status in ("ok", "unauthorized", "not_found", "unavailable", "timeout"):
        external_knowledge_client.check_result = ExternalCheckResult(
            ok=status == "ok",
            status=status,
            message=f"статус {status}",
        )
        response = await client.post(check_url, headers=auth_headers(superadmin["token"]))
        assert response.status_code == 200, response.text
        assert response.json() == {
            "ok": status == "ok",
            "status": status,
            "message": f"статус {status}",
        }
    call = external_knowledge_client.check_calls[-1]
    assert call == {
        "base_url": RAG_URL,
        "api_key": RAG_KEY,
        "project_id": RAG_PROJECT,
    }


async def test_check_overrides_and_local_validation(
    client: AsyncClient,
    superadmin: dict,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    check_url = f"{settings_url(workspace['id'], assistant['id'])}/check"
    headers = auth_headers(superadmin["token"])

    not_configured = await client.post(check_url, json={}, headers=headers)
    assert not_configured.status_code == 200
    assert not_configured.json()["ok"] is False
    assert not_configured.json()["status"] == "not_configured"
    assert external_knowledge_client.check_calls == []

    invalid = await client.post(
        check_url,
        json={"url": "ftp://bad", "project_id": RAG_PROJECT, "api_key": RAG_KEY},
        headers=headers,
    )
    assert invalid.status_code == 200
    assert invalid.json()["ok"] is False
    assert invalid.json()["status"] == "invalid_url"
    assert external_knowledge_client.check_calls == []

    await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    overridden = await client.post(
        check_url,
        json={
            "url": "https://override.test/api/v1",
            "project_id": "override-project",
            "api_key": "override-key",
        },
        headers=headers,
    )
    assert overridden.status_code == 200
    assert external_knowledge_client.check_calls[-1] == {
        "base_url": "https://override.test/api/v1",
        "api_key": "override-key",
        "project_id": "override-project",
    }


async def test_rbac_editor_reads_and_cannot_update(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup(client, superadmin)
    editor = await register_and_login(client, email="kb-editor@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    url = settings_url(workspace["id"], assistant["id"])

    read = await client.get(url, headers=auth_headers(editor["token"]))
    assert read.status_code == 200
    update = await client.put(
        url,
        json=update_payload(),
        headers=auth_headers(editor["token"]),
    )
    assert update.status_code == 403
    check = await client.post(
        f"{url}/check",
        json={},
        headers=auth_headers(editor["token"]),
    )
    assert check.status_code == 200


async def test_foreign_assistant_is_not_found(client: AsyncClient, superadmin: dict) -> None:
    workspace, _ = await setup(client, superadmin)
    _, other_assistant = await setup(client, superadmin)
    response = await client.get(
        settings_url(workspace["id"], other_assistant["id"]),
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Ассистент не найден"


def make_transport(
    steps: list[httpx.Response | Exception],
    calls: list[httpx.Request],
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        step = steps[min(len(calls) - 1, len(steps) - 1)]
        if isinstance(step, Exception):
            raise step
        return httpx.Response(
            step.status_code,
            headers=step.headers,
            content=step.content,
            request=request,
        )

    return httpx.MockTransport(handler)


async def test_client_search_sends_key_and_maps_hits() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport(
        [
            httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "source_id": "src-1",
                            "title": "Инструкция",
                            "version": "2",
                            "text": "Текст фрагмента",
                            "score": 0.87,
                            "locator": {"page": 3},
                        }
                    ],
                    "warning": "Индекс обновляется",
                },
            )
        ],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(timeout=3.0, http_client=http_client)
        result = await client.search(
            base_url=f"{RAG_URL}/",
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
            query="вопрос",
            limit=3,
        )

    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert str(request.url) == f"{RAG_URL}/search"
    assert request.headers["X-Api-Key"] == RAG_KEY
    assert json.loads(request.content) == {
        "project_id": RAG_PROJECT,
        "query": "вопрос",
        "limit": 3,
    }
    assert result.warning == "Индекс обновляется"
    [hit] = result.hits
    assert hit.source_id == "src-1"
    assert hit.title == "Инструкция"
    assert hit.version == "2"
    assert hit.text == "Текст фрагмента"
    assert hit.score == 0.87
    assert hit.locator == {"page": 3}


async def test_client_clamps_query_and_limit() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport(
        [httpx.Response(200, json={"hits": []}), httpx.Response(200, json={"hits": []})],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(http_client=http_client)
        await client.search(
            base_url=RAG_URL,
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
            query="x" * 2500,
            limit=100,
        )
        await client.search(
            base_url=RAG_URL,
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
            query="  привет  ",
            limit=0,
        )

    first = json.loads(calls[0].content)
    second = json.loads(calls[1].content)
    assert len(first["query"]) == 2000
    assert first["limit"] == 50
    assert second == {"project_id": RAG_PROJECT, "query": "привет", "limit": 1}


@pytest.mark.parametrize(
    ("step", "status", "message"),
    [
        (
            httpx.Response(401, json={"detail": {"code": "unauthorized"}}),
            "unauthorized",
            "Неверный API-ключ",
        ),
        (
            httpx.Response(404, json={"detail": {"code": "not_found"}}),
            "not_found",
            "Проект не найден",
        ),
        (httpx.Response(500), "unavailable", "Сервис rag-search недоступен"),
        (httpx.ReadTimeout("timeout"), "timeout", "Сервис не ответил вовремя"),
        (httpx.ConnectError("connect"), "unavailable", "Сервис rag-search недоступен"),
    ],
)
async def test_client_search_errors(
    step: httpx.Response | Exception,
    status: str,
    message: str,
) -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([step], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(http_client=http_client)
        with pytest.raises(RagSearchError) as exc_info:
            await client.search(
                base_url=RAG_URL,
                api_key=RAG_KEY,
                project_id=RAG_PROJECT,
                query="вопрос",
                limit=3,
            )
    assert exc_info.value.status == status
    assert str(exc_info.value) == message


async def test_client_search_invalid_url_does_not_call_network() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json={"hits": []})], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(http_client=http_client)
        with pytest.raises(RagSearchError) as exc_info:
            await client.search(
                base_url="ftp://rag.test",
                api_key=RAG_KEY,
                project_id=RAG_PROJECT,
                query="вопрос",
                limit=3,
            )
    assert exc_info.value.status == "invalid_url"
    assert calls == []


async def test_client_search_blocks_rebinding_after_save(
    client: AsyncClient,
    superadmin: dict,
    rag_dns: RagDns,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    rag_dns.answers["rebind.test"] = [RAG_PUBLIC_IP]
    await configure(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        url="https://rebind.test/api/v1",
    )
    rag_dns.answers["rebind.test"] = ["127.0.0.1"]
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json={"hits": []})], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        rag_client = RagSearchClient(http_client=http_client)
        with pytest.raises(RagSearchError) as exc_info:
            await rag_client.search(
                base_url="https://rebind.test/api/v1",
                api_key=RAG_KEY,
                project_id=RAG_PROJECT,
                query="вопрос",
                limit=3,
            )
    assert exc_info.value.status == "invalid_url"
    assert str(exc_info.value) == BLOCKED_ADDRESS_MESSAGE
    assert calls == []


async def test_client_check_connection_blocks_rebinding(rag_dns: RagDns) -> None:
    rag_dns.answers["rebind.test"] = ["10.0.0.5"]
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json={})], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        rag_client = RagSearchClient(http_client=http_client)
        result = await rag_client.check_connection(
            base_url="https://rebind.test/api/v1",
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
        )
    assert result == ExternalCheckResult(
        ok=False,
        status="invalid_url",
        message=BLOCKED_ADDRESS_MESSAGE,
    )
    assert calls == []


async def test_client_search_does_not_follow_redirects(rag_dns: RagDns) -> None:
    calls: list[httpx.Request] = []
    transport = make_transport(
        [
            httpx.Response(302, headers={"Location": "https://redirect.test/search"}),
            httpx.Response(200, json={"hits": []}),
        ],
        calls,
    )
    async with httpx.AsyncClient(transport=transport, follow_redirects=True) as http_client:
        rag_client = RagSearchClient(http_client=http_client)
        with pytest.raises(RagSearchError) as exc_info:
            await rag_client.search(
                base_url=RAG_URL,
                api_key=RAG_KEY,
                project_id=RAG_PROJECT,
                query="вопрос",
                limit=3,
            )
    assert exc_info.value.status == "error"
    assert str(exc_info.value) == "Сервис rag-search вернул перенаправление"
    assert len(calls) == 1


async def test_client_check_connection_treats_redirect_as_error(rag_dns: RagDns) -> None:
    calls: list[httpx.Request] = []
    transport = make_transport(
        [
            httpx.Response(301, headers={"Location": "https://redirect.test/projects/p"}),
            httpx.Response(200, json={}),
        ],
        calls,
    )
    async with httpx.AsyncClient(transport=transport, follow_redirects=True) as http_client:
        rag_client = RagSearchClient(http_client=http_client)
        result = await rag_client.check_connection(
            base_url=RAG_URL,
            api_key=RAG_KEY,
            project_id="project/with slash",
        )
    assert result == ExternalCheckResult(
        ok=False,
        status="error",
        message="Сервис rag-search вернул перенаправление",
    )
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("step", "ok", "status"),
    [
        (httpx.Response(200, json={}), True, "ok"),
        (httpx.Response(401), False, "unauthorized"),
        (httpx.Response(403), False, "unauthorized"),
        (httpx.Response(404), False, "not_found"),
        (httpx.Response(503), False, "unavailable"),
        (httpx.Response(418), False, "error"),
        (httpx.ReadTimeout("timeout"), False, "timeout"),
        (httpx.ConnectError("connect"), False, "unavailable"),
    ],
)
async def test_client_check_connection_statuses(
    step: httpx.Response | Exception,
    ok: bool,
    status: str,
) -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([step], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(http_client=http_client)
        result = await client.check_connection(
            base_url=f"{RAG_URL}/",
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
        )
    assert result.ok is ok
    assert result.status == status
    if status == "unauthorized":
        assert result.message == "Неверный API-ключ"
    elif status == "not_found":
        assert result.message == "Проект не найден"
    elif status == "timeout":
        assert result.message == "Сервис не ответил вовремя"


async def test_client_check_connection_invalid_url_and_encoding() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json={})], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = RagSearchClient(http_client=http_client)
        invalid = await client.check_connection(
            base_url="not a url",
            api_key=RAG_KEY,
            project_id=RAG_PROJECT,
        )
        assert invalid == ExternalCheckResult(
            ok=False,
            status="invalid_url",
            message="Некорректный адрес сервиса rag-search",
        )
        assert calls == []

        encoded = await client.check_connection(
            base_url=RAG_URL,
            api_key=RAG_KEY,
            project_id="project/with slash",
        )
    assert encoded.ok is True
    request = calls[0]
    assert request.method == "GET"
    assert "%2F" in request.url.raw_path.decode()
    assert request.headers["X-Api-Key"] == RAG_KEY


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "opencode_go_base_url": "https://llm.test/v1",
        "opencode_go_api_key": "global-key",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_rag_search_deps_passes_allowed_hosts_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class CapturingClient:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setenv("EXTERNAL_KB_ALLOWED_HOSTS", "Rag.Local, example.com")
    monkeypatch.setattr("app.shared.rag_search.deps.RagSearchClient", CapturingClient)
    get_settings.cache_clear()
    rag_search_deps._rag_search_client.cache_clear()
    try:
        client = rag_search_deps._rag_search_client()
        assert isinstance(client, CapturingClient)
        assert captured["allowed_hosts"] == ["rag.local", "example.com"]
    finally:
        rag_search_deps._rag_search_client.cache_clear()
        get_settings.cache_clear()


def make_assistant(**overrides: Any) -> Assistant:
    values: dict[str, Any] = {
        "name": "Помощник",
        "system_prompt": "",
        "tone": AssistantTone.NEUTRAL,
        "language": AssistantLanguage.RU,
        "strict_mode": False,
        "blocked_topics": [],
    }
    values.update(overrides)
    return Assistant(**values)


def external_assistant(**overrides: Any) -> Assistant:
    values: dict[str, Any] = {
        "external_kb_enabled": True,
        "external_kb_url": RAG_URL,
        "external_kb_project_id": RAG_PROJECT,
        "external_kb_api_key_encrypted": get_cipher().encrypt(RAG_KEY),
    }
    values.update(overrides)
    return make_assistant(**values)


def build(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external: FakeExternalKnowledgeClient | None,
    *,
    settings: Settings | None = None,
) -> ChatPipeline:
    return ChatPipeline(
        settings=settings or make_settings(),
        embedder_factory=lambda api_key: embedder,
        chat_factory=lambda credentials: chat,
        vector_store=vector_store,
        external_knowledge_client=external,
    )


async def pipeline_answer(
    pipeline: ChatPipeline,
    assistant: Assistant,
    question: str = "Сколько идёт доставка?",
):
    return await pipeline.answer(
        assistant=assistant,
        workspace=Workspace(name="Проект"),
        question=question,
    )


def local_result(text: str, score: float, filename: str = "local.txt", page: int = 1):
    return {
        "score": score,
        "payload": {"filename": filename, "page": page, "text": text},
    }


def external_hit(
    text: str,
    score: float,
    *,
    title: str = "Внешний документ",
    source_id: str = "src-1",
    locator: Any = None,
) -> ExternalKnowledgeHit:
    return ExternalKnowledgeHit(
        source_id=source_id,
        title=title,
        version="1",
        text=text,
        score=score,
        locator=locator,
    )


async def test_pipeline_merges_local_and_external_hits(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [local_result("Локальный факт о доставке.", 0.91)]
    external_knowledge_client.hits = [
        external_hit("Внешний факт с низким score.", 0.7, title="Низкий", source_id="low"),
        external_hit("Внешний факт о возврате.", 0.91234, title="Высокий", locator={"page": 4}),
    ]
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    assert [
        (source.filename, source.page, source.score, source.origin) for source in answer.sources
    ] == [
        ("local.txt", 1, 0.91, "local"),
        ("Высокий", 4, 0.9123, "external"),
        ("Низкий", None, 0.7, "external"),
    ]
    assert answer.fallback is False
    prompt = chat.messages[-1][0]["content"]
    assert "Локальный факт о доставке." in prompt
    assert "Внешний факт о возврате." in prompt
    assert prompt.index("Локальный факт") < prompt.index("Внешний факт о возврате")
    call = external_knowledge_client.search_calls[-1]
    assert call == {
        "base_url": RAG_URL,
        "api_key": RAG_KEY,
        "project_id": RAG_PROJECT,
        "query": "Сколько идёт доставка?",
        "limit": 6,
    }


async def test_pipeline_searches_local_and_external_concurrently(
    chat: FakeChat,
    vector_store: FakeVectorStore,
) -> None:
    """Локальный поиск и внешний клиент стартуют параллельно, а не по очереди."""
    local_started = asyncio.Event()
    external_started = asyncio.Event()

    class WaitingEmbedder(FakeEmbedder):
        async def embed_texts(self, texts: list[str]) -> list[list[float]]:
            local_started.set()
            await external_started.wait()
            return await super().embed_texts(texts)

    class WaitingExternalKnowledgeClient(FakeExternalKnowledgeClient):
        async def search(
            self,
            *,
            base_url: str,
            api_key: str,
            project_id: str,
            query: str,
            limit: int,
        ):
            external_started.set()
            await local_started.wait()
            return await super().search(
                base_url=base_url,
                api_key=api_key,
                project_id=project_id,
                query=query,
                limit=limit,
            )

    embedder = WaitingEmbedder()
    external_client = WaitingExternalKnowledgeClient()
    vector_store.search_results = [local_result("Локальный ответ.", 0.9)]
    external_client.hits = [external_hit("Внешний ответ.", 0.8)]
    chat.answer = "Готовый ответ."
    pipeline = build(chat, embedder, vector_store, external_client)

    answer = await asyncio.wait_for(
        pipeline_answer(pipeline, external_assistant()),
        timeout=2.0,
    )

    assert answer.answer == "Готовый ответ."
    assert [source.origin for source in answer.sources] == ["local", "external"]
    assert local_started.is_set()
    assert external_started.is_set()


async def test_pipeline_deduplicates_fragments_keeping_local(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [local_result("Доставка занимает 2–5 дней.", 0.9)]
    external_knowledge_client.hits = [
        external_hit("  доставка   занимает\n2–5 дней. ", 0.99, title="Дубль"),
        external_hit("Уникальный внешний текст.", 0.8, title="Уникальный"),
    ]
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    prompt = chat.messages[-1][0]["content"]
    assert "доставка   занимает" not in prompt
    assert "Уникальный внешний текст." in prompt
    assert [source.filename for source in answer.sources] == ["local.txt", "Уникальный"]
    assert [source.origin for source in answer.sources] == ["local", "external"]


async def test_pipeline_deduplicates_sources_by_filename_and_page(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    """Повтор источника по (filename, page) даёт один пункт с максимальным score."""
    vector_store.search_results = [
        local_result("Первый локальный фрагмент.", 0.9, filename="shared.txt", page=2),
        local_result("Второй локальный фрагмент.", 0.8, filename="other.txt", page=1),
    ]
    external_knowledge_client.hits = [
        external_hit(
            "Внешний фрагмент того же источника.",
            0.7,
            title="shared.txt",
            source_id="shared",
            locator={"page": 2},
        ),
        external_hit(
            "Уникальный внешний фрагмент.",
            0.95,
            title="external.txt",
            source_id="external",
            locator={"page": 5},
        ),
    ]
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    assert [
        (source.filename, source.page, source.score, source.origin) for source in answer.sources
    ] == [
        ("shared.txt", 2, 0.9, "local"),
        ("other.txt", 1, 0.8, "local"),
        ("external.txt", 5, 0.95, "external"),
    ]
    assert sum(1 for source in answer.sources if source.filename == "shared.txt") == 1
    assert [source.origin for source in answer.sources] == ["local", "local", "external"]


async def test_pipeline_limits_total_fragments(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [
        local_result("Локальный один.", 0.9, filename="l1.txt"),
        local_result("Локальный два.", 0.8, filename="l2.txt"),
    ]
    external_knowledge_client.hits = [
        external_hit("Внешний один.", 0.95, title="e1"),
        external_hit("Внешний два.", 0.85, title="e2"),
        external_hit("Внешний три.", 0.75, title="e3"),
        external_hit("Внешний четыре.", 0.65, title="e4"),
    ]
    pipeline = build(
        chat,
        embedder,
        vector_store,
        external_knowledge_client,
        settings=make_settings(rag_top_k=2),
    )

    answer = await pipeline_answer(pipeline, external_assistant())

    prompt = chat.messages[-1][0]["content"]
    assert "Локальный один." in prompt
    assert "Локальный два." in prompt
    assert "Внешний один." in prompt
    assert "Внешний два." in prompt
    assert "Внешний три." not in prompt
    assert "Внешний четыре." not in prompt
    assert len(answer.sources) == 4
    assert external_knowledge_client.search_calls[-1]["limit"] == 2


async def test_pipeline_disabled_external_keeps_old_behaviour(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [local_result("Низкий локальный факт.", 0.2)]
    external_knowledge_client.hits = [external_hit("Не должен попасть.", 0.99)]
    assistant = external_assistant(external_kb_enabled=False)
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, assistant)

    assert external_knowledge_client.search_calls == []
    assert answer.fallback is True
    assert [source.origin for source in answer.sources] == ["local"]
    prompt = chat.messages[-1][0]["content"]
    assert "Низкий локальный факт." in prompt
    assert "Не должен попасть." not in prompt


@pytest.mark.parametrize(
    "error",
    [
        RagSearchError("unavailable", "Сервис rag-search недоступен"),
        RagSearchError("timeout", "Сервис не ответил вовремя"),
        TimeoutError("timeout"),
    ],
)
async def test_pipeline_external_error_keeps_local(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    vector_store.search_results = [local_result("Локальный ответ.", 0.9)]
    external_knowledge_client.error = error
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.chat.pipeline"):
        answer = await pipeline_answer(pipeline, external_assistant())

    assert answer.fallback is False
    assert [source.filename for source in answer.sources] == ["local.txt"]
    prompt = chat.messages[-1][0]["content"]
    assert "Локальный ответ." in prompt
    assert "недоступна" in caplog.text
    assert RAG_KEY not in caplog.text


@pytest.mark.parametrize("failure", ["vector", "embedder"])
async def test_pipeline_local_error_keeps_external(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
    failure: str,
) -> None:
    if failure == "vector":
        vector_store.error = RuntimeError("qdrant down")
    else:
        embedder.error = RuntimeError("embedder down")
    external_knowledge_client.hits = [external_hit("Внешний ответ.", 0.8, title="Внешний")]
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    assert answer.fallback is False
    assert [(source.filename, source.origin) for source in answer.sources] == [
        ("Внешний", "external")
    ]
    prompt = chat.messages[-1][0]["content"]
    assert "Внешний ответ." in prompt


async def test_pipeline_empty_external_uses_local_fallback(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [local_result("Слабый локальный факт.", 0.2)]
    external_knowledge_client.hits = []
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    assert answer.fallback is True
    assert [source.origin for source in answer.sources] == ["local"]
    prompt = chat.messages[-1][0]["content"]
    assert "Слабый локальный факт." in prompt


async def test_pipeline_external_present_clears_fallback(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    vector_store.search_results = [local_result("Слабый локальный факт.", 0.2)]
    external_knowledge_client.hits = [external_hit("Внешний точный ответ.", 0.8)]
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    answer = await pipeline_answer(pipeline, external_assistant())

    assert answer.fallback is False
    assert [source.origin for source in answer.sources] == ["local", "external"]
    prompt = chat.messages[-1][0]["content"]
    assert "Слабый локальный факт." in prompt
    assert "Внешний точный ответ." in prompt
    assert "Точного ответа в базе нет" not in prompt


async def test_pipeline_maps_locator_pages_and_filenames(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    cases = [
        ({"page": 3}, "Док 3"),
        ({"page_number": "4"}, "Док 4"),
        ({"страница": 5}, "Док 5"),
        ("page: 6", "Док 6"),
        ("p. 7", "Док 7"),
        ("стр. 8", "Док 8"),
        ("стр.9", "Док 9"),
        ('{"page": 10}', "Док 10"),
        (None, "Док без страницы"),
    ]
    external_knowledge_client.hits = [
        external_hit(
            f"Текст {index}",
            0.5,
            title=title,
            source_id=f"src-{index}",
            locator=locator,
        )
        for index, (locator, title) in enumerate(cases, start=1)
    ]
    external_knowledge_client.hits.extend(
        [
            external_hit("Текст по source_id", 0.4, title=" ", source_id="source-only"),
            external_hit("Текст без названия", 0.3, title="", source_id=""),
        ]
    )
    pipeline = build(
        chat,
        embedder,
        vector_store,
        external_knowledge_client,
        settings=make_settings(rag_top_k=20),
    )

    answer = await pipeline_answer(pipeline, external_assistant())

    assert [source.page for source in answer.sources[:9]] == [3, 4, 5, 6, 7, 8, 9, 10, None]
    assert [source.filename for source in answer.sources[-2:]] == [
        "source-only",
        "Внешняя база знаний",
    ]
    assert all(source.origin == "external" for source in answer.sources)


async def test_pipeline_logs_warning_and_skips_empty_warning(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    vector_store.search_results = []
    external_knowledge_client.hits = [external_hit("Внешний текст.", 0.8)]
    external_knowledge_client.warning = "Индекс обновляется"
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.chat.pipeline"):
        await pipeline_answer(pipeline, external_assistant())
    assert "Индекс обновляется" in caplog.text

    caplog.clear()
    external_knowledge_client.warning = ""
    with caplog.at_level(logging.WARNING, logger="app.modules.chat.pipeline"):
        await pipeline_answer(pipeline, external_assistant())
    assert "Индекс обновляется" not in caplog.text


async def test_pipeline_broken_key_disables_external(
    chat: FakeChat,
    embedder: FakeEmbedder,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    vector_store.search_results = [local_result("Локальный ответ.", 0.9)]
    assistant = external_assistant(external_kb_api_key_encrypted="broken-token")
    pipeline = build(chat, embedder, vector_store, external_knowledge_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.chat.pipeline"):
        answer = await pipeline_answer(pipeline, assistant)

    assert external_knowledge_client.search_calls == []
    assert [source.origin for source in answer.sources] == ["local"]
    assert "не удалось расшифровать" in caplog.text
    assert "broken-token" not in caplog.text


async def test_test_chat_uses_external_knowledge_route(
    client: AsyncClient,
    superadmin: dict,
    chat: FakeChat,
    vector_store: FakeVectorStore,
    external_knowledge_client: FakeExternalKnowledgeClient,
) -> None:
    workspace, assistant = await setup(client, superadmin)
    await configure(client, superadmin["token"], workspace["id"], assistant["id"])
    vector_store.search_results = [local_result("Локальный факт.", 0.9)]
    external_knowledge_client.hits = [external_hit("Внешний факт.", 0.8)]
    chat.answer = "Готовый ответ."

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-chat",
        json={"message": "Вопрос"},
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [source["origin"] for source in body["sources"]] == ["local", "external"]
    assert external_knowledge_client.search_calls[-1]["api_key"] == RAG_KEY
    prompt = chat.messages[-1][0]["content"]
    assert "Локальный факт." in prompt
    assert "Внешний факт." in prompt
