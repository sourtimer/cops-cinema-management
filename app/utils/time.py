"""UTC storage and display-timezone conversion helpers."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app


def app_timezone() -> ZoneInfo:
    name = current_app.config.get("APP_TIMEZONE", "Asia/Shanghai") if current_app else "Asia/Shanghai"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:  # defensive fallback for minimal Windows tzdata
        return ZoneInfo("UTC")


def utc_now() -> datetime:
    """Return a naive UTC datetime suitable for MySQL DATETIME columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_to_utc(value: datetime) -> datetime:
    """Interpret a naive form value in the configured zone and return naive UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=app_timezone())
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def utc_to_local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(app_timezone())


def local_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """Return [start, end) UTC for a local calendar date."""
    start_local = datetime.combine(day, time.min, tzinfo=app_timezone())
    end_local = datetime.combine(day + timedelta(days=1), time.min, tzinfo=app_timezone())
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def local_date_range_utc(start_day: date, end_day: date) -> tuple[datetime, datetime]:
    """Return [start of start_day, start of day after end_day) in naive UTC."""
    start_local = datetime.combine(start_day, time.min, tzinfo=app_timezone())
    end_local = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=app_timezone())
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def local_utc_offset_minutes(value: datetime | None = None) -> int:
    """Return the configured zone's UTC offset for an instant (default: now)."""
    value = value or utc_now()
    aware_utc = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    offset = aware_utc.astimezone(app_timezone()).utcoffset() or timedelta(0)
    return int(offset.total_seconds() // 60)



def parse_local_date(value: str | None, fallback: date | None = None) -> date:
    if value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return fallback or utc_to_local(utc_now()).date()


def parse_local_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def fmt_local(value: datetime | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    local = utc_to_local(value)
    return local.strftime(fmt) if local else "—"
