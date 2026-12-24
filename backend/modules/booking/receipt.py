"""Разбор чека об оплате: vision-модель, текстовый слой PDF и проверки в Python.

Модель только читает реквизиты чека и возвращает JSON; решение «принят или нет»
принимает код по правилам ниже, поэтому вердикт воспроизводим и покрыт тестами.
Картинка уходит vision-модели, PDF разбирается по текстовому слою `pypdf` — без
текстового слоя клиенту предлагается скриншот. Основная vision-модель может
упасть или ответить без JSON — тогда чек пробуют разобрать запасные модели по
порядку из настроек.

Тексты причин отказа всегда заканчиваются просьбой прислать другой чек: клиент
видит, что именно не сошлось, и может исправить это сам.
"""

import io
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pypdf import PdfReader

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.modules.workspaces.models import Workspace
from app.shared.llm.base import ChatModel, ImagePart
from app.shared.llm.client import OpenCodeGoClient
from app.shared.llm.resolver import resolve_llm_credentials

logger = logging.getLogger(__name__)

RECEIPT_SYSTEM = (
    "Ты разбираешь чеки об оплате. Ответ — только JSON без пояснений: "
    '{"is_receipt": true, "status": "success", "amount": 7500, "currency": "RUB", '
    '"recipient_name": "Иванов Иван Иванович", "recipient_account_tail": "1234", '
    '"paid_at": "2026-12-08T12:30:00+03:00"}. '
    "status: success — платёж прошёл, pending — в обработке, failed — отклонён, "
    "unknown — по чеку не видно. amount — сумма числами, paid_at — дата и время "
    "платежа из чека в ISO-8601. Если на изображении не чек об оплате, верни "
    '{"is_receipt": false}.'
)
RECEIPT_TEXT = "Прочитай чек об оплате и верни JSON по инструкции."
PDF_NO_TEXT = "Не смог прочитать PDF, пришлите скриншот чека."
PDF_MAX_PAGES = 3
DATE_TOLERANCE = timedelta(minutes=5)
SUCCESS_STATUS = "success"

REASON_NOT_RECEIPT = "Это не похоже на чек об оплате. Пришлите другой чек."
REASON_NOT_PAID = "В чеке платёж не завершён. Пришлите другой чек, когда платёж пройдёт."
REASON_NO_AMOUNT = "В чеке не видно сумму. Пришлите другой чек."
REASON_AMOUNT = "В чеке {fact} ₽, а предоплата — {expected} ₽. Пришлите другой чек."
REASON_NO_RECIPIENT = "В чеке не видно получателя. Пришлите другой чек."
REASON_RECIPIENT = "Получатель в чеке не совпадает с реквизитами. Пришлите другой чек."
REASON_PAST = "Дата чека раньше создания записи. Пришлите другой чек."
REASON_FUTURE = "Дата чека в будущем. Пришлите другой чек."
REASON_DUPLICATE = "Этот чек уже приложен к другой записи. Пришлите другой чек."

# Разбор дат чека: ISO-8601 от модели плюс привычные записи из чеков банков.
DATE_FORMATS = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d/%m/%Y %H:%M")
DIGITS = re.compile(r"\d+")
LETTERS = re.compile(r"[^a-zA-Zа-яА-ЯёЁ]+")


class ReceiptUnreadableError(Exception):
    """Чек не удалось прочитать: клиенту нужен другой файл, попытка тратится."""

    def __init__(self, message: str = PDF_NO_TEXT) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ReceiptData:
    """Реквизиты, которые модель прочитала в чеке."""

    is_receipt: bool
    status: str
    amount: float | None = None
    currency: str | None = None
    recipient_name: str | None = None
    recipient_account_tail: str | None = None
    paid_at: datetime | None = None


@dataclass(frozen=True)
class ReceiptVerdict:
    """Вердикт проверки: принят ли чек и что именно не сошлось."""

    accepted: bool
    reason: str | None
    data: ReceiptData


