"""Register Friend to start for the current Windows user."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "FriendCompanion"
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def startup_command() -> str:
    """Return the command stored in HKCU Run for this installation."""
    if getattr(sys, "frozen", False):
        command = [sys.executable]
    else:
        interpreter = Path(sys.executable)
        pythonw = interpreter.with_name("pythonw.exe")
        if pythonw.exists():
            interpreter = pythonw
        command = [str(interpreter), str(PROJECT_ROOT / "main.py")]
    return subprocess.list2cmdline([*command, "--background"])


def enable_startup() -> bool:
    """Register Friend without requiring administrator privileges."""
    if os.name != "nt":
        return False
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, startup_command())
    return True


def disable_startup() -> bool:
    """Remove Friend from the current user's startup list."""
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_VALUE)
    except FileNotFoundError:
        pass
    return True


def startup_enabled() -> bool:
    """Return whether this installation is registered for Windows startup."""
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
    except FileNotFoundError:
        return False
    return value == startup_command()
