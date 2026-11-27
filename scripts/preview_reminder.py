"""Preview the real popup without an account; optionally capture its three expressions.

Run: .venv/Scripts/python.exe scripts/preview_reminder.py
Capture: add --capture-dir artifacts/pixel-preview (QT_QPA_PLATFORM=offscreen for headless QA).
"""

import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from companion.character.overlay import CharacterOverlay  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    # Windows' offscreen plugin does not discover system fonts automatically.
    if app.platformName() == "offscreen" and sys.platform == "win32":
        font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for name in ("segoeui.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(str(font_dir / name))
        app.setFont(QFont("Segoe UI", 10))
    overlay = CharacterOverlay()

    def show():
        overlay.show_reminder(
            "",
            "Time for a little stretch",
            "Hey! You've been working hard. Let's stretch our shoulders and take a sip of water.",
        )

    show()
    if args.capture_dir:
        args.capture_dir.mkdir(parents=True, exist_ok=True)

        def capture(name):
            destination = args.capture_dir / f"{name}.png"
            if not overlay.grab().save(str(destination)):
                raise RuntimeError(f"Could not save {destination}")
            print(destination)

        QTimer.singleShot(1700, lambda: capture("waiting"))
        QTimer.singleShot(1900, overlay.acknowledge.click)
        QTimer.singleShot(2350, lambda: capture("happy"))
        QTimer.singleShot(4600, show)
        QTimer.singleShot(6300, overlay.snooze.click)
        QTimer.singleShot(6750, lambda: capture("sad"))
        QTimer.singleShot(9000, app.quit)
    else:
        # Quit after the user's response and the departure animation have completed.
        watcher = QTimer()
        watcher.timeout.connect(lambda: app.quit() if overlay.state == "hidden" else None)
        watcher.start(100)
    result = app.exec()
    overlay.close()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
