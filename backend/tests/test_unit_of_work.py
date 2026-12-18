"""UnitOfWork: ошибка commit откатывает транзакцию и пробрасывается дальше."""

import pytest

from app.shared.unit_of_work import UnitOfWork


class _CommitFailingSession:
    def __init__(self) -> None:
        self.rolled_back = False

    async def commit(self) -> None:
        raise RuntimeError("commit failed")

    async def rollback(self) -> None:
        self.rolled_back = True


async def test_commit_error_rolls_back_and_propagates() -> None:
    session = _CommitFailingSession()
    with pytest.raises(RuntimeError, match="commit failed"):
        async with UnitOfWork(session):  # type: ignore[arg-type]
            pass
    assert session.rolled_back is True
