import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QSettings

from companion.activity.tracker import ActivitySession, ActivityTracker
from companion.config import CloudConfig
from companion.dashboard.window import Dashboard
from companion.database.cloud import CloudError, CloudService, Snapshot
from companion.system.private_store import ActivityOutbox, PrivateStore

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows private storage")


def session():
    now = datetime.now(UTC)
    return ActivitySession(
        "f14c73afbf804c4da1f54b071ff80f89", now - timedelta(seconds=60), now, 60, 0
    )


def test_private_storage_is_encrypted_and_project_scoped(tmp_path):
    store = PrivateStore("https://one.example", tmp_path)
    store.write("session.bin", {"refresh_token": "sensitive-example-token"})
    assert b"sensitive-example-token" not in (store.root / "session.bin").read_bytes()
    assert store.read("session.bin")["refresh_token"] == "sensitive-example-token"
    assert PrivateStore("https://two.example", tmp_path).read("session.bin") is None
    assert (
        store.installation_id() == PrivateStore("https://one.example", tmp_path).installation_id()
    )
    (store.root / "session.bin").write_bytes(b"invalid")
    with pytest.raises(OSError):
        store.read("session.bin")


def test_failed_upload_survives_restart_and_account_switch(tmp_path):
    store = PrivateStore("https://one.example", tmp_path)
    box = ActivityOutbox(store)
    box.put("account-a", session())
    box.put("account-a", session())
    assert box.count("account-a") == 1
    service = CloudService(CloudConfig(), store)
    service.user_id = "account-b"
    service.ensure_session = lambda: None
    service.record_activity_session = MagicMock()
    assert service.sync_activity() == 0
    service.user_id = "account-a"
    service.record_activity_session.side_effect = CloudError("offline")
    with pytest.raises(CloudError):
        service.sync_activity()
    assert ActivityOutbox(PrivateStore("https://one.example", tmp_path)).count("account-a") == 1
    service.record_activity_session.side_effect = None
    assert service.sync_activity() == 1
    assert box.count("account-a") == 0


def test_remember_restore_rotation_and_explicit_signout(tmp_path):
    store = PrivateStore("https://one.example", tmp_path)
    service = CloudService(CloudConfig(), store)
    service._auth_changed("SIGNED_IN", SimpleNamespace(access_token="old", refresh_token="old-r"))
    client = MagicMock()
    client.auth.set_session.return_value.session = SimpleNamespace(
        access_token="new", refresh_token="new-r"
    )
    client.auth.get_user.return_value.user = SimpleNamespace(id="account-a", email="a@example.test")
    service._new_client = lambda: client
    service._prepare_workspace = MagicMock()
    service.refresh = lambda: "loaded"
    assert service.restore_session() == "loaded"
    client.auth.set_session.assert_called_once_with("old", "old-r")
    assert store.read("session.bin")["refresh_token"] == "new-r"
    service.disconnect()
    assert store.read("session.bin") is not None
    service.forget_session()
    assert store.read("session.bin") is None


def test_activity_checkpoints_preserve_totals_and_exclude_sleep():
    clock = [0]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    reader = SimpleNamespace(idle_seconds=lambda: 0)
    tracker = ActivityTracker(
        reader, clock=lambda: clock[0], wall_clock=lambda: start + timedelta(seconds=clock[0])
    )
    tracker.start(on_session=rows.append)
    for second in (15, 30, 45, 60, 75):
        clock[0] = second
        tracker.tick()
    clock[0] = 3600
    tracker.tick()
    tracker.stop()
    assert sum(row.active_seconds for row in rows) == 75
    assert all(row.ended_at - row.started_at <= timedelta(seconds=60) for row in rows)


def test_dashboard_consent_lock_resume_and_signout(qtbot, tmp_path, monkeypatch):
    from companion.dashboard import window as module

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    monkeypatch.setattr(module, "QSettings", lambda *args: settings)
    monkeypatch.setattr(
        module, "WindowsLastInputReader", lambda: SimpleNamespace(idle_seconds=lambda: 0)
    )
    service = CloudService(CloudConfig(), PrivateStore("https://test", tmp_path))
    window = Dashboard(service)
    qtbot.addWidget(window)
    window.snapshot = Snapshot("a", {"id": "account-a"}, [], datetime.now(UTC))
    window._update_controls()
    window.activity_enabled.setChecked(True)
    assert window.activity_timer.isActive()
    assert window.activity_tracker._on_session is not None
    window._handle_system_event("lock")
    window._handle_system_event("sleep")
    window._handle_system_event("resume")
    assert window.activity_tracker is None
    window._handle_system_event("unlock")
    assert window.activity_timer.isActive()
    window.sign_out()
    assert window.activity_tracker is None
    assert not window.activity_enabled.isChecked()
    window.snapshot = Snapshot("b", {"id": "account-b"}, [], datetime.now(UTC))
    window.start_activity_if_enabled()
    assert window.activity_tracker is None
    window.close()
