"""A code-drawn pixel companion with walking poses and facial expressions."""

import math

from PySide6.QtCore import QElapsedTimer, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget


class PixelFriend(QWidget):
    """Render on a 64-pixel grid; no image download or sprite sheet is required."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName("Animated pixel friend")
        self.pose = "idle"
        self.expression = "neutral"
        self.portrait = QPixmap()
        self._clock = QElapsedTimer()
        self._clock.start()
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(80)
        self._frame_timer.timeout.connect(self.update)

    def set_pose(self, pose: str, expression: str = "neutral") -> None:
        self.pose, self.expression = pose, expression
        self._clock.restart()
        self.update()

    def set_portrait(self, path: str = "") -> None:
        self.portrait = QPixmap(path) if path else QPixmap()
        self.setAccessibleName(
            "Animated pixel friend" if self.portrait.isNull() else "Animated uploaded character"
        )
        self.update()

    def showEvent(self, event):
        self._frame_timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self._frame_timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        scale = max(1, min(self.width(), self.height()) // 64)
        painter.translate((self.width() - 64 * scale) // 2, self.height() - 64 * scale)
        painter.scale(scale, scale)
        self._paint_friend(painter, self._clock.elapsed() / 1000)

    def _paint_friend(self, painter: QPainter, seconds: float) -> None:
        ink, mint, light = "#253c46", "#7adcb5", "#bcf7d9"
        dark, pink, scarf = "#45ae92", "#f99ba9", "#7164cf"

        def rect(x, y, w, h, color):
            painter.fillRect(QRect(int(x), int(y), int(w), int(h)), QColor(color))

        walking = self.pose in {"walking", "leaving"}
        happy = self.expression == "happy"
        sad = self.expression == "sad"
        stride = round(math.sin(seconds * (7 if sad else 14)) * 3) if walking else 0
        bounce = -round(abs(math.sin(seconds * 8)) * 5) if happy else 0
        bob = (-abs(stride) // 2 if walking else round(math.sin(seconds * 3))) + bounce
        if sad:
            bob += 3
        rect(15, 59, 35, 2, "#304b4b45")
        painter.save()
        painter.translate(0, bob)
        if not self.portrait.isNull():
            painter.translate(32, 35)
            painter.rotate(-12 if sad else math.sin(seconds * 8) * (8 if happy else 3))
            portrait = self.portrait.scaled(
                48,
                48,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(-portrait.width() // 2, -portrait.height() // 2, portrait)
            painter.restore()
            self._paint_emotion(painter, seconds, happy, sad)
            return

        # Tail, alternating paws, belly and arms animate independently.
        tail = round(math.sin(seconds * 5) * 2)
        rect(47, 39 + tail, 9, 10, ink)
        rect(53, 32 + tail, 6, 12, ink)
        rect(49, 40 + tail, 5, 7, dark)
        rect(55, 34 + tail, 2, 8, mint)
        for x, step in ((21, stride), (37, -stride)):
            rect(x + step, 51, 10, 6, ink)
            rect(x + step + 2, 51, 6, 4, dark)
        rect(18, 32, 31, 20, ink)
        rect(21, 34, 25, 17, mint)
        rect(26, 38, 14, 12, light)
        arm_y = 28 if happy else 42 if sad else 37
        for x, delta in ((14, stride), (46, -stride)):
            rect(x, arm_y + delta, 6, 10, ink)
            rect(x + 1, arm_y + delta + 2, 4, 6, mint)
        # Pointy ears droop outward when snoozed.
        if sad:
            rect(11, 17, 12, 9, ink)
            rect(43, 17, 12, 9, ink)
            rect(13, 19, 8, 5, pink)
            rect(45, 19, 8, 5, pink)
        else:
            rect(17, 9, 9, 15, ink)
            rect(40, 9, 9, 15, ink)
            rect(19, 12, 5, 9, pink)
            rect(42, 12, 5, 9, pink)
        rect(18, 17, 30, 22, ink)
        rect(15, 22, 36, 12, ink)
        rect(20, 19, 26, 18, mint)
        rect(17, 24, 32, 8, mint)
        rect(23, 20, 17, 3, light)
        rect(19, 31, 5, 2, pink)
        rect(42, 31, 5, 2, pink)
        blink = seconds % 4.5 > 4.25
        for x in (23, 38):
            if happy:
                rect(x, 27, 2, 2, ink)
                rect(x + 2, 25, 2, 2, ink)
                rect(x + 4, 27, 2, 2, ink)
            elif sad:
                rect(x, 29, 5, 2, ink)
                rect(x + (0 if x == 23 else 3), 27, 2, 2, ink)
            else:
                rect(x, 26 if not blink else 29, 4, 5 if not blink else 1, ink)
                if not blink:
                    rect(x, 26, 1, 1, "#ffffff")
        rect(31, 30, 3, 2, ink)
        if sad:
            rect(30, 34, 5, 1, ink)
            rect(29, 35, 1, 1, ink)
            rect(35, 35, 1, 1, ink)
        else:
            rect(29, 33, 1, 2, ink)
            rect(35, 33, 1, 2, ink)
            rect(30, 35, 5, 1, ink)
        rect(20, 38, 26, 4, scarf)
        rect(39, 41, 5, 7, scarf)
        rect(22, 38, 11, 1, "#b9afff")
        painter.restore()
        self._paint_emotion(painter, seconds, happy, sad)

    @staticmethod
    def _paint_emotion(painter: QPainter, seconds: float, happy: bool, sad: bool) -> None:
        if happy:
            for x, y in ((8, 17), (52, 12), (45, 4)):
                y -= int(seconds * 6) % 5
                painter.fillRect(x + 2, y, 2, 6, QColor("#f4cb67"))
                painter.fillRect(x, y + 2, 6, 2, QColor("#f4cb67"))
        elif sad:
            y = 32 + int(seconds * 9) % 7
            painter.fillRect(43, y, 2, 4, QColor("#86ccec"))
