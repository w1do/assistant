"""Refresh-токен живёт в httpOnly cookie."""

from fastapi import Response

from app.core.config import Settings, get_settings

REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def set_refresh_cookie(
    response: Response,
    token: str,
    *,
    max_age: int,
    settings: Settings | None = None,
) -> None:
    config = settings or get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=config.is_production,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response, settings: Settings | None = None) -> None:
    config = settings or get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=config.is_production,
        samesite="lax",
    )
