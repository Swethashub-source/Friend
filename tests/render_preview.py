"""Generate UI review images without contacting Supabase. Run from the project root."""

import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from companion.config import CloudConfig  # noqa: E402
from companion.dashboard.window import Dashboard  # noqa: E402
from companion.database.cloud import CloudService  # noqa: E402


def main() -> None:
    app = QApplication([])
    # Qt's offscreen plugin on Windows does not discover system fonts automatically.
    for filename in ("segoeui.ttf", "segoeuib.ttf"):
        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / filename
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont("Segoe UI", 10))
    target = Path(__file__).resolve().parents[1] / "artifacts" / "shared-ui"
    target.mkdir(parents=True, exist_ok=True)
    for name, page, dark, size in (
        ("overview-light", 0, False, (1180, 820)),
        ("overview-dark", 0, True, (1180, 820)),
        ("account-small", 1, False, (900, 650)),
        ("guide", 2, False, (1180, 820)),
        ("character-studio", 5, False, (1180, 820)),
        ("activity", 6, False, (1180, 820)),
    ):
        # Fresh windows avoid stale offscreen backing-store regions between captures.
        window = Dashboard(CloudService(CloudConfig()))
        window.dark = dark
        window._apply_theme()
        window.navigate(page)
        window.resize(*size)
        window.show()
        app.processEvents()
        QTest.qWait(80)
        window.repaint()
        if not window.grab().save(str(target / f"{name}.png")):
            raise RuntimeError(f"Could not save preview: {name}")
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
