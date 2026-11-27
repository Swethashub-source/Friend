import threading
from datetime import UTC, datetime

import pytest
from PIL import Image
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QLineEdit

from companion.config import CloudConfig
from companion.dashboard.window import Dashboard
from companion.database.cloud import CloudError, CloudService, Snapshot


@pytest.fixture(autouse=True)
def isolated_dashboard_settings(monkeypatch, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("companion.dashboard.window.QSettings", lambda *args: settings)


def test_saved_character_automatically_replaces_default_and_survives_reload(qtbot, tmp_path):
    path = tmp_path / "my-character.png"
    Image.new("RGB", (40, 30), "red").save(path)
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    window.snapshot = Snapshot("test@example.com", {"id": "a"}, [], datetime.now(UTC))
    window._show_reminder({"id": "first", "title": "Stretch"})
    assert window.character_overlay.character.portrait.isNull()
    window.character_overlay.hide()

    window._success("create_character", {"id": "character", "local_image_path": str(path)})
    window._show_reminder({"id": "second", "title": "Stretch"})
    assert not window.character_overlay.character.portrait.isNull()
    assert "automatically" in window.character_message.text()
    window.character_overlay.hide()

    restored = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(restored)
    qtbot.addWidget(restored.character_overlay)
    restored.snapshot = window.snapshot
    restored._restore_character_choice()
    restored._show_reminder({"id": "third", "title": "Stretch"})
    assert not restored.character_overlay.character.portrait.isNull()
    restored.close()
    window.close()


def test_unsaved_character_preview_does_not_replace_saved_reminder_character(qtbot, tmp_path):
    saved_path, preview_path = tmp_path / "saved.png", tmp_path / "preview.png"
    Image.new("RGB", (20, 20), "red").save(saved_path)
    Image.new("RGB", (20, 20), "blue").save(preview_path)
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    window.snapshot = Snapshot(
        "test@example.com",
        {"id": "a"},
        [],
        datetime.now(UTC),
        characters=[{"local_image_path": str(saved_path)}],
    )
    window.use_default_character.setChecked(False)
    window.character_path.setText(str(preview_path))
    window.preview_character_reminder()
    assert (
        window.character_overlay.character.portrait.toImage().pixelColor(0, 0).name() == "#0000ff"
    )
    assert window._shown_reminder is None
    window.character_overlay.hide()
    window._show_reminder({"id": "saved", "title": "Stretch"})
    assert (
        window.character_overlay.character.portrait.toImage().pixelColor(0, 0).name() == "#ff0000"
    )
    window.close()


def test_missing_cloud_character_cache_triggers_background_refresh(qtbot, monkeypatch, tmp_path):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    cached = tmp_path / "cached-without-extension"
    Image.new("RGB", (20, 20), "green").save(cached, format="PNG")
    window.snapshot = Snapshot(
        "test@example.com", {"id": "a"}, [], datetime.now(UTC),
        characters=[{
            "storage_object_path": "a/portrait.png", "local_image_path": str(cached),
        }],
    )
    refreshes = []
    window.use_default_character.setChecked(False)
    monkeypatch.setattr(window, "refresh", lambda: refreshes.append(True))
    window._retry()
    assert refreshes == []
    window._show_reminder({"id": "cached", "title": "Stretch"})
    assert not window.character_overlay.character.portrait.isNull()
    window.character_overlay.hide()
    cached.unlink()
    window._retry()
    assert refreshes == [True]
    window.close()


def test_character_upload_error_is_visible_in_studio(qtbot):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    window._failure("create_character", "Could not back up the character.")
    assert window.character_message.text() == "Could not back up the character."
    window.close()


def test_nobita_choice_is_default_and_saved_per_account(qtbot, tmp_path):
    path = tmp_path / "custom.png"
    Image.new("RGB", (20, 20), "red").save(path)
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    first = Snapshot(
        "a@example.com", {"id": "a"}, [], datetime.now(UTC),
        characters=[{"local_image_path": str(path)}],
    )
    window.snapshot = first
    window._restore_character_choice()
    assert window.use_default_character.isChecked()
    assert window._character_image_path() == ""
    window.use_default_character.setChecked(False)
    assert window._character_image_path() == str(path)
    window.snapshot = Snapshot("b@example.com", {"id": "b"}, [], datetime.now(UTC))
    window._restore_character_choice()
    assert window.use_default_character.isChecked()
    window.snapshot = first
    window._restore_character_choice()
    assert not window.use_default_character.isChecked()
    window.use_default_character.setChecked(True)
    window._show_reminder({"id": "nobita", "title": "Stretch"})
    assert window.character_overlay.character.uses_default
    window.close()


def test_character_preview_works_without_login_and_does_not_submit(qtbot, monkeypatch):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    qtbot.addWidget(window.character_overlay)
    submitted = []
    monkeypatch.setattr(window, "_submit", lambda *args: submitted.append(args))
    window.preview_character_button.click()
    assert window.character_overlay.isVisible()
    assert window._shown_reminder is None
    qtbot.waitUntil(lambda: window.character_overlay.state == "waiting", timeout=3000)
    window.character_overlay.acknowledge.click()
    assert window.character_overlay.character.expression == "happy"
    assert submitted == []
    window.close()


def test_popup_actions_wait_for_busy_worker_and_use_database_status(qtbot, monkeypatch):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    window.snapshot = Snapshot("test@example.com", {"id": "a"}, [], datetime.now(UTC))
    saved = []
    monkeypatch.setattr(window.service, "set_occurrence_status", lambda *args: saved.append(args))
    monkeypatch.setattr(window, "_submit", lambda name, call: call())
    window.busy = True
    window._shown_reminder = {"id": "occurrence-1"}
    window._handle_overlay_action("acknowledge")
    assert saved == []
    window.busy = False
    window._flush_reminder_actions()
    assert saved == [("occurrence-1", "acknowledged")]
    window._shown_reminder = {"id": "occurrence-2"}
    window._handle_overlay_action("snooze")
    assert saved[-1] == ("occurrence-2", "snoozed")
    window.close()


def test_unchanged_cloud_refresh_does_not_redeliver_shown_snooze(qtbot, monkeypatch):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "start_activity_if_enabled", lambda: None)

    def snapshot(due):
        return Snapshot(
            "test@example.com",
            {"id": "a"},
            [],
            datetime.now(UTC),
            occurrences=[{"id": "occurrence-1", "status": "snoozed", "due_at": due}],
        )

    window.snapshot = snapshot("2026-11-20T10:00:00+00:00")
    window._delivered_occurrences.add("occurrence-1")
    window._success("refresh", snapshot("2026-11-20T10:00:00+00:00"))
    assert "occurrence-1" in window._delivered_occurrences
    window._success("refresh", snapshot("2026-11-20T10:10:00+00:00"))
    assert "occurrence-1" not in window._delivered_occurrences
    window.close()


