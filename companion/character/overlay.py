"""Animated desktop reminder: walk in, speak, react, and walk out."""

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from companion.character.sprite_friend import SpriteFriend
from companion.scheduler.models import RESPONSE_TIMEOUT_SECONDS


class CharacterOverlay(QWidget):
    action_requested = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        self.setWindowTitle("Friend reminder")
        self.setFont(QFont("Segoe UI", 10))
        self.setFixedSize(600, 320)
        self.state = "hidden"
        self._target = QPoint()
        self._exit = QPoint()
        self._message = ""
        # Keep the native window on-screen. Animating its child avoids Windows
        # DPI/minimum-size negotiation on every frame near a monitor boundary.
        self.scene = QWidget(self)
        self._animation = QPropertyAnimation(self.scene, b"pos", self)
        self._animation.finished.connect(self._movement_finished)
        self._response_timer = QTimer(self)
        self._response_timer.setSingleShot(True)
        self._response_timer.setInterval(RESPONSE_TIMEOUT_SECONDS * 1000)
        self._response_timer.timeout.connect(self._timeout_snooze)
        self._reaction_timer = QTimer(self)
        self._reaction_timer.setSingleShot(True)
        self._reaction_timer.timeout.connect(self._leave)

        self.character = SpriteFriend(self.scene)
        self.panel = QFrame(self.scene)
        self.panel.setObjectName("speechPanel")
        self.panel.setStyleSheet("""
            QFrame#speechPanel { background: #fcfff9; border: 2px solid #294c48;
                border-radius: 16px; }
            QLabel { color: #203e3b; background: transparent; border: none;
                font-family: 'Segoe UI'; font-size: 10.5pt; }
            QLabel#eyebrow { color: #588078; font-size: 8.25pt; font-weight: 700; }
            QScrollArea, QScrollArea QWidget { background: transparent; border: none; }
            QPushButton { color: #294c48; background: #eef4ed; border: 1px solid #b9cfc1;
                border-radius: 8px; padding: 9px 10px; font-family: 'Segoe UI';
                font-size: 9pt; font-weight: 600; }
            QPushButton:hover { background: #d8eee0; border-color: #397760; }
            QPushButton:pressed { background: #b7deca; }
            QPushButton#acknowledge { background: #7adcb5; border-color: #54b58e; }
            QPushButton#acknowledge:hover { background: #99eac9; }
            QPushButton:disabled { color: #7d9289; background: #e6ede7; }
        """)
        body = QVBoxLayout(self.panel)
        body.setContentsMargins(18, 16, 18, 16)
        body.setSpacing(10)
        self.caption = QLabel(self.character.caption)
        self.caption.setObjectName("eyebrow")
        body.addWidget(self.caption)
        self.bubble = QLabel()
        self.bubble.setTextFormat(Qt.TextFormat.PlainText)
        self.bubble.setWordWrap(True)
        self.bubble.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.message_scroll = QScrollArea()
        self.message_scroll.setWidgetResizable(True)
        self.message_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.message_scroll.setWidget(self.bubble)
        body.addWidget(self.message_scroll, 1)
        self.actions = QWidget()
        action_layout = QHBoxLayout(self.actions)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(6)
        self.acknowledge = QPushButton("Acknowledge")
        self.acknowledge.setObjectName("acknowledge")
        self.snooze = QPushButton("Snooze")
        self.acknowledge.clicked.connect(lambda: self._emit_action("acknowledge"))
        self.snooze.clicked.connect(lambda: self._emit_action("snooze"))
        for button in (self.acknowledge, self.snooze):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            action_layout.addWidget(button)
        body.addWidget(self.actions)
        self.hint = QLabel("No response in 15 seconds snoozes this reminder.")
        self.hint.setObjectName("eyebrow")
        self.hint.setWordWrap(True)
        body.addWidget(self.hint)
        self._panel_opacity = QGraphicsOpacityEffect(self.panel)
        self.panel.setGraphicsEffect(self._panel_opacity)
        self._fade = QPropertyAnimation(self._panel_opacity, b"opacity", self)
        self._panel_move = QPropertyAnimation(self.panel, b"pos", self)
        self._panel_move.finished.connect(self._ready)

    def show_reminder(
        self,
        image_path: str | Path,
        title: str,
        message: str,
        important: bool = False,
        target: QPoint | None = None,
    ) -> None:
        self._stop_motion()
        self.state = "entering"
        self._message = f"{title}\n\n{message}"
        self.bubble.setText(self._message)
        self.message_scroll.verticalScrollBar().setValue(0)
        self.hint.setText("No response in 15 seconds snoozes this reminder.")
        self.actions.setEnabled(False)
        # An absent/unreadable custom image uses the embedded animated companion.
        self.character.set_portrait(str(image_path))
        companion = self.character.caption
        self.caption.setText(f"IMPORTANT · {companion}" if important else companion)
        self.character.set_pose("walking")
        selected_screen = QApplication.screenAt(target if target is not None else QCursor.pos())
        selected_screen = selected_screen or QApplication.primaryScreen()
        bounds = selected_screen.availableGeometry() if selected_screen else self.geometry()
        width, height = min(600, bounds.width()), min(320, bounds.height())
        self.setFixedSize(width, height)
        self.scene.resize(width, height)
        compact = width < 520
        size = 128 if compact else 192
        self.character.setGeometry(0, height - size, size, size)
        panel_x = 8 if compact else 174
        self.panel.setGeometry(panel_x, 8, width - panel_x - 8, height - (128 if compact else 80))
        self._panel_target = QPoint(panel_x, 8)
        desired = (
            target
            if target is not None
            else QPoint(bounds.left() + 24, bounds.bottom() - height - 24)
        )
        self._target = QPoint(
            max(bounds.left(), min(desired.x(), bounds.right() - width + 1)),
            max(bounds.top(), min(desired.y(), bounds.bottom() - height + 1)),
        )
        self._exit = QPoint(-width - 12, 0)
        self.panel.hide()
        self._panel_opacity.setOpacity(0)
        self.move(self._target)
        self.scene.move(self._exit)
        self.show()
        self.raise_()
        self._move_to(QPoint(), 950, QEasingCurve.Type.OutCubic)

    def _move_to(self, target: QPoint, duration: int, easing) -> None:
        self._animation.stop()
        self._animation.setDuration(duration)
        self._animation.setEasingCurve(easing)
        self._animation.setStartValue(self.scene.pos())
        self._animation.setEndValue(target)
        self._animation.start()

    def _movement_finished(self) -> None:
        if self.state == "entering":
            self.state = "revealing"
            self.character.set_pose("idle")
            self.panel.show()
            self._fade.setDuration(320)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
            self._panel_move.setDuration(420)
            self._panel_move.setEasingCurve(QEasingCurve.Type.OutBack)
            self._panel_move.setStartValue(self._panel_target + QPoint(-22, 16))
            self._panel_move.setEndValue(self._panel_target)
            self._panel_move.start()
        elif self.state == "leaving":
            self.hide()

    def _ready(self) -> None:
        if self.state != "revealing":
            return
        self.state = "waiting"
        self.actions.setEnabled(True)
        self._response_timer.start()

    def _timeout_snooze(self) -> None:
        if self.state == "waiting":
            self._emit_action("snooze")

    def _emit_action(self, action: str) -> None:
        # A double click or a timeout racing a click must never submit two actions.
        if self.state != "waiting" or action not in {"acknowledge", "snooze"}:
            return
        self._response_timer.stop()
        self.state = "reacting"
        self.actions.setEnabled(False)
        happy = action == "acknowledge"
        self.character.set_pose("reaction", "happy" if happy else "sad")
        self.bubble.setText(
            "You’ve got this!\nSee you in a little while."
            if happy
            else "Okay, a little later...\nI'll give you some space."
        )
        self.hint.setText("A little happy dance!" if happy else "Heading back for a little rest.")
        self._reaction_timer.start(1100 if happy else 1300)
        self.action_requested.emit(action)

    def _leave(self) -> None:
        if self.state != "reacting":
            return
        self.state = "leaving"
        self.character.set_pose("leaving", self.character.expression)
        self._fade.stop()
        self._fade.setDuration(700)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.start()
        self._move_to(self._exit, 1100, QEasingCurve.Type.InCubic)

    def _stop_motion(self) -> None:
        for animation in (self._animation, self._fade, self._panel_move):
            animation.stop()
        self._response_timer.stop()
        self._reaction_timer.stop()

    def hideEvent(self, event):
        self._stop_motion()
        self.state = "hidden"
        super().hideEvent(event)
