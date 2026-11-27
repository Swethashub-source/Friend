"""Desktop entry point; one process, tray lifecycle, and remembered authentication."""

import sys

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from companion.config import CloudConfig
from companion.dashboard.window import Dashboard
from companion.database.cloud import CloudService
from companion.system.private_store import data_directory


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Friend")
    app.setOrganizationName("FriendCompanion")
    app.setFont(QFont("Segoe UI", 10))
    if "--smoke-test" in sys.argv:
        # Packaging check: construct the real UI without auth, startup writes or tracking.
        window = Dashboard(CloudService(CloudConfig()))
        window.show()
        QTimer.singleShot(250, window.close)
        return app.exec()
    data_directory().mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(data_directory() / "friend.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(
            None,
            "Friend is already running",
            "Another Friend process is still running in the Windows tray.\n\n"
            "To load updated code, choose Quit Friend from that tray icon, "
            "then run this command again. Closing the dashboard only hides it.",
        )
        return 0
    window = Dashboard()
    window.enable_tray()
    window.start_system_lifecycle()
    if "--background" not in sys.argv or not window.tray:
        window.show()
    QTimer.singleShot(0, window.restore_account)
    app.aboutToQuit.connect(lambda: window._stop_activity_tracking("Friend is closing."))
    return app.exec()
