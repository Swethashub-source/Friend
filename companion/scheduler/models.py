"""Typed reminder records shared by the scheduler and dashboard."""

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum


class Priority(StrEnum):
    BASIC = "basic"
    IMPORTANT = "important"


class SchedulingMode(StrEnum):
    ACTIVE_USE = "active_use"
    FIXED_TIME = "fixed_time"


class Recurrence(StrEnum):
    ONCE = "once"
    DAILY = "daily"
    WEEKLY = "weekly"


class OccurrenceStatus(StrEnum):
    PENDING = "pending"
    ACKNOWLEDGED = "acknowledged"
    COMPLETED = "completed"
    MISSED = "missed"
    SKIPPED = "skipped"
    SNOOZED = "snoozed"


SNOOZE_LIMIT = 3
RESPONSE_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class ReminderDraft:
    title: str
    message: str
    category_id: str
    priority: Priority = Priority.BASIC
    mode: SchedulingMode = SchedulingMode.FIXED_TIME
    interval_minutes: int | None = None
    scheduled_time: time | None = None
    recurrence: Recurrence = Recurrence.ONCE
    weekdays: tuple[int, ...] = ()
    start_date: date | None = None
    end_date: date | None = None
    description: str = ""
    tags: tuple[str, ...] = ()
    snooze_minutes: int = 10
    enabled: bool = True

    def validate(self) -> None:
        if not self.title.strip() or len(self.title.strip()) > 160:
            raise ValueError("Task name must be between 1 and 160 characters.")
        if not self.message.strip() or len(self.message.strip()) > 1000:
            raise ValueError("Reminder message must be between 1 and 1000 characters.")
        if not self.category_id:
            raise ValueError("Choose a category.")
        if self.snooze_minutes < 1 or self.snooze_minutes > 24 * 60:
            raise ValueError("Snooze duration must be between 1 and 1440 minutes.")
        if self.mode is SchedulingMode.ACTIVE_USE:
            if self.interval_minutes is None or not 1 <= self.interval_minutes <= 24 * 60:
                raise ValueError("Active-use interval must be between 1 and 1440 minutes.")
            if self.scheduled_time is not None:
                raise ValueError("Active-use reminders cannot have a scheduled clock time.")
        else:
            if self.scheduled_time is None:
                raise ValueError("Choose a time for a fixed-time reminder.")
            if self.recurrence is Recurrence.WEEKLY and not self.weekdays:
                raise ValueError("Choose at least one weekday for a weekly reminder.")
            if self.recurrence is Recurrence.ONCE and self.start_date is None:
                raise ValueError("Choose a start date for a one-time reminder.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("End date cannot be before start date.")


@dataclass(frozen=True)
class ReminderOccurrence:
    id: str
    template_id: str
    title: str
    message: str
    scheduled_for: datetime
    due_at: datetime
    status: OccurrenceStatus
