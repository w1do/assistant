"""Обёртка транзакции: одна запись — один commit или rollback."""

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession


class UnitOfWork:
    """Контекст транзакции вокруг сессии, полученной из `get_session`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def __aenter__(self) -> AsyncSession:
        return self._session

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc_type is None:
            try:
                await self._session.commit()
            except Exception:
                await self._session.rollback()
                raise
        else:
            await self._session.rollback()
