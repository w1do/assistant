"""База знаний: загрузка, лимиты, парсинг, индексация, удаление и RBAC."""

import asyncio
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from docx import Document as DocxDocument
from httpx import AsyncClient
from pypdf import PdfWriter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.knowledge.chunking import chunk_pages
from app.modules.knowledge.models import Document
from app.modules.knowledge.parsers.base import ParsedPage
from tests.conftest import (
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)

TXT_CONTENT = (
    "Наша компания доставляет заказы по всей России. "
    "Срок доставки — от двух до пяти рабочих дней. "
    "Оплата возможна картой или при получении."
)


@pytest.fixture(autouse=True)
def llm_configured(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-global-key")
    get_settings.cache_clear()
    yield


def make_docx(text: str) -> bytes:
    document = DocxDocument()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_pdf(text: str) -> bytes:
    """Минимальный валидный PDF с одной страницей текста (без внешних библиотек)."""
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref_position = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_position}\n%%EOF\n"
    ).encode()
    return bytes(output)


def make_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret-password")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


async def setup_assistant(client: AsyncClient, superadmin: dict) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "База знаний")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Помощник"
    )
    return workspace, assistant


async def upload(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    assistant_id: str,
    files: list[tuple[str, bytes, str]],
):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/documents",
        headers=auth_headers(token),
        files=[("files", (name, data, content_type)) for name, data, content_type in files],
    )


async def test_upload_txt_is_indexed(
    client: AsyncClient, superadmin: dict, vector_store, embedder
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    response = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("kb.txt", TXT_CONTENT.encode(), "text/plain")],
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert len(created) == 1
    assert created[0]["filename"] == "kb.txt"
    assert created[0]["ext"] == "txt"

    document = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{created[0]['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    body = document.json()
    assert body["status"] == "ready"
    assert body["progress"] == 100
    assert body["chunks_count"] >= 1
    assert body["error_message"] is None

    assert embedder.calls
    assert vector_store.collections[str(UUID(workspace["id"]))] == embedder.dim
    assert vector_store.points
    payload = vector_store.points[0].payload
    assert payload["assistant_id"] == assistant["id"]
    assert payload["document_id"] == created[0]["id"]
    assert payload["filename"] == "kb.txt"
    assert payload["file_type"] == "txt"
    assert payload["page"] == 1
    assert payload["text"]


async def test_upload_md_docx_pdf(client: AsyncClient, superadmin: dict, vector_store) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    response = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [
            ("guide.md", b"# Guide\n\nStep one.\n\nStep two.", "text/markdown"),
            (
                "policy.docx",
                make_docx("Политика возврата: 14 дней с момента покупки."),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            (
                "about.pdf",
                make_pdf("Shipping takes two to five business days."),
                "application/pdf",
            ),
        ],
    )
    assert response.status_code == 201, response.text
    assert len(response.json()) == 3

    for item in response.json():
        detail = await client.get(
            f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
            f"/documents/{item['id']}",
            headers=auth_headers(superadmin["token"]),
        )
        assert detail.json()["status"] == "ready", detail.text
        assert detail.json()["chunks_count"] >= 1

    assert len(vector_store.points) >= 3


async def test_upload_rejects_unsupported_and_broken(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/documents"

    unsupported = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("virus.exe", b"MZ\x00\x00", "application/octet-stream")],
    )
    assert unsupported.status_code == 400
    assert unsupported.json()["error"]["code"] == "unsupported_file"

    broken = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")],
    )
    assert broken.status_code == 400
    assert broken.json()["error"]["code"] == "file_corrupted"

    encrypted = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("secret.pdf", make_encrypted_pdf(), "application/pdf")],
    )
    assert encrypted.status_code == 400
    assert encrypted.json()["error"]["code"] == "file_corrupted"
    assert "паролем" in encrypted.json()["error"]["message"].lower()

    empty = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("empty.txt", b"", "text/plain")],
    )
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "file_corrupted"

    too_large = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("huge.txt", b"a" * (20 * 1024 * 1024 + 1), "text/plain")],
    )
    assert too_large.status_code == 400
    assert too_large.json()["error"]["code"] == "file_too_large"

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert listing.json() == []


