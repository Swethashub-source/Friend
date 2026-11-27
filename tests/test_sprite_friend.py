from types import SimpleNamespace

from PySide6.QtGui import QPixmap

from companion.character.sprite_friend import SpriteFriend


def test_default_art_is_embedded_and_works_outside_project(qtbot, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    friend = SpriteFriend()
    qtbot.addWidget(friend)
    assert friend.uses_default
    assert friend.sheet.hasAlphaChannel()
    assert "Nobita" in friend.accessibleName()
    for row in range(4):
        for column in range(4):
            assert friend.sheet.rect().contains(friend.source_rect(row, column))


def test_live_frames_change_face_limbs_and_direction(qtbot):
    friend = SpriteFriend()
    qtbot.addWidget(friend)
    friend.resize(192, 192)
    clock = [0]
    friend._clock = SimpleNamespace(elapsed=lambda: clock[0], restart=lambda: None)

    def render(pose, expression="neutral", milliseconds=0):
        clock[0] = milliseconds
        friend.set_pose(pose, expression)
        return friend.grab().toImage()

    idle = render("idle")
    assert idle != render("idle", milliseconds=3650)  # Eyes close, not just a translated bitmap.
    assert idle != render("reaction", "happy", 400)
    assert idle != render("reaction", "sad", 700)
    walk = render("walking")
    assert walk != render("walking", milliseconds=150)  # Different arm/leg pose.
    assert walk != render("leaving")  # Turns to face the exit.


def test_animation_stops_when_hidden_and_restarts(qtbot):
    friend = SpriteFriend()
    qtbot.addWidget(friend)
    friend.show()
    assert friend._frame_timer.isActive()
    friend.hide()
    assert not friend._frame_timer.isActive()
    friend.show()
    assert friend._frame_timer.isActive()


def test_pixel_fallback_survives_missing_default_resource(qtbot):
    friend = SpriteFriend()
    qtbot.addWidget(friend)
    friend.sheet = QPixmap()
    friend.set_portrait()
    friend.resize(192, 192)
    assert friend.caption == "YOUR PIXEL FRIEND"
    assert not friend.grab().isNull()
