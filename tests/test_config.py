import base64
import json

import pytest

from companion.config import CloudConfig, load_config


def token(role):
    payload = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


@pytest.mark.parametrize("key", ["sb_secret_private", token("service_role"), "broken", "x.@@.y"])
def test_privileged_or_malformed_keys_rejected(key):
    assert CloudConfig("https://project.supabase.co", key).issue


@pytest.mark.parametrize("key", ["sb_publishable_example", token("anon")])
def test_public_client_keys_accepted(key):
    assert CloudConfig("https://project.supabase.co", key).issue is None


@pytest.mark.parametrize(
    "url",
    [
        "http://project.supabase.co",
        "https://user:pw@host",
        "file:///a",
        "https://host/path",
        "https://host?key=secret",
        "https://[bad",
    ],
)
def test_unsafe_urls_rejected(url):
    assert CloudConfig(url, "sb_publishable_example").issue


def test_missing_config_and_secret_repr():
    assert CloudConfig().issue
    assert "private-value" not in repr(CloudConfig("https://host", "private-value"))


def test_reload_reads_new_file_without_stale_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    path = tmp_path / ".env"
    path.write_text(
        "SUPABASE_URL=https://one.supabase.co\nSUPABASE_PUBLISHABLE_KEY=sb_publishable_a"
    )
    assert load_config(path).url == "https://one.supabase.co"
    path.write_text(
        "SUPABASE_URL=https://two.supabase.co\nSUPABASE_PUBLISHABLE_KEY=sb_publishable_b"
    )
    assert load_config(path).url == "https://two.supabase.co"
    monkeypatch.setenv("SUPABASE_URL", "https://override.supabase.co")
    assert load_config(path).url == "https://override.supabase.co"
