"""Доменные исключения и единый обработчик ошибок."""

import logging
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.middleware import request_trace_id, response_headers
from app.shared.responses import error_payload

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Базовая доменная ошибка с кодом и HTTP-статусом."""

    code = "internal_error"
    status_code = 500
    default_message = "Внутренняя ошибка сервера"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details
        super().__init__(self.message)


class BadRequestError(AppError):
    code = "bad_request"
    status_code = 400
    default_message = "Некорректный запрос"


class UnauthenticatedError(AppError):
    code = "unauthenticated"
    status_code = 401
    default_message = "Требуется авторизация"


class ForbiddenError(AppError):
    code = "forbidden"
    status_code = 403
    default_message = "Недостаточно прав"


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404
    default_message = "Не найдено"


class ConflictError(AppError):
    code = "conflict"
    status_code = 409
    default_message = "Конфликт данных"


class ValidationFailedError(AppError):
    code = "validation_failed"
    status_code = 422
    default_message = "Ошибка валидации"


class UnsupportedFileError(BadRequestError):
    code = "unsupported_file"
    default_message = "Формат файла не поддерживается"


class FileTooLargeError(BadRequestError):
    code = "file_too_large"
    default_message = "Файл слишком большой"


class FileCorruptedError(BadRequestError):
    code = "file_corrupted"
    default_message = "Файл повреждён или защищён паролем"


class DocumentsLimitReachedError(ConflictError):
    code = "documents_limit_reached"
    default_message = "Достигнут лимит документов ассистента"


class ScenarioInvalidError(ConflictError):
    code = "scenario_invalid"
    default_message = "Сценарий не прошёл валидацию графа"


class ScenarioNotPublishedError(ConflictError):
    code = "scenario_not_published"
    default_message = "Активировать можно только опубликованный сценарий"


class ScenarioLimitReachedError(ConflictError):
    code = "scenario_limit_reached"
    default_message = "Достигнут лимит сценариев по тарифу"


class ScenarioNodesLimitReachedError(ConflictError):
    code = "scenario_nodes_limit_reached"
    default_message = "Достигнут лимит нод сценария по тарифу"


class ScenarioGenerationLimitReachedError(ConflictError):
    code = "scenario_generation_limit_reached"
    default_message = "Достигнут лимит AI-генераций сценариев по тарифу"


class ScenarioReadOnlyError(ConflictError):
    code = "scenario_read_only"
    default_message = "Сценарий доступен только для чтения: лимит тарифа понижен"


class ScenarioGenerationFailedError(ValidationFailedError):
    code = "scenario_generation_failed"
    default_message = "Модель не вернула сценарий по JSON-схеме"


class ActivationOrderError(BadRequestError):
    code = "activation_order_mismatch"
    default_message = "Список сценариев не совпадает с активированными у ассистента"


class InvalidBotTokenError(BadRequestError):
    code = "invalid_bot_token"
    default_message = "Telegram не принял токен бота"


class TelegramError(AppError):
    code = "telegram_error"
    status_code = 502
    default_message = "Telegram API недоступен, попробуйте позже"


class LLMNotConfiguredError(AppError):
    code = "llm_not_configured"
    status_code = 400
    default_message = "LLM не настроен: задайте ключ Workspace или OPENCODE_GO_API_KEY"


class LLMProviderError(AppError):
    code = "llm_provider_error"
    status_code = 502
    default_message = "LLM-провайдер недоступен, попробуйте позже"


class RateLimitedError(AppError):
    code = "rate_limited"
    status_code = 429
    default_message = "Слишком много запросов, попробуйте позже"


class InsufficientFundsError(AppError):
    code = "insufficient_funds"
    status_code = 402
    default_message = "Недостаточно средств на балансе: пополните баланс аккаунта"


class PromoCodeInvalidError(BadRequestError):
    code = "promo_code_invalid"
    default_message = "Промокод недействителен"


class TaskNotFoundError(NotFoundError):
    code = "task_not_found"
    default_message = "Задача не найдена"


class TaskExpiredError(NotFoundError):
    code = "task_expired"
    default_message = "Срок жизни задачи истёк, повторите запрос"


class QueueUnavailableError(AppError):
    code = "queue_unavailable"
    status_code = 503
    default_message = "Очередь фоновых задач недоступна, попробуйте позже"


class BroadcastRateLimitedError(ConflictError):
    code = "broadcast_rate_limited"
    default_message = "Рассылка уже запускалась недавно"


class ModuleNotAvailableError(NotFoundError):
    """Модуля или запрошенной версии нет в каталоге источников."""

    code = "module_not_found"
    default_message = "Модуль не найден в каталоге"


class ModuleAccessDeniedError(ForbiddenError):
    """Источник отклонил ключ доступа модулей (GitLab вернул 401/403)."""

    code = "module_access_denied"
    default_message = "Ключ доступа к репозиторию модулей недействителен"


class ModuleSourceUnavailableError(AppError):
    """Источник модулей недоступен: сеть, таймаут или 5xx."""

    code = "module_source_unavailable"
    status_code = 502
    default_message = "Репозиторий модулей недоступен, попробуйте позже"


class ModuleIncompatibleError(ValidationFailedError):
    """Манифест модуля не совместим с контрактом ядра."""

    code = "module_incompatible"
    default_message = "Модуль не совместим с текущей версией ядра"


class ModuleMigrationError(AppError):
    """Миграции модуля не применились или не дождались блокировки."""

    code = "module_migration_failed"
    status_code = 500
    default_message = "Не удалось применить миграции модуля"


class ModuleNotInstalledError(ConflictError):
    """Модуль ещё не установлен на проект."""

    code = "module_not_installed"
    default_message = "Модуль не установлен на проект"


class ModuleDisabledError(NotFoundError):
    """Модуль выключен: маршруты и ноды модуля недоступны."""

    code = "module_disabled"
    default_message = "Модуль не установлен или выключен"


class EmailNotConfirmedError(ForbiddenError):
    """Почта пользователя не подтверждена."""

    code = "email_not_confirmed"
    default_message = "Подтвердите email, чтобы продолжить"


class InsufficientScopeError(ForbiddenError):
    """У ключа API нет прав на действие."""

    code = "insufficient_scope"
    default_message = "У ключа API нет прав на это действие"


class ModuleIntegrityError(ValidationFailedError):
    """Архив модуля не прошёл проверку целостности."""

    code = "module_integrity_failed"
    default_message = "Архив модуля не прошёл проверку целостности"


STATUS_TO_CODE = {
    400: "bad_request",
    401: "unauthenticated",
    402: "insufficient_funds",
    403: "forbidden",
    404: "not_found",
    405: "bad_request",
    409: "conflict",
    429: "rate_limited",
    502: "bad_gateway",
    422: "validation_failed",
}


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(
            exc.code,
            exc.message,
            exc.details,
            trace_id=request_trace_id(request),
        ),
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    trace_id = request_trace_id(request)
    code = STATUS_TO_CODE.get(exc.status_code, "internal_error")
    message = exc.detail if isinstance(exc.detail, str) else ""
    if not message:
        message = {
            "not_found": "Не найдено",
            "unauthenticated": "Требуется авторизация",
            "forbidden": "Недостаточно прав",
        }.get(code, "Ошибка запроса")
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(code, message, trace_id=trace_id),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        {
            "loc": [str(part) for part in error.get("loc", ())],
            "msg": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_payload(
            "validation_failed",
            "Ошибка валидации",
            details,
            trace_id=request_trace_id(request),
        ),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    trace_id = request_trace_id(request)
    logger.exception(
        "Необработанная ошибка при обработке %s %s (trace_id=%s)",
        request.method,
        request.url.path,
        trace_id,
    )
    return JSONResponse(
        status_code=500,
        content=error_payload(
            "internal_error",
            "Внутренняя ошибка сервера",
            trace_id=trace_id,
        ),
        headers=response_headers(request, trace_id),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, cast(Any, app_error_handler))
    app.add_exception_handler(StarletteHTTPException, cast(Any, http_exception_handler))
    app.add_exception_handler(RequestValidationError, cast(Any, validation_exception_handler))
    app.add_exception_handler(Exception, unhandled_exception_handler)
