"""Постраничная выдача списков."""

from dataclasses import dataclass, field
from typing import Any, cast

from fastapi import Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession


class PageParams(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=100, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_params(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
) -> PageParams:
    """Зависимость FastAPI для query-параметров пагинации."""
    return PageParams(page=page, page_size=page_size)


@dataclass(frozen=True)
class Page[T]:
    items: list[T] = field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 100


async def paginate[T](
    session: AsyncSession,
    stmt: Select[Any],
    params: PageParams,
    *,
    converter: type[T] | None = None,
) -> Page[T]:
    """Считает total и отдаёт страницу результатов, при необходимости сериализует схемой."""
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    result = await session.execute(stmt.offset(params.offset).limit(params.page_size))
    rows = list(result.scalars().unique().all())
    items: list[Any] = (
        [cast(Any, converter).model_validate(row) for row in rows] if converter else rows
    )
    return Page(
        items=items,
        total=int(total or 0),
        page=params.page,
        page_size=params.page_size,
    )
