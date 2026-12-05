"""Работа со временем: единая точка получения текущего UTC-времени."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Текущее время в UTC с таймзоной."""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Приводит дату к aware-UTC: SQLite отдаёт даты без таймзоны."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
