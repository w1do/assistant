"""Маршруты панели демо-модуля: монтируются в карточку ассистента."""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.core.rbac import SessionDep

from .models import DemoItem

router = APIRouter(tags=["modules"])


class DemoItemRead(BaseModel):
    id: str
    title: str


class DemoItemCreate(BaseModel):
    title: str


@router.get("/items", response_model=list[DemoItemRead])
async def list_items(session: SessionDep) -> list[DemoItemRead]:
    rows = await session.scalars(select(DemoItem).order_by(DemoItem.title))
    return [DemoItemRead(id=str(row.id), title=row.title) for row in rows]


@router.post("/items", response_model=DemoItemRead)
async def create_item(payload: DemoItemCreate, session: SessionDep) -> DemoItemRead:
    item = DemoItem(title=payload.title)
    session.add(item)
    await session.commit()
    return DemoItemRead(id=str(item.id), title=item.title)
