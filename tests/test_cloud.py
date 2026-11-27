from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from companion.config import CloudConfig
from companion.database.cloud import CloudError, CloudService, Snapshot
from companion.scheduler.models import ReminderDraft, SchedulingMode


def fake_service():
    service = CloudService(CloudConfig("https://example.supabase.co", "sb_publishable_example"))
    client = MagicMock()
    client.auth.sign_in_with_password.return_value = SimpleNamespace(
        user=SimpleNamespace(id="user-a", email="a@example.com"), session=object()
    )
    client.auth.get_session.return_value = SimpleNamespace(
        expires_at=datetime.now(UTC).timestamp() + 3000
    )
    profile = client.table.return_value.select.return_value.eq.return_value
    profile.single.return_value.execute.return_value.data = {"id": "user-a"}
    profile.order.return_value.execute.return_value.data = [{"name": "Health"}]
    profile.eq.return_value.order.return_value.execute.return_value.data = [{"name": "Health"}]
    service._new_client = lambda: client
    return service, client


def test_sign_in_bootstraps_and_reads_database_data():
    service, client = fake_service()
    snapshot = service.sign_in("a@example.com", "password")
    assert snapshot.email == "a@example.com"
    assert snapshot.categories == [{"name": "Health"}]
    client.rpc.assert_called_once_with("bootstrap_companion", {})
    client.table.return_value.select.return_value.eq.assert_any_call("id", "user-a")
    client.table.return_value.select.return_value.eq.assert_any_call("archived", False)


def test_bootstrap_failure_drops_partial_session_and_redacts_payload():
    service, client = fake_service()
    client.rpc.side_effect = RuntimeError("sensitive-token-and-email")
    with pytest.raises(CloudError, match="migrations 001") as error:
        service.sign_in("a@example.com", "password")
    assert "sensitive-token" not in str(error.value)
    assert service.client is None
    assert service.user_id is None


def test_expired_session_refreshes_before_read():
    service, client = fake_service()
    service.sign_in("a@example.com", "password")
    client.auth.get_session.return_value.expires_at = 0
    service.refresh()
    client.auth.refresh_session.assert_called_once()


def test_network_failure_keeps_session_for_retry_but_redacts_error():
    service, client = fake_service()
    service.sign_in("a@example.com", "password")
    client.table.side_effect = RuntimeError("private-response")
    with pytest.raises(CloudError, match="Cloud unavailable") as error:
        service.refresh()
    assert "private-response" not in str(error.value)
    assert service.user_id == "user-a"
    service.disconnect()
    assert service.client is None


def test_auth_failure_does_not_retain_password_or_session():
    service, client = fake_service()
    client.auth.sign_in_with_password.side_effect = RuntimeError("secret-password")
    with pytest.raises(CloudError) as error:
        service.sign_in("a@example.com", "secret-password")
    assert "secret-password" not in str(error.value)
    assert service.client is None


def test_signup_message_reflects_email_confirmation_setting():
    service, client = fake_service()
    client.auth.sign_up.return_value = SimpleNamespace(session=None, user=None)
    message = service.sign_up("a@example.com", "password")
    assert "no login session" in message
    client.auth.sign_up.return_value = SimpleNamespace(
        session=object(), user=SimpleNamespace(id="user-a", email="b@example.com")
    )
    snapshot = service.sign_up("b@example.com", "password")
    assert isinstance(snapshot, Snapshot)
    assert snapshot.email == "b@example.com"


def test_sdk_client_construction_without_network():
    service = CloudService(CloudConfig("https://example.supabase.co", "sb_publishable_example"))
    client = service._new_client()
    assert client is not None


def test_active_use_draft_rejects_a_clock_time():
    draft = ReminderDraft(
        title="Stretch",
        message="Move",
        category_id="category",
        mode=SchedulingMode.ACTIVE_USE,
        interval_minutes=30,
        scheduled_time=datetime.now(UTC).time(),
    )
    with pytest.raises(ValueError, match="cannot have a scheduled clock time"):
        draft.validate()