class FakeCloud(CloudService):
    def __init__(self):
        super().__init__(CloudConfig("https://example.supabase.co", "sb_publishable_example"))
        self.fail = False
        self.release = threading.Event()

    def sign_in(self, email, password):
        assert self.release.wait(3)
        return Snapshot(email, {"id": "a"}, [{"name": "Health"}], datetime.now(UTC))

    def refresh(self):
        if self.fail:
            raise CloudError("Cloud unavailable")
        return Snapshot("a@example.com", {"id": "a"}, [{"name": "Health"}], datetime.now(UTC))


def test_unconfigured_startup_navigation_and_theme(qtbot):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    window.show()
    assert not window.sign_in_button.isEnabled()
    assert window.reminder_date.font().pointSizeF() > 0
    assert window.reminder_time.font().pointSizeF() > 0
    window.nav[1].click()
    assert window.pages.currentIndex() == 1
    window.theme_button.click()
    assert window.dark
    window.close()


def test_password_visibility_is_local_and_hidden_by_default(qtbot):
    window = Dashboard(CloudService(CloudConfig()))
    qtbot.addWidget(window)
    assert window.password.echoMode() == QLineEdit.EchoMode.Password
    window.password.setText("private-password")
    window.password_view.setChecked(True)
    assert window.password.echoMode() == QLineEdit.EchoMode.Normal
    assert window.password.text() == "private-password"
    window.password_view.setChecked(False)
    assert window.password.echoMode() == QLineEdit.EchoMode.Password
    window.close()


def test_cloud_work_does_not_block_ui_and_retry_recovers(qtbot):
    service = FakeCloud()
    window = Dashboard(service)
    qtbot.addWidget(window)
    window.show()
    window.email.setText("a@example.com")
    window.password.setText("private-password")
    window.password_view.setChecked(True)
    window.sign_in_button.click()
    assert window.password.text() == ""
    assert window.busy
    assert not window.sign_in_button.isEnabled()
    # The Qt event loop must remain responsive while the worker waits.
    heartbeat = []
    QTimer.singleShot(0, lambda: heartbeat.append(True))
    qtbot.waitUntil(lambda: bool(heartbeat))
    window.nav[2].click()
    assert window.pages.currentIndex() == 2
    service.release.set()
    qtbot.waitUntil(lambda: not window.busy)
    assert window.snapshot.email == "a@example.com"
    assert not window.password_view.isChecked()
    assert window.resend_confirmation_button.isHidden()
    service.fail = True
    window.refresh()
    qtbot.waitUntil(lambda: not window.busy)
    assert window.stale and window.snapshot is not None
    service.fail = False
    window._retry()
    qtbot.waitUntil(lambda: not window.busy)
    assert not window.stale
    window.sign_out()
    assert window.snapshot is None
    assert window.email.text() == ""
    window.close()
