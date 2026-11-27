"""Opt-in laptop activity tracking with a strict privacy boundary.

The only OS signal read on Windows is GetLastInputInfo's elapsed idle counter.
No key, mouse, window, process, file, clipboard, audio, camera, or screen data is collected.
"""

import ctypes
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4


class ActivityUnavailable(RuntimeError):
    """This operating system cannot provide the Windows idle counter."""


class LastInputReader(Protocol):
    def idle_seconds(self) -> float: ...


class WindowsLastInputReader:
    class _LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    def __init__(self):
        if os.name != "nt":
            raise ActivityUnavailable("Windows activity tracking is available only on Windows.")
        self._user32 = ctypes.windll.user32
        self._get_tick_count = ctypes.windll.kernel32.GetTickCount64
        self._get_tick_count.restype = ctypes.c_ulonglong

    def idle_seconds(self) -> float:
        info = self._LastInputInfo()
        info.cbSize = ctypes.sizeof(info)
        if not self._user32.GetLastInputInfo(ctypes.byref(info)):
            raise ActivityUnavailable("Windows did not provide the idle counter.")
        # GetLastInputInfo exposes a 32-bit tick value; compare the low 32 bits of the
        # monotonic system counter so the calculation remains correct across rollover.
        now_ms = self._get_tick_count()
        elapsed_ms = (int(now_ms) - int(info.dwTime)) & 0xFFFFFFFF
        return elapsed_ms / 1000.0


@dataclass(frozen=True)
class ActivitySession:
    id: str
    started_at: datetime
    ended_at: datetime
    active_seconds: int
    idle_seconds: int


@dataclass(frozen=True)
class ActivitySnapshot:
    captured_at: datetime
    active: bool
    idle_seconds: int
    active_seconds_today: int
    idle_seconds_today: int
    session_count_today: int


class ActivityTracker:
    """Sample activity periodically; elapsed timer gaps are capped to avoid sleep catch-up."""

    def __init__(
        self,
        reader: LastInputReader,
        idle_threshold_seconds: int = 300,
        poll_seconds: int = 15,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        if idle_threshold_seconds < 30:
            raise ValueError("Idle threshold must be at least 30 seconds.")
        if poll_seconds < 5:
            raise ValueError("Activity polling must be at least 5 seconds.")
        self.reader = reader
        self.idle_threshold_seconds = idle_threshold_seconds
        self.poll_seconds = poll_seconds
        self.clock = clock
        self.wall_clock = wall_clock
        self.running = False
        self._last_tick: float | None = None
        self._active = False
        self._session_started: datetime | None = None
        self._session_active = 0
        self._session_idle = 0
        self._active_today = 0
        self._idle_today = 0
        self._sessions_today = 0
        self._day = self.wall_clock().date()
        self._previous_wall = self.wall_clock()
        self._on_snapshot: Callable[[ActivitySnapshot], None] | None = None
        self._on_session: Callable[[ActivitySession], None] | None = None

    def start(
        self,
        on_snapshot: Callable[[ActivitySnapshot], None] | None = None,
        on_session: Callable[[ActivitySession], None] | None = None,
    ) -> ActivitySnapshot:
        self.running = True
        self._last_tick = self.clock()
        self._on_snapshot = on_snapshot
        self._on_session = on_session
        return self.tick()

    def stop(self) -> ActivitySession | None:
        self.running = False
        self._last_tick = None
        return self._close_session()

    def tick(self) -> ActivitySnapshot:
        now = self.wall_clock()
        if now.date() != self._day:
            self._close_session(self._previous_wall)
            self._active_today = self._idle_today = self._sessions_today = 0
            self._day = now.date()
        idle = max(0.0, self.reader.idle_seconds())
        current_clock = self.clock()
        elapsed = 0.0 if self._last_tick is None else max(0.0, current_clock - self._last_tick)
        self._last_tick = current_clock
        # A large timer gap means sleep/hibernation or a stopped process. Never count the gap.
        if elapsed > self.poll_seconds * 2:
            self._close_session(self._previous_wall)
            elapsed = 0
        counted = elapsed
        self._previous_wall = now
        active = idle < self.idle_threshold_seconds
        if self._session_started is None:
            self._session_started = now
            counted = 0
        if active:
            self._active_today += int(counted)
            self._session_active += int(counted)
        else:
            self._idle_today += int(counted)
            self._session_idle += int(counted)
        if active != self._active or self._session_active + self._session_idle >= 60:
            self._close_session(now)
            self._session_started = now
        self._active = active
        snapshot = ActivitySnapshot(
            now, active, int(idle), self._active_today, self._idle_today, self._sessions_today
        )
        if self._on_snapshot:
            self._on_snapshot(snapshot)
        return snapshot

    def _close_session(self, ended_at: datetime | None = None) -> ActivitySession | None:
        if self._session_started is None:
            return None
        if self._session_active + self._session_idle == 0:
            self._session_started = None
            return None
        session = ActivitySession(
            uuid4().hex,
            self._session_started,
            ended_at or self.wall_clock(),
            self._session_active,
            self._session_idle,
        )
        if self._on_session:
            self._on_session(session)
        self._session_started = None
        self._session_active = self._session_idle = 0
        self._sessions_today += 1
        return session
