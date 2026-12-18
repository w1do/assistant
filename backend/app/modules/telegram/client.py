"""HTTP-клиент Telegram Bot API без утечки токена в логи и исключения."""

import asyncio
import logging
import random
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.errors import FileTooLargeError, InvalidBotTokenError, TelegramError
from app.modules.telegram.formatting import (
    html_to_plain,
    markdown_to_telegram_html,
    split_message_html,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
DEFAULT_RETRY_SECONDS = 1.0
MAX_RETRY_SECONDS = 30.0
RETRY_BACKOFF_JITTER = 0.5
# Потолок скачивания: чек или скриншот укладываются, а бот не тянет гигабайты.
DEFAULT_MAX_FILE_BYTES = 10 * 1024 * 1024
PARSE_ENTITIES_MARKER = "can't parse entities"


@dataclass(frozen=True)
class BotInfo:
    bot_id: int
    username: str


@dataclass(frozen=True)
class WebhookInfo:
    """Ответ getWebhookInfo: адрес регистрации, очередь апдейтов и последняя ошибка доставки."""

    url: str | None
    pending_update_count: int
    last_error_message: str | None
    last_error_date: int | None
    allowed_updates: list[str] | None


class TelegramClientProtocol(Protocol):
    """Интерфейс клиента Bot API: подменяется в зависимостях и тестах."""

    async def get_me(self) -> BotInfo: ...

    async def set_webhook(
        self,
        url: str,
        *,
        secret_token: str,
        allowed_updates: list[str] | None = None,
    ) -> bool: ...

    async def delete_webhook(self) -> bool: ...

    async def get_webhook_info(self) -> WebhookInfo: ...

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    async def edit_message_reply_markup(
        self, chat_id: int, message_id: int, *, reply_markup: dict[str, Any] | None = None
    ) -> dict[str, Any]: ...

    async def answer_callback_query(
        self, callback_query_id: str, text: str | None = None
    ) -> dict[str, Any]: ...

    async def send_chat_action(self, chat_id: int, action: str = "typing") -> dict[str, Any]: ...

    async def get_file(self, file_id: str) -> dict[str, Any]: ...

    async def download_file(
        self, file_path: str, *, max_bytes: int = DEFAULT_MAX_FILE_BYTES
    ) -> bytes: ...

    async def send_photo(
        self,
        chat_id: int,
        photo: str,
        *,
        caption: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    async def send_document(
        self,
        chat_id: int,
        document: str,
        *,
        caption: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _backoff_delay(attempt: int) -> float:
    base = min(DEFAULT_RETRY_SECONDS * 2 ** (attempt - 1), MAX_RETRY_SECONDS)
    return base + random.uniform(0.0, base * RETRY_BACKOFF_JITTER)


class TelegramClient:
    """Минимальный набор методов Bot API с ретраями на 429/5xx."""

    def __init__(
        self,
        token: str,
        *,
        base_url: str | None = None,
        timeout: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._token = token
        self._base_url = (base_url or get_settings().telegram_api_base_url).rstrip("/")
        self._timeout = timeout
        self._http_client = http_client

    def _url(self, method: str) -> str:
        return f"{self._base_url}/bot{self._token}/{method}"

    async def _send(self, method: str, payload: dict[str, Any]) -> httpx.Response:
        if self._http_client is not None:
            return await self._http_client.post(
                self._url(method), json=payload, timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.post(self._url(method), json=payload)

    def _redact(self, text: str) -> str:
        if not self._token:
            return text
        return text.replace(self._token, "***")

    async def _call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        body = payload or {}
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = await self._send(method, body)
            except httpx.InvalidURL:
                logger.warning("Telegram API: некорректный адрес метода %s", method)
                raise TelegramError() from None
            except (httpx.HTTPError, httpx.StreamError):
                logger.warning("Telegram API: сетевая ошибка в методе %s", method)
                if attempt == MAX_ATTEMPTS:
                    raise TelegramError() from None
                await asyncio.sleep(_backoff_delay(attempt))
                continue

            data = self._parse(response)
            if response.status_code == 200 and data.get("ok", False):
                return data.get("result")

            description = self._redact(str(data.get("description", "")))
            if "unauthorized" in description.lower():
                raise InvalidBotTokenError() from None
            if response.status_code in RETRYABLE_STATUSES and attempt < MAX_ATTEMPTS:
                delay = self._retry_delay(response, data)
                if delay is None:
                    logger.warning(
                        "Telegram API: %s, ожидание дольше %d с, повтор метода %s отменён",
                        response.status_code,
                        int(MAX_RETRY_SECONDS),
                        method,
                    )
                    raise TelegramError(description[:300] or None) from None
                logger.warning(
                    "Telegram API: %s, повтор метода %s через %.1f с",
                    response.status_code,
                    method,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            logger.warning(
                "Telegram API: метод %s завершился статусом %s", method, response.status_code
            )
            raise TelegramError(description[:300] or None) from None
        raise TelegramError()

    @staticmethod
    def _parse(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _retry_delay(response: httpx.Response, data: dict[str, Any]) -> float | None:
        raw: Any = None
        parameters = data.get("parameters")
        if isinstance(parameters, dict):
            raw = parameters.get("retry_after")
        if raw is None:
            raw = response.headers.get("Retry-After")
        if raw is None:
            return DEFAULT_RETRY_SECONDS
        try:
            delay = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_RETRY_SECONDS
        if delay > MAX_RETRY_SECONDS:
            return None
        return max(0.0, delay)

    async def get_me(self) -> BotInfo:
        result = await self._call("getMe")
        return BotInfo(bot_id=int(result["id"]), username=str(result.get("username", "")))

    async def set_webhook(
        self,
        url: str,
        *,
        secret_token: str,
        allowed_updates: list[str] | None = None,
    ) -> bool:
        payload: dict[str, Any] = {
            "url": url,
            "secret_token": secret_token,
            "drop_pending_updates": False,
        }
        if allowed_updates:
            payload["allowed_updates"] = allowed_updates
        await self._call("setWebhook", payload)
        return True

    async def delete_webhook(self) -> bool:
        await self._call("deleteWebhook", {"drop_pending_updates": False})
        return True

    async def get_webhook_info(self) -> WebhookInfo:
        """Текущая регистрация webhook по данным Telegram (getWebhookInfo)."""
        result = await self._call("getWebhookInfo")
        data = result if isinstance(result, dict) else {}
        url = data.get("url")
        last_error_message = data.get("last_error_message")
        allowed_updates = data.get("allowed_updates")
        return WebhookInfo(
            url=str(url) if isinstance(url, str) and url else None,
            pending_update_count=_to_int(data.get("pending_update_count")) or 0,
            last_error_message=str(last_error_message) if last_error_message else None,
            last_error_date=_to_int(data.get("last_error_date")),
            allowed_updates=(
                [str(item) for item in allowed_updates]
                if isinstance(allowed_updates, list)
                else None
            ),
        )

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Отправляет markdown как HTML Bot API; длинный текст — несколькими сообщениями.

        Клавиатура сценария крепится к последней части, иначе она повиснет на обрезке.
        """
        parts = split_message_html(markdown_to_telegram_html(text))
        result: dict[str, Any] = {}
        for index, part in enumerate(parts):
            markup = reply_markup if index == len(parts) - 1 else None
            answer = await self._send_html_part(chat_id, part, markup)
            result = answer if isinstance(answer, dict) else {}
        return result

    async def _send_html_part(
        self, chat_id: int, html_text: str, reply_markup: dict[str, Any] | None = None
    ) -> Any:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": html_text,
            "parse_mode": "HTML",
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            return await self._call("sendMessage", payload)
        except TelegramError as exc:
            if PARSE_ENTITIES_MARKER not in exc.message.lower():
                raise
        logger.warning(
            "Telegram API: разметка не разобрана в чате %s, повтор без parse_mode", chat_id
        )
        return await self._call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": html_to_plain(html_text),
                **({"reply_markup": reply_markup} if reply_markup is not None else {}),
            },
        )

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Правит текст отправленного сообщения; разметка — как у `send_message`."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": markdown_to_telegram_html(text),
            "parse_mode": "HTML",
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            result = await self._call("editMessageText", payload)
        except TelegramError as exc:
            if PARSE_ENTITIES_MARKER not in exc.message.lower():
                raise
            logger.warning("Telegram API: разметка не разобрана при правке в чате %s", chat_id)
            plain = {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": html_to_plain(payload["text"]),
            }
            if reply_markup is not None:
                plain["reply_markup"] = reply_markup
            result = await self._call("editMessageText", plain)
        return result if isinstance(result, dict) else {}

    async def edit_message_reply_markup(
        self, chat_id: int, message_id: int, *, reply_markup: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Убирает или меняет кнопки у отправленного сообщения."""
        payload: dict[str, Any] = {"chat_id": chat_id, "message_id": message_id}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = await self._call("editMessageReplyMarkup", payload)
        return result if isinstance(result, dict) else {}

    async def answer_callback_query(
        self, callback_query_id: str, text: str | None = None
    ) -> dict[str, Any]:
        """Гасит индикатор загрузки и ошибку Telegram «query is too old» не поднимает."""
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        result = await self._call("answerCallbackQuery", payload)
        return result if isinstance(result, dict) else {}

    async def send_chat_action(self, chat_id: int, action: str = "typing") -> dict[str, Any]:
        return await self._call("sendChatAction", {"chat_id": chat_id, "action": action})

    async def get_file(self, file_id: str) -> dict[str, Any]:
        """Метаданные файла по `file_id`: `file_path` для скачивания и `file_size`."""
        result = await self._call("getFile", {"file_id": file_id})
        return result if isinstance(result, dict) else {}

    async def download_file(
        self, file_path: str, *, max_bytes: int = DEFAULT_MAX_FILE_BYTES
    ) -> bytes:
        """Скачивает файл бота по `file_path` из `get_file`.

        Размер проверяется после загрузки: Bot API не отдаёт поток частями, а файл
        больше `max_bytes` бесполезен вызывающему — это доменная ошибка.
        """
        url = f"{self._base_url}/file/bot{self._token}/{file_path.lstrip('/')}"
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                if self._http_client is not None:
                    response = await self._http_client.get(url, timeout=self._timeout)
                else:
                    async with httpx.AsyncClient(timeout=self._timeout) as client:
                        response = await client.get(url)
            except httpx.InvalidURL:
                logger.warning("Telegram API: некорректный адрес скачивания файла")
                raise TelegramError() from None
            except (httpx.HTTPError, httpx.StreamError):
                logger.warning("Telegram API: сетевая ошибка при скачивании файла")
                if attempt == MAX_ATTEMPTS:
                    raise TelegramError() from None
                await asyncio.sleep(_backoff_delay(attempt))
                continue

            if response.status_code == 200:
                content = response.content
                if len(content) > max_bytes:
                    raise FileTooLargeError(_too_large_message(max_bytes))
                return content

            data = self._parse(response)
            description = self._redact(str(data.get("description", "")))
            if "unauthorized" in description.lower():
                raise InvalidBotTokenError() from None
            if response.status_code in RETRYABLE_STATUSES and attempt < MAX_ATTEMPTS:
                delay = self._retry_delay(response, data)
                if delay is None:
                    logger.warning(
                        "Telegram API: скачивание файла, статус %s, ожидание дольше %d с,"
                        " повтор отменён",
                        response.status_code,
                        int(MAX_RETRY_SECONDS),
                    )
                    raise TelegramError(description[:300] or None) from None
                logger.warning(
                    "Telegram API: скачивание файла, статус %s, повтор через %.1f с",
                    response.status_code,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            logger.warning(
                "Telegram API: скачивание файла завершилось статусом %s", response.status_code
            )
            raise TelegramError(description[:300] or None) from None
        raise TelegramError()

    async def send_photo(
        self,
        chat_id: int,
        photo: str,
        *,
        caption: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Отправляет фото по `file_id`; подпись уходит как есть, без разметки."""
        payload: dict[str, Any] = {"chat_id": chat_id, "photo": photo}
        if caption:
            payload["caption"] = caption
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = await self._call("sendPhoto", payload)
        return result if isinstance(result, dict) else {}

    async def send_document(
        self,
        chat_id: int,
        document: str,
        *,
        caption: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Отправляет документ по `file_id`; подпись уходит как есть, без разметки."""
        payload: dict[str, Any] = {"chat_id": chat_id, "document": document}
        if caption:
            payload["caption"] = caption
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = await self._call("sendDocument", payload)
        return result if isinstance(result, dict) else {}


def _too_large_message(max_bytes: int) -> str:
    """Текст ошибки размера: лимит в мегабайтах, а не в байтах."""
    return f"Файл больше {max_bytes // (1024 * 1024)} МБ — отправьте файл поменьше"
