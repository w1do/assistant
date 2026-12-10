"""Разбор картинок через LLM: тело запроса, data-URL изображений и пустой ответ."""

import base64
import json

import httpx
import pytest

from app.core.errors import LLMProviderError
from app.shared.llm.base import ImagePart
from app.shared.llm.client import OpenCodeGoClient

BASE_URL = "https://llm.test/v1"
API_KEY = "test-key"
JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\npng-bytes"


def completion_transport(
    requests: list[httpx.Request], *, content: str = '{"is_receipt": true}'
) -> httpx.MockTransport:
    """Мок-транспорт: запоминает запросы и отвечает ответом модели."""

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        )

    return httpx.MockTransport(handler)


async def test_chat_vision_sends_images_as_data_urls() -> None:
    """Картинки уходят в user-сообщение как data-URL, текст — первым блоком."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=completion_transport(requests)) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        answer = await client.chat_vision(
            system="Ты проверяешь чек.",
            text="Проверь чек об оплате.",
            images=[
                ImagePart(data=JPEG, mime_type="image/jpeg"),
                ImagePart(data=PNG, mime_type="image/png"),
            ],
            model="vision-model",
        )

    assert answer == '{"is_receipt": true}'
    request = requests[0]
    assert request.url.path.endswith("/chat/completions")
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    payload = json.loads(request.content)
    assert payload["model"] == "vision-model"
    assert payload["messages"][0] == {"role": "system", "content": "Ты проверяешь чек."}

    user = payload["messages"][1]
    assert user["role"] == "user"
    text_part, jpeg_part, png_part = user["content"]
    assert text_part == {"type": "text", "text": "Проверь чек об оплате."}
    assert jpeg_part["type"] == "image_url"
    assert png_part["type"] == "image_url"
    assert jpeg_part["image_url"]["url"] == (
        f"data:image/jpeg;base64,{base64.b64encode(JPEG).decode('ascii')}"
    )
    assert png_part["image_url"]["url"] == (
        f"data:image/png;base64,{base64.b64encode(PNG).decode('ascii')}"
    )


async def test_chat_vision_passes_max_tokens() -> None:
    """По умолчанию лимит ответа 800 токенов, явное значение передаётся как есть."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=completion_transport(requests)) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        await client.chat_vision(
            system="system",
            text="text",
            images=[ImagePart(data=JPEG, mime_type="image/jpeg")],
            model="vision-model",
        )
        await client.chat_vision(
            system="system",
            text="text",
            images=[ImagePart(data=JPEG, mime_type="image/jpeg")],
            model="vision-model",
            max_tokens=1500,
        )

    assert json.loads(requests[0].content)["max_tokens"] == 800
    assert json.loads(requests[1].content)["max_tokens"] == 1500


async def test_chat_vision_empty_content_is_error() -> None:
    """Пустой content — брак модели: вызывающий код получает доменную ошибку."""
    requests: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=completion_transport(requests, content="")
    ) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        with pytest.raises(LLMProviderError):
            await client.chat_vision(
                system="system",
                text="text",
                images=[ImagePart(data=JPEG, mime_type="image/jpeg")],
                model="vision-model",
            )


async def test_chat_vision_provider_error_status() -> None:
    """Ошибка провайдера становится доменной, а не httpx-исключением."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad request"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        with pytest.raises(LLMProviderError):
            await client.chat_vision(
                system="system",
                text="text",
                images=[ImagePart(data=JPEG, mime_type="image/jpeg")],
                model="vision-model",
            )
