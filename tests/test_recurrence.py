from datetime import UTC, date, time

from companion.scheduler.models import Recurrence
from companion.scheduler.recurrence import apply_snooze, fixed_occurrences, mark_missed


def test_daily_occurrences_are_utc_instants():
    rows = fixed_occurrences(
        start=date(2026, 1, 1),
        end=date(2026, 1, 3),
        scheduled_time=time(10),
        recurrence=Recurrence.DAILY,
        timezone="Asia/Kolkata",
    )
    assert [row.astimezone(UTC).hour for row in rows] == [4, 4, 4]
    assert len(rows) == 3


def test_weekly_occurrences_filter_weekdays():
    rows = fixed_occurrences(
        start=date(2026, 1, 5),
        end=date(2026, 1, 12),
        scheduled_time=time(9),
        recurrence=Recurrence.WEEKLY,
        weekdays=(0, 2),
        timezone="UTC",
    )
    assert [row.date().isoformat() for row in rows] == ["2026-01-05", "2026-01-07", "2026-01-12"]


def test_missed_requires_grace_window():
    from datetime import datetime, timedelta

    due = datetime(2026, 1, 1, 10, tzinfo=UTC)
    assert mark_missed("pending", due, due + timedelta(minutes=29)) == "pending"
    assert mark_missed("pending", due, due + timedelta(minutes=31)) == "missed"
    assert mark_missed("completed", due, due + timedelta(hours=2)) == "completed"


def test_snooze_is_skipped_on_the_third_attempt():
    assert apply_snooze("pending", 0) == ("snoozed", 1)
    assert apply_snooze("snoozed", 1) == ("snoozed", 2)
    assert apply_snooze("snoozed", 2) == ("skipped", 3)
