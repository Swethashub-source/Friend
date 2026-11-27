from datetime import UTC, datetime, timedelta

from companion.activity.tracker import ActivityTracker


class FakeReader:
    def __init__(self):
        self.idle = 0

    def idle_seconds(self):
        return self.idle


def test_activity_counts_active_time_and_closes_on_idle():
    reader = FakeReader()
    monotonic = [0.0]
    wall = [datetime(2026, 1, 1, tzinfo=UTC)]
    sessions = []
    tracker = ActivityTracker(
        reader,
        idle_threshold_seconds=300,
        poll_seconds=15,
        clock=lambda: monotonic[0],
        wall_clock=lambda: wall[0],
    )
    tracker.start(on_session=sessions.append)
    monotonic[0] = 15
    tracker.tick()
    assert tracker._active_today == 15
    reader.idle = 400
    monotonic[0] = 30
    tracker.tick()
    assert len(sessions) == 1
    assert sessions[0].active_seconds == 15
    assert sessions[0].idle_seconds == 15


def test_sleep_gap_is_not_counted_as_active():
    reader = FakeReader()
    monotonic = [0.0]
    wall = [datetime(2026, 1, 1, tzinfo=UTC)]
    tracker = ActivityTracker(
        reader, poll_seconds=15, clock=lambda: monotonic[0], wall_clock=lambda: wall[0]
    )
    tracker.start()
    monotonic[0] = 15
    tracker.tick()
    monotonic[0] = 3600
    wall[0] += timedelta(hours=1)
    snapshot = tracker.tick()
    assert snapshot.active_seconds_today == 15
    assert snapshot.idle_seconds == 0