@dataclass(frozen=True)
class ReceiptFile:
    """Файл чека в Telegram: по `file_id` его пересылают администраторам."""

    file_id: str
    mime_type: str
    # `file_unique_id` одного и того же файла не меняется: по нему ловится повтор.
    file_unique_id: str = ""

    @property
    def is_image(self) -> bool:
        return self.mime_type.startswith("image/")


def chat_model_for(workspace: Workspace | None) -> ChatModel:
    """Vision-модель для разбора чека: всегда глобальный провайдер, ключ проекта или платформы."""
    settings = get_settings()
    credentials = resolve_llm_credentials(workspace, settings)
    return OpenCodeGoClient(
        base_url=credentials.base_url,
        api_key=credentials.api_key,
        timeout=settings.llm_timeout_seconds,
    )


def parse_json(answer: str) -> dict:
    """Первый JSON-объект из ответа модели; пустой словарь, если объекта нет."""
    start = answer.find("{")
    end = answer.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(answer[start : end + 1])
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).replace(" ", "").replace("\u00a0", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_paid_at(value, tz: ZoneInfo) -> datetime | None:
    """Дата платежа из чека; без смещения считаем её локальной датой ассистента."""
    text = _text(value)
    if text is None:
        return None
    candidate = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        parsed = None
        for pattern in DATE_FORMATS:
            try:
                parsed = datetime.strptime(text, pattern)
            except ValueError:
                continue
            break
    if parsed is None:
        return None
    return parsed.replace(tzinfo=tz) if parsed.tzinfo is None else parsed


def receipt_data(parsed: dict, tz: ZoneInfo) -> ReceiptData:
    """Ответ модели → реквизиты чека; мусор в полях не ломает проверку."""
    return ReceiptData(
        is_receipt=bool(parsed.get("is_receipt") is True),
        status=str(parsed.get("status") or "unknown").strip().casefold(),
        amount=_number(parsed.get("amount")),
        currency=_text(parsed.get("currency")),
        recipient_name=_text(parsed.get("recipient_name")),
        recipient_account_tail=_text(parsed.get("recipient_account_tail")),
        paid_at=parse_paid_at(parsed.get("paid_at"), tz),
    )


def pdf_text(data: bytes) -> str:
    """Текстовый слой PDF; пустая строка, если читать нечего или файл битый."""
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages[:PDF_MAX_PAGES]]
    except Exception:  # битый PDF — это «не смог прочитать», а не ошибка сервиса
        logger.info("Записи: PDF чека не открылся")
        return ""
    return "\n".join(pages).strip()


async def analyze(
    chat: ChatModel,
    *,
    model: str,
    vision_model: str,
    fallback_models: Sequence[str] = (),
    tz: ZoneInfo,
    data: bytes,
    mime_type: str,
) -> ReceiptData:
    """Читает чек: картинку — vision-моделями по порядку, PDF — по тексту слоя."""
    if mime_type == "application/pdf":
        text = pdf_text(data)
        if not text:
            raise ReceiptUnreadableError()
        answer = await chat.chat(
            [
                {"role": "system", "content": RECEIPT_SYSTEM},
                {"role": "user", "content": f"{RECEIPT_TEXT}\n\nТекст чека:\n{text}"},
            ],
            model=model,
        )
    else:
        answer = await _vision_answer(
            chat,
            models=vision_models(vision_model, fallback_models),
            data=data,
            mime_type=mime_type,
        )
    return receipt_data(parse_json(answer), tz)


def vision_models(vision_model: str, fallback_models: Sequence[str]) -> list[str]:
    """Модели в порядке перебора: основная, затем запасные без повторов."""
    models: list[str] = []
    for name in (vision_model, *fallback_models):
        cleaned = name.strip()
        if cleaned and cleaned not in models:
            models.append(cleaned)
    return models


