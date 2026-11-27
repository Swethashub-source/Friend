import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QPushButton

from companion.character.overlay import CharacterOverlay
from companion.character.profile import CharacterImageError, inspect_image


def test_character_image_validation_accepts_png(tmp_path):
    path = tmp_path / "friend.png"
    Image.new("RGBA", (40, 30), (10, 20, 30, 200)).save(path)
    result = inspect_image(path)
    assert result.format == "PNG"
    assert (result.width, result.height) == (40, 30)


def test_character_image_validation_rejects_non_image(tmp_path):
    path = tmp_path / "payload.txt"
    path.write_text("not an image")
    with pytest.raises(CharacterImageError, match="readable"):
        inspect_image(path)


def test_character_image_validation_rejects_unsupported_format(tmp_path):
    path = tmp_path / "friend.bmp"
    Image.new("RGB", (10, 10)).save(path)
    with pytest.raises(CharacterImageError, match="PNG, JPG, or WebP"):
        inspect_image(path)


def test_overlay_times_out_as_one_snooze(qtbot, tmp_path):
    path = tmp_path / "friend.png"
    Image.new("RGBA", (40, 30), (10, 20, 30, 200)).save(path)
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    actions = []
    overlay.action_requested.connect(actions.append)
    overlay.show_reminder(path, "Stretch", "Move")
    assert not overlay._response_timer.isActive()
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    overlay._timeout_snooze()
    assert actions == ["snooze"]
    assert overlay.isVisible()
    assert overlay.character.expression == "sad"
    overlay._timeout_snooze()
    assert actions == ["snooze"]
    qtbot.waitUntil(lambda: not overlay.isVisible(), timeout=4000)
    assert not overlay.isVisible()
    assert not overlay.character._frame_timer.isActive()


@pytest.mark.parametrize(
    ("button", "action", "expression"),
    [
        ("acknowledge", "acknowledge", "happy"),
        ("snooze", "snooze", "sad"),
    ],
)
@pytest.mark.parametrize("uploaded", [False, True])
def test_reaction_stays_visible_then_exits_once(
    qtbot, tmp_path, button, action, expression, uploaded
):
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    actions = []
    overlay.action_requested.connect(actions.append)
    path = tmp_path / "portrait.png"
    if uploaded:
        Image.new("RGBA", (40, 30), (10, 200, 30, 200)).save(path)
    overlay.show_reminder(str(path) if uploaded else "", "Stretch", "A little break")
    assert overlay.character.portrait.isNull() is not uploaded
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    assert overlay.actions.isEnabled()
    assert overlay._response_timer.isActive()
    qtbot.mouseClick(getattr(overlay, button), Qt.MouseButton.LeftButton)
    overlay._emit_action(action)  # Repeated clicks and a racing timeout are ignored.
    overlay._timeout_snooze()
    assert actions == [action]
    assert overlay.state == "reacting"
    assert overlay.isVisible()
    assert not overlay.actions.isEnabled()
    assert overlay.character.expression == expression
    qtbot.waitUntil(lambda: overlay.state == "leaving", timeout=2000)
    assert overlay.character.expression == expression
    qtbot.waitUntil(lambda: not overlay.isVisible(), timeout=2500)
    assert actions == [action]


def test_hide_cancels_animation_and_late_timeout(qtbot):
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    actions = []
    overlay.action_requested.connect(actions.append)
    overlay.show_reminder("", "Private reminder", "Message")
    overlay.hide()
    qtbot.wait(1500)
    assert overlay.state == "hidden"
    assert not overlay._response_timer.isActive()
    assert not overlay.character._frame_timer.isActive()
    assert actions == []
    overlay.show_reminder("", "Next reminder", "New message")
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    assert overlay.character._frame_timer.isActive()
    overlay.close()


def test_important_message_and_actions_are_visible_without_reveal(qtbot):
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    actions = []
    overlay.action_requested.connect(actions.append)
    overlay.show_reminder("", "<b>Private</b>", "Actual message", important=True)
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    assert "Actual message" in overlay.bubble.text()
    assert overlay.bubble.textFormat() == Qt.TextFormat.PlainText
    assert overlay.acknowledge.isVisible()
    assert overlay.snooze.isVisible()
    assert "IMPORTANT" in overlay.caption.text()
    assert {button.text() for button in overlay.findChildren(QPushButton)} == {
        "Acknowledge",
        "Snooze",
    }
    assert actions == []
    overlay.acknowledge.click()
    assert actions == ["acknowledge"]
    assert overlay.character.expression == "happy"
    overlay.close()


def test_native_window_stays_fixed_while_scene_enters_and_leaves(qtbot):
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    overlay.show_reminder("", "Stretch", "Message", target=QPoint(20, 20))
    window_position = overlay.pos()
    assert overlay.scene.pos().x() < 0
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    assert overlay.pos() == window_position
    assert overlay.scene.pos() == QPoint()
    assert overlay.acknowledge.font().pointSizeF() > 0
    assert overlay.bubble.font().pointSizeF() > 0
    overlay.snooze.click()
    qtbot.waitUntil(lambda: overlay.state == "leaving", timeout=2000)
    qtbot.wait(200)
    assert overlay.scene.pos().x() < 0
    assert overlay.pos() == window_position
    overlay.close()


def test_small_negative_origin_screen_keeps_controls_inside(qtbot, monkeypatch):
    class Screen:
        def availableGeometry(self):
            return QRect(-480, -200, 480, 600)

    monkeypatch.setattr(QApplication, "screenAt", lambda point: Screen())
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    overlay.show_reminder("", "Long reminder", "Message " * 125, target=QPoint(-470, 0))
    assert overlay._exit.x() < -480
    qtbot.waitUntil(lambda: overlay.state == "waiting", timeout=3000)
    assert Screen().availableGeometry().contains(overlay.geometry())
    assert overlay.rect().contains(overlay.panel.geometry())
    for button in (overlay.acknowledge, overlay.snooze):
        bounds = QRect(button.mapTo(overlay.panel, QPoint()), button.size())
        assert overlay.panel.rect().contains(bounds)
    assert overlay.message_scroll.verticalScrollBar().maximum() > 0
    overlay.close()


def test_uploaded_portrait_is_optional_and_missing_image_uses_nobita(qtbot, tmp_path):
    path = tmp_path / "portrait.png"
    Image.new("RGB", (20, 20), "green").save(path)
    overlay = CharacterOverlay()
    qtbot.addWidget(overlay)
    overlay.show_reminder("", "Reminder", "Message")
    assert overlay.character.uses_default
    overlay.show_reminder(path, "Reminder", "Message")
    assert not overlay.character.portrait.isNull()
    assert overlay.caption.text() == "YOUR FRIEND"
    overlay.show_reminder(tmp_path / "missing.png", "Reminder", "Message")
    assert overlay.character.portrait.isNull()
    invalid = tmp_path / "invalid.png"
    invalid.write_bytes(b"not an image")
    overlay.show_reminder(invalid, "Reminder", "Message")
    assert overlay.character.portrait.isNull()
    assert overlay.character.uses_default
    assert overlay.caption.text() == "NOBITA · YOUR FRIEND"
    overlay.close()