async def test_documents_limit(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    files = [
        (f"doc-{index}.txt", f"Текст документа номер {index}".encode(), "text/plain")
        for index in range(20)
    ]
    response = await upload(client, superadmin["token"], workspace["id"], assistant["id"], files)
    assert response.status_code == 201, response.text
    assert len(response.json()) == 20

    extra = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("doc-21.txt", b"Still too many", "text/plain")],
    )
    assert extra.status_code == 409
    assert extra.json()["error"]["code"] == "documents_limit_reached"


async def test_delete_document_removes_points_and_file(
    client: AsyncClient,
    superadmin: dict,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    uploaded = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("delete-me.txt", TXT_CONTENT.encode(), "text/plain")],
    )
    document = uploaded.json()[0]
    async with session_factory() as session:
        stored = await session.get(Document, UUID(document["id"]))
        assert stored is not None
        storage_path = stored.storage_path
    assert await asyncio.to_thread(Path(storage_path).exists)
    assert vector_store.points

    deleted = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{document['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 204
    assert vector_store.points == []
    assert (str(UUID(workspace["id"])), document["id"]) in [
        (ws, doc) for ws, doc in vector_store.deleted_documents
    ]
    assert not await asyncio.to_thread(Path(storage_path).exists)

    missing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{document['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert missing.status_code == 404


async def test_reindex_enqueues_job(
    client: AsyncClient, superadmin: dict, job_queue, vector_store
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    uploaded = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("reindex.txt", TXT_CONTENT.encode(), "text/plain")],
    )
    document_id = uploaded.json()[0]["id"]
    assert len(job_queue.jobs("index_document")) == 1

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{document_id}/reindex",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 202, response.text
    assert len(job_queue.jobs("index_document")) == 2
    assert (str(UUID(workspace["id"])), document_id) in [
        (ws, doc) for ws, doc in vector_store.deleted_documents
    ]

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{document_id}",
        headers=auth_headers(superadmin["token"]),
    )
    assert detail.json()["status"] == "ready"


async def test_llm_not_configured_marks_error(
    client: AsyncClient, superadmin: dict, job_queue, monkeypatch
) -> None:
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    get_settings.cache_clear()
    workspace, assistant = await setup_assistant(client, superadmin)
    uploaded = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        assistant["id"],
        [("no-llm.txt", TXT_CONTENT.encode(), "text/plain")],
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()[0]["id"]

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/documents/{document_id}",
        headers=auth_headers(superadmin["token"]),
    )
    body = detail.json()
    assert body["status"] == "error"
    assert "LLM не настроен" in body["error_message"]
    assert job_queue.errors


async def test_editor_can_upload_outsider_cannot(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="knowledge-editor@example.com")
    outsider = await register_and_login(client, email="knowledge-outsider@example.com")
    workspace, assistant = await setup_assistant(client, superadmin)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )

    allowed = await upload(
        client,
        editor["token"],
        workspace["id"],
        assistant["id"],
        [("editor.txt", b"Editor can upload documents.", "text/plain")],
    )
    assert allowed.status_code == 201, allowed.text

    denied = await upload(
        client,
        outsider["token"],
        workspace["id"],
        assistant["id"],
        [("outsider.txt", b"Nope", "text/plain")],
    )
    assert denied.status_code == 403

    listing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/documents",
        headers=auth_headers(outsider["token"]),
    )
    assert listing.status_code == 403


async def test_document_of_other_assistant_is_404(client: AsyncClient, superadmin: dict) -> None:
    workspace, first = await setup_assistant(client, superadmin)
    second = await create_assistant(client, superadmin["token"], workspace["id"], name="Второй")
    uploaded = await upload(
        client,
        superadmin["token"],
        workspace["id"],
        first["id"],
        [("first.txt", b"Only for first assistant", "text/plain")],
    )
    document_id = uploaded.json()[0]["id"]

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{second['id']}/documents/{document_id}",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 404

    unknown = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{uuid4()}/documents",
        headers=auth_headers(superadmin["token"]),
    )
    assert unknown.status_code == 404


def test_chunking_overlaps_and_keeps_order() -> None:
    text = " ".join(f"Предложение номер {index}." for index in range(400))
    chunks = chunk_pages([ParsedPage(page=3, text=text)], max_chars=1000, overlap_ratio=0.15)
    assert len(chunks) > 1
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))
    assert all(len(chunk.text) <= 1100 for chunk in chunks)
    assert all(chunk.page == 3 for chunk in chunks)
