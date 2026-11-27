"""Windows lock, power, and shutdown notifications."""

from __future__ import annotations

import ctypes
import os
from collections.abc import Callable
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1

PBT_APMSUSPEND = 0x0004
PBT_APMRESUMEAUTOMATIC = 0x0012

WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
WTS_SESSION_LOGOFF = 0x6
WTS_SESSION_LOGON = 0x5
WTS_SESSION_REMOTE_DISCONNECT = 0x2
NOTIFY_FOR_THIS_SESSION = 0


class _Point(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _Message(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", _Point),
    ]


class WindowsLifecycleMonitor(QObject, QAbstractNativeEventFilter):
    """Forward Windows session and power events to the dashboard."""

    def __init__(self, callback: Callable[[str], None]):
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self.callback = callback
        self._window_handle: int | None = None
        self._registered = False

    def start(self, window_handle: int) -> None:
        if os.name != "nt" or self._registered:
            return
        from PySide6.QtWidgets import QApplication

        self._window_handle = int(window_handle)
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self)
        try:
            wts = ctypes.windll.wtsapi32
            wts.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
            wts.WTSRegisterSessionNotification.restype = wintypes.BOOL
            self._registered = bool(
                wts.WTSRegisterSessionNotification(self._window_handle, NOTIFY_FOR_THIS_SESSION)
            )
        except (AttributeError, OSError):
            self._registered = False

    def stop(self) -> None:
        if os.name != "nt":
            return
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self)
        if self._registered and self._window_handle is not None:
            try:
                ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(self._window_handle)
            except (AttributeError, OSError):
                pass
        self._registered = False
        self._window_handle = None

    def nativeEventFilter(self, event_type: bytes, message: int) -> tuple[bool, int]:
        if os.name != "nt" or event_type not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        msg = _Message.from_address(int(message))
        event: str | None = None
        if msg.message == WM_QUERYENDSESSION:
            event = "session_end_query"
        elif msg.message == WM_ENDSESSION:
            event = "shutdown" if msg.wParam else "shutdown_cancelled"
        elif msg.message == WM_POWERBROADCAST:
            if msg.wParam == PBT_APMSUSPEND:
                event = "sleep"
            elif msg.wParam == PBT_APMRESUMEAUTOMATIC:
                event = "resume"
        elif msg.message == WM_WTSSESSION_CHANGE:
            if msg.wParam in (WTS_SESSION_LOCK, WTS_SESSION_LOGOFF, WTS_SESSION_REMOTE_DISCONNECT):
                event = "lock"
            elif msg.wParam in (WTS_SESSION_UNLOCK, WTS_SESSION_LOGON):
                event = "unlock"
        if event:
            self.callback(event)
        return False, 0
