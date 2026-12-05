"""Базовые схемы API."""

from pydantic import BaseModel, ConfigDict


class APIModel(BaseModel):
    """Базовая модель: чтение ORM-объектов и единые настройки сериализации."""

    model_config = ConfigDict(from_attributes=True)
