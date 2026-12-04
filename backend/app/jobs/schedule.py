"""Shared clock rules for the scheduled jobs."""

from datetime import date, datetime
from zoneinfo import ZoneInfo


def local_now(timezone: str, now: datetime) -> datetime:
    return now.astimezone(ZoneInfo(timezone))


def is_due(timezone: str, at: str, now: datetime) -> bool:
    """True once today's local time `at` (HH:MM) has passed, so a restart still runs the job."""
    local = local_now(timezone, now)
    hours, minutes = (int(part) for part in at.split(":"))
    return (local.hour, local.minute) >= (hours, minutes)


def local_today(timezone: str, now: datetime) -> date:
    return local_now(timezone, now).date()
