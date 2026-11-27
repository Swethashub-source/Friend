"""Pure fixed-time occurrence calculations; no database or Qt dependency."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .models import SNOOZE_LIMIT, OccurrenceStatus, Recurrence


def fixed_occurrences(
    *,
    start: date,
    end: date,
    scheduled_time: time,
    recurrence: Recurrence,
    weekdays: tuple[int, ...] = (),
    timezone: str = "UTC",
) -> list[datetime]:
    """Return local schedule instants in UTC, including the start and excluding the end date."""
    if end < start:
        return []
    zone = ZoneInfo(timezone)
    results: list[datetime] = []
    cursor = start
    while cursor <= end:
        allowed = (
            recurrence is Recurrence.DAILY
            or (recurrence is Recurrence.ONCE and cursor == start)
            or (recurrence is Recurrence.WEEKLY and cursor.weekday() in weekdays)
        )
        if allowed:
            local = datetime.combine(cursor, scheduled_time, zone)
            results.append(local.astimezone(ZoneInfo("UTC")))
        if recurrence is Recurrence.ONCE:
            break
        cursor += timedelta(days=1)
    return results


def mark_missed(status: str, due_at: datetime, now: datetime, grace_minutes: int = 30) -> str:
    """Only pending occurrences past the grace window become missed."""
    if status == "pending" and now > due_at + timedelta(minutes=grace_minutes):
        return "missed"
    return status


def apply_snooze(status: str, snooze_count: int, limit: int = SNOOZE_LIMIT) -> tuple[str, int]:
    """Return the next status/count for a manual or automatic snooze."""
    if status not in {
        OccurrenceStatus.PENDING.value,
        OccurrenceStatus.SNOOZED.value,
        OccurrenceStatus.ACKNOWLEDGED.value,
    }:
        raise ValueError("Only an open occurrence can be snoozed.")
    if snooze_count < 0 or limit < 1:
        raise ValueError("Snooze counts and limits must be positive.")
    next_count = snooze_count + 1
    next_status = (
        OccurrenceStatus.SKIPPED.value if next_count >= limit else OccurrenceStatus.SNOOZED.value
    )
    return next_status, next_count
