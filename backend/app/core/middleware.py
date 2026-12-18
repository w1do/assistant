"""Сквозные middleware: trace_id запроса и заголовки безопасности."""

from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.logging import trace_id_var

CSP_REPORT_ONLY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)

PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
    "magnetometer=(), microphone=(), payment=(), usb=()"
)

HSTS_VALUE = "max-age=31536000; includeSubDomains"

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": PERMISSIONS_POLICY,
    "Content-Security-Policy-Report-Only": CSP_REPORT_ONLY,
}


def request_trace_id(request: Request) -> str:
    """Возвращает trace_id запроса или создаёт новый, если middleware не выполнялся."""
    trace_id = getattr(request.state, "trace_id", None)
    if not trace_id:
        trace_id = uuid4().hex
        request.state.trace_id = trace_id
    return trace_id


def is_https_request(request: Request) -> bool:
    """HTTPS-запрос напрямую или за прокси с X-Forwarded-Proto."""
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if forwarded_proto.split(",")[0].strip().lower() == "https":
        return True
    return request.url.scheme == "https"


def security_headers(request: Request) -> dict[str, str]:
    """Заголовки безопасности ответа; HSTS — в production или для HTTPS-запроса."""
    headers = dict(SECURITY_HEADERS)
    if get_settings().is_production or is_https_request(request):
        headers["Strict-Transport-Security"] = HSTS_VALUE
    return headers


def response_headers(request: Request, trace_id: str) -> dict[str, str]:
    """Сквозные заголовки ответа: X-Request-ID и заголовки безопасности."""
    headers = security_headers(request)
    headers["X-Request-ID"] = trace_id
    return headers


class SecurityMiddleware:
    """Генерирует trace_id и добавляет его и заголовки безопасности ко всем ответам."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        trace_id = uuid4().hex
        request.state.trace_id = trace_id
        token = trace_id_var.set(trace_id)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in response_headers(request, trace_id).items():
                    headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            trace_id_var.reset(token)
