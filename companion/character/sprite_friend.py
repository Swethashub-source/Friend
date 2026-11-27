"""Frame animation for the embedded Nobita companion, with portrait/pixel fallbacks."""

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QPainter, QPixmap

from companion.character import resources_rc  # noqa: F401 - registers embedded artwork
from companion.character.pixel_friend import PixelFriend

DEFAULT_SHEET = ":/characters/nobita.png"


class SpriteFriend(PixelFriend):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sheet = QPixmap(DEFAULT_SHEET)
        self._frame_timer.setInterval(40)
        self.set_portrait()

    @property
    def uses_default(self) -> bool:
        return self.portrait.isNull() and not self.sheet.isNull()

    @property
    def caption(self) -> str:
        if self.uses_default:
            return "NOBITA · YOUR FRIEND"
        return "YOUR PIXEL FRIEND" if self.portrait.isNull() else "YOUR FRIEND"

    def set_portrait(self, path: str = "") -> None:
        super().set_portrait(path)
        if self.uses_default:
            self.setAccessibleName("Nobita, animated companion")

    def frame_at(self, seconds: float) -> tuple[int, int]:
        """Rows: idle/blink, walk, happy, sad. All four columns form a pose cycle."""
        seconds = max(0, seconds)
        if self.pose in {"walking", "leaving"}:
            return 1, int(seconds / (0.18 if self.expression == "sad" else 0.14)) % 4
        if self.expression == "happy":
            return 2, int(seconds / 0.18) % 4
        if self.expression == "sad":
            return 3, min(3, int(seconds / 0.30))
        # Mostly breathe/rest; a quick blink, then an occasional friendly wave.
        phase = seconds % 6.0
        if 3.5 <= phase < 3.6 or 3.75 <= phase < 3.85:
            return 0, 1
        if 3.6 <= phase < 3.75:
            return 0, 2
        return 0, 3 if 4.8 <= phase < 5.4 else 0

    def source_rect(self, row: int, column: int) -> QRect:
        # Proportional boundaries also support sheets whose size is not divisible by four.
        x0, x1 = column * self.sheet.width() // 4, (column + 1) * self.sheet.width() // 4
        y0, y1 = row * self.sheet.height() // 4, (row + 1) * self.sheet.height() // 4
        return QRect(x0, y0, x1 - x0, y1 - y0)

    def paintEvent(self, event):
        if not self.uses_default:
            return super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = min(self.width(), self.height())
        painter.translate((self.width() - size) / 2, self.height() - size)
        # Enter facing right; turn around to walk back out on the left.
        if self.pose == "leaving":
            painter.translate(size, 0)
            painter.scale(-1, 1)
        frame = self.source_rect(*self.frame_at(self._clock.elapsed() / 1000))
        painter.drawPixmap(QRectF(0, 0, size, size), self.sheet, QRectF(frame))
