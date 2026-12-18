"""HTTP-эндпоинты аутентификации."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from app.core.errors import UnauthenticatedError
from app.core.queue import JobQueue, get_job_queue
from app.core.rate_limit import rate_limit
from app.core.rbac import CurrentUser, SessionDep
from app.modules.auth.actions.confirm_email_action import ConfirmEmailAction
from app.modules.auth.actions.login_user_action import LoginUserAction
from app.modules.auth.actions.logout_session_action import LogoutSessionAction
from app.modules.auth.actions.refresh_session_action import RefreshSessionAction
from app.modules.auth.actions.register_user_action import RegisterUserAction
from app.modules.auth.actions.resend_confirmation_action import ResendConfirmationAction
from app.modules.auth.cookies import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    set_refresh_cookie,
)
from app.modules.auth.schemas import (
    ConfirmEmailRequest,
    ConfirmEmailResponse,
    CurrentUserRead,
    LoginRequest,
    RegisterRequest,
    ResendConfirmationRequest,
    ResendConfirmationResponse,
    TokenResponse,
)
from app.modules.auth.service import get_memberships
from app.modules.users.schemas import UserRead

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    return user_agent, ip


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("register"))],
)
async def register(payload: RegisterRequest, session: SessionDep, queue: JobQueueDep) -> UserRead:
    user = await RegisterUserAction(session, queue=queue).handle(
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name,
    )
    return UserRead.model_validate(user)


@router.post(
    "/confirm-email",
    response_model=ConfirmEmailResponse,
    dependencies=[Depends(rate_limit("confirm_email"))],
)
async def confirm_email(payload: ConfirmEmailRequest, session: SessionDep) -> ConfirmEmailResponse:
    user = await ConfirmEmailAction(session).handle(token=payload.token)
    return ConfirmEmailResponse(email=user.email, is_email_confirmed=user.is_email_confirmed)


@router.post(
    "/resend-confirmation",
    response_model=ResendConfirmationResponse,
    dependencies=[Depends(rate_limit("resend_confirmation"))],
)
async def resend_confirmation(
    payload: ResendConfirmationRequest, session: SessionDep, queue: JobQueueDep
) -> ResendConfirmationResponse:
    await ResendConfirmationAction(session, queue=queue).handle(email=str(payload.email))
    return ResendConfirmationResponse(status="sent", email=str(payload.email))


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("login"))],
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> TokenResponse:
    user_agent, ip = _request_meta(request)
    issued = await LoginUserAction(session).handle(
        email=str(payload.email),
        password=payload.password,
        remember_me=payload.remember_me,
        user_agent=user_agent,
        ip=ip,
    )
    set_refresh_cookie(response, issued.refresh_token, max_age=issued.refresh_max_age)
    return TokenResponse(
        access_token=issued.access_token,
        token_type="bearer",
        expires_in=issued.expires_in,
        user=UserRead.model_validate(issued.user),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth:refresh"))],
)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> TokenResponse:
    if not refresh_token:
        raise UnauthenticatedError(
            "Сессия не найдена, войдите снова",
            code="invalid_refresh_token",
        )
    user_agent, ip = _request_meta(request)
    issued = await RefreshSessionAction(session).handle(
        refresh_token=refresh_token,
        user_agent=user_agent,
        ip=ip,
    )
    set_refresh_cookie(response, issued.refresh_token, max_age=issued.refresh_max_age)
    return TokenResponse(
        access_token=issued.access_token,
        token_type="bearer",
        expires_in=issued.expires_in,
        user=UserRead.model_validate(issued.user),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    session: SessionDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> Response:
    await LogoutSessionAction(session).handle(refresh_token=refresh_token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response)
    return response


@router.get("/me", response_model=CurrentUserRead)
async def me(user: CurrentUser, session: SessionDep) -> CurrentUserRead:
    memberships = await get_memberships(session, user)
    return CurrentUserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_superadmin=user.is_superadmin,
        is_email_confirmed=user.is_email_confirmed,
        memberships=memberships,
    )
