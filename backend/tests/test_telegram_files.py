"""Файлы Telegram: getFile, скачивание с лимитом, отправка фото и документа."""

import json

import httpx
import pytest

from app.core.errors import FileTooLargeError, TelegramError
from app.modules.telegram.client import TelegramClient

BASE_URL = "https://telegram.test"
TOKEN = "123456:VALID_TEST_TOKEN"
FILE_ID = "photo-file-id"
FILE_PATH = "photos/file_1.jpg"
PHOTO_BYTES = b"\xff\xd8\xff\xe0photo"


def api_transport(
    requests: list[httpx.Request],
) -> httpx.MockTransport:
    """Мок Bot API: getFile отдаёт путь, скачивание — байты, остальное — ok."""

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/getFile"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "file_id": FILE_ID,
                        "file_path": FILE_PATH,
                        "file_size": len(PHOTO_BYTES),
                    },
                },
            )
        if "/file/bot" in request.url.path:
            return httpx.Response(200, content=PHOTO_BYTES)
        return httpx.Response(200, json={"ok": True, "result": True})

    return httpx.MockTransport(handler)


async def test_get_file_returns_path() -> None:
    """getFile ходит в /bot<token>/getFile и отдаёт result с путём файла."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=api_transport(requests)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        result = await client.get_file(FILE_ID)

    assert result["file_path"] == FILE_PATH
    assert result["file_size"] == len(PHOTO_BYTES)
    assert str(requests[0].url) == f"{BASE_URL}/bot{TOKEN}/getFile"
    assert json.loads(requests[0].content) == {"file_id": FILE_ID}


async def test_download_file_returns_bytes() -> None:
    """Скачивание идёт по /file/bot<token>/<file_path> и возвращает содержимое."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=api_transport(requests)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        content = await client.download_file(FILE_PATH)

    assert content == PHOTO_BYTES
    assert str(requests[0].url) == f"{BASE_URL}/file/bot{TOKEN}/{FILE_PATH}"


async def test_download_file_limit_is_domain_error() -> None:
    """Файл больше max_bytes не возвращается, а падает доменной ошибкой."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=api_transport(requests)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        with pytest.raises(FileTooLargeError):
            await client.download_file(FILE_PATH, max_bytes=4)


async def test_download_file_failure_is_domain_error() -> None:
    """Недоступный файл отдаётся как TelegramError, без httpx-исключения."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"ok": False, "description": "Not Found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        with pytest.raises(TelegramError):
            await client.download_file(FILE_PATH)


async def test_send_photo_payload() -> None:
    """sendPhoto передаёт file_id, подпись и клавиатуру."""
    requests: list[httpx.Request] = []
    markup = {"inline_keyboard": [[{"text": "Готово", "callback_data": "mod:booking:x"}]]}
    async with httpx.AsyncClient(transport=api_transport(requests)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        await client.send_photo(42, FILE_ID, caption="Спасибо!", reply_markup=markup)

    assert str(requests[0].url) == f"{BASE_URL}/bot{TOKEN}/sendPhoto"
    assert json.loads(requests[0].content) == {
        "chat_id": 42,
        "photo": FILE_ID,
        "caption": "Спасибо!",
        "reply_markup": markup,
    }


async def test_send_document_payload() -> None:
    """sendDocument передаёт file_id и подпись; без клавиатуры лишнего поля нет."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=api_transport(requests)) as http_client:
        client = TelegramClient(TOKEN, base_url=BASE_URL, http_client=http_client)
        await client.send_document(42, FILE_ID, caption="Чек принят")

    assert str(requests[0].url) == f"{BASE_URL}/bot{TOKEN}/sendDocument"
    assert json.loads(requests[0].content) == {
        "chat_id": 42,
        "document": FILE_ID,
        "caption": "Чек принят",
    }
