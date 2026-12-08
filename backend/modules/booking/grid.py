"""Расчёт сетки слотов по расписанию ассистента.

Чистые функции без базы: локальные дни, часы и перерывы переводятся в UTC через
`zoneinfo`, поэтому переход на летнее время учитывается сам собой — стенки сетки
заданы локальным временем ассистента, а не смещением UTC.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .schemas import Settings, parse_clock

# Защита от «бесконечного» дня: часов 4, 5-минутные слоты — это 240 слотов.
MAX_SLOTS_PER_DAY = 400


def zone(settings: Settings) -> ZoneInfo:
    """Таймзона ассистента; схема настроек уже проверила имя."""
    return ZoneInfo(settings.timezone)


def local_datetime(day: date, moment: time, tz: ZoneInfo) -> datetime:
    """Локальные дата и время ассистента → момент времени в UTC."""
    return datetime.combine(day, moment, tzinfo=tz).astimezone(UTC)


def local_time(moment: datetime, tz: ZoneInfo) -> datetime:
    """UTC-момент → локальное время ассистента (для фильтров и подписей)."""
    return moment.astimezone(tz)


def day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Границы локального дня в UTC: [начало, начало следующего дня)."""
    start = local_datetime(day, time.min, tz)
    end = local_datetime(day + timedelta(days=1), time.min, tz)
    return start, end


def range_bounds(date_from: date, date_to: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Период включительно в UTC: начало первого и начало дня после последнего."""
    start, _ = day_bounds(date_from, tz)
    _, end = day_bounds(date_to, tz)
    return start, end


def day_slots(settings: Settings, day: date, tz: ZoneInfo) -> list[tuple[datetime, datetime]]:
    """Слоты одного дня по рабочим часам, шагу и перерывам; время уже в UTC."""
    if day.weekday() not in settings.work_days:
        return []
    work_start = parse_clock(settings.work_start)
    work_end = parse_clock(settings.work_end)
    step = timedelta(minutes=settings.slot_duration_minutes)
    breaks = [
        (
            local_datetime(day, parse_clock(item.start), tz),
            local_datetime(day, parse_clock(item.end), tz),
        )
        for item in settings.breaks
    ]
    slots: list[tuple[datetime, datetime]] = []
    cursor = local_datetime(day, work_start, tz)
    limit = local_datetime(day, work_end, tz)
    while cursor + step <= limit and len(slots) < MAX_SLOTS_PER_DAY:
        ends_at = cursor + step
        overlaps_break = any(
            cursor < break_end and ends_at > break_start for break_start, break_end in breaks
        )
        if not overlaps_break:
            slots.append((cursor, ends_at))
        cursor = ends_at
    return slots


def desired_slots(settings: Settings, today: date) -> dict[datetime, datetime]:
    """Сетка на горизонт вперёд: начало слота → окончание, всё в UTC."""
    tz = zone(settings)
    desired: dict[datetime, datetime] = {}
    for offset in range(settings.horizon_days):
        for starts_at, ends_at in day_slots(settings, today + timedelta(days=offset), tz):
            desired[starts_at] = ends_at
    return desired