async def _vision_answer(chat: ChatModel, *, models: list[str], data: bytes, mime_type: str) -> str:
    """Первый внятный ответ vision-модели: перебор моделей по порядку.

    Ответ с JSON — финальный, даже если модель увидела «не чек». Модель, которая
    упала, не ответила или вернула текст без JSON, уступает следующей.
    """
    image = ImagePart(data=data, mime_type=mime_type)
    for model in models:
        try:
            answer = await chat.chat_vision(
                system=RECEIPT_SYSTEM,
                text=RECEIPT_TEXT,
                images=[image],
                model=model,
                max_tokens=800,
            )
        except Exception as exc:
            # В лог — только модель и ошибка провайдера: содержимое чека не пишем.
            logger.warning("Записи: vision-модель %s не разобрала чек: %s", model, exc)
            continue
        if parse_json(answer):
            return answer
        logger.warning("Записи: vision-модель %s вернула ответ без JSON", model)
    raise LLMProviderError("Ни одна vision-модель не разобрала чек")


def format_money(value: float) -> str:
    """Сумма в рублях с разрядами: 7500 → «7 500»."""
    whole = round(value)
    return f"{whole:,}".replace(",", " ")


def name_parts(value: str | None) -> list[str]:
    """ФИО на части: регистр, «ё» и разделители не важны."""
    if not value:
        return []
    return [part for part in LETTERS.sub(" ", value.casefold().replace("ё", "е")).split() if part]


def names_match(expected: str, actual: str) -> bool:
    """Фамилия совпала, а имя — полностью или инициалом: «Иванов И.» ≈ «Иванов Иван»."""
    left = name_parts(expected)
    right = name_parts(actual)
    if not left or not right or left[0] != right[0]:
        return False
    if len(left) < 2 or len(right) < 2:
        return True
    first, second = left[1], right[1]
    if first == second:
        return True
    return (len(first) == 1 and second.startswith(first)) or (
        len(second) == 1 and first.startswith(second)
    )


def account_tails(details: str | None) -> set[str]:
    """Последние четыре цифры карты, счёта или телефона из реквизитов."""
    if not details:
        return set()
    tails = set()
    for digits in DIGITS.findall(details):
        if len(digits) >= 4:
            tails.add(digits[-4:])
    return tails


def recipient_matches(data: ReceiptData, *, recipient: str, details: str) -> bool:
    """Получатель сошёлся по ФИО или по хвосту карты/телефона из реквизитов."""
    tail = "".join(DIGITS.findall(data.recipient_account_tail or ""))
    if tail and tail[-4:] in account_tails(details):
        return True
    return names_match(recipient, data.recipient_name or "")


def check(
    data: ReceiptData,
    *,
    amount: int,
    recipient: str,
    details: str,
    created_at: datetime,
    now: datetime,
    tz: ZoneInfo,
) -> ReceiptVerdict:
    """Правила приёма чека: сначала читаемость, потом сумма, получатель и дата."""
    if not data.is_receipt:
        return ReceiptVerdict(False, REASON_NOT_RECEIPT, data)
    if data.status != SUCCESS_STATUS:
        return ReceiptVerdict(False, REASON_NOT_PAID, data)
    if data.amount is None:
        return ReceiptVerdict(False, REASON_NO_AMOUNT, data)
    if round(data.amount) < amount:
        reason = REASON_AMOUNT.format(fact=format_money(data.amount), expected=format_money(amount))
        return ReceiptVerdict(False, reason, data)
    if not data.recipient_name and not data.recipient_account_tail:
        return ReceiptVerdict(False, REASON_NO_RECIPIENT, data)
    if not recipient_matches(data, recipient=recipient, details=details):
        return ReceiptVerdict(False, REASON_RECIPIENT, data)
    if data.paid_at is not None:
        if data.paid_at < created_at - DATE_TOLERANCE:
            return ReceiptVerdict(False, REASON_PAST, data)
        if data.paid_at > now + DATE_TOLERANCE:
            return ReceiptVerdict(False, REASON_FUTURE, data)
    return ReceiptVerdict(True, None, data)
