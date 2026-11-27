from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image

from companion.character.cache import BUCKET, CharacterCache
from companion.config import CloudConfig
from companion.database.cloud import CloudError, CloudService
from companion.system.private_store import PrivateStore


@pytest.fixture
def storage(tmp_path):
    config = CloudConfig("https://example.supabase.co", "sb_publishable_example")
    service = CloudService(config, PrivateStore(config.url, tmp_path / "appdata"))
    service.user_id = "user-a"
    service.client = MagicMock()
    service.client.auth.get_session.return_value = SimpleNamespace(
        expires_at=datetime.now(UTC).timestamp() + 3000
    )
    table = service.client.table.return_value
    table.select.return_value.limit.return_value.execute.return_value.data = []
    table.insert.side_effect = lambda row: SimpleNamespace(
        execute=lambda: SimpleNamespace(data=[{"id": "character-a", **row}])
    )
    source = tmp_path / "original.png"
    Image.new("RGBA", (32, 24), "green").save(source)
    return service, source


def save(storage):
    service, source = storage
    # Caller-provided dimensions are deliberately wrong; the file is authoritative.
    return service.create_character("Milo", str(source), 1, 1)


def test_saved_character_survives_moved_original(storage):
    service, source = storage
    original = source.read_bytes()
    row = save(storage)
    source.rename(source.with_name("moved.png"))
    assert Path(row["local_image_path"]).read_bytes() == original
    assert row["storage_object_path"].startswith("user-a/")
    assert (row["width"], row["height"]) == (32, 24)
    payload = service.client.table.return_value.insert.call_args.args[0]
    assert payload["local_image_path"] is None
    service.client.storage.from_.assert_called_with(BUCKET)
    service.client.storage.from_.return_value.upload.assert_called_once_with(
        row["storage_object_path"], original, {"content-type": "image/png", "upsert": "false"}
    )


@pytest.mark.parametrize("damage", ["delete", "corrupt"])
def test_cloud_restores_missing_or_corrupt_cache_after_restart(storage, damage):
    service, source = storage
    original = source.read_bytes()
    row = save(storage)
    cached = Path(row["local_image_path"])
    source.unlink()
    if damage == "delete":
        cached.unlink()
    else:
        cached.write_bytes(b"broken image")
    restarted = CloudService(service.config, service.store)
    restarted.client, restarted.user_id = service.client, service.user_id
    service.client.storage.from_.return_value.download.return_value = original
    restored = restarted._load_character_image(row)
    assert Path(restored["local_image_path"]).read_bytes() == original
    assert "image_error" not in restored


def test_refresh_resolves_cloud_images(storage):
    service, source = storage
    row = save(storage)
    query = service.client.table.return_value.select.return_value.order.return_value
    query.execute.return_value.data = [row]
    Path(row["local_image_path"]).unlink()
    service.client.storage.from_.return_value.download.return_value = source.read_bytes()
    snapshot = service.refresh()
    assert Path(snapshot.characters[0]["local_image_path"]).is_file()
    service.client.storage.from_.return_value.download.assert_called_once_with(
        row["storage_object_path"]
    )


def test_valid_cache_works_without_storage_connection(storage):
    service, _ = storage
    row = save(storage)
    service.client.storage.from_.return_value.download.side_effect = RuntimeError("offline")
    loaded = service._load_character_image(row)
    assert Path(loaded["local_image_path"]).is_file()
    service.client.storage.from_.return_value.download.assert_not_called()


def test_download_failure_keeps_profile_and_can_be_retried(storage):
    service, source = storage
    row = save(storage)
    Path(row["local_image_path"]).unlink()
    bucket = service.client.storage.from_.return_value
    bucket.download.side_effect = RuntimeError("secret-token")
    failed = service._load_character_image(row)
    assert failed["local_image_path"] == ""
    assert "secret-token" not in failed["image_error"]
    assert failed["id"] == row["id"]
    bucket.download.side_effect = None
    bucket.download.return_value = source.read_bytes()
    recovered = service._load_character_image(row)
    assert Path(recovered["local_image_path"]).is_file()


def test_upload_failure_never_records_cloud_backup(storage):
    service, _ = storage
    service.client.storage.from_.return_value.upload.side_effect = RuntimeError("secret-token")
    with pytest.raises(CloudError, match="Could not back up") as error:
        save(storage)
    assert "secret-token" not in str(error.value)
    service.client.table.return_value.insert.assert_not_called()


def test_account_switch_cannot_reuse_another_accounts_image(storage):
    service, _ = storage
    row = save(storage)
    service.user_id = "user-b"
    loaded = service._load_character_image(row)
    assert loaded["local_image_path"] == ""
    assert "image_error" in loaded
    service.client.storage.from_.return_value.download.assert_not_called()


def test_cache_is_scoped_and_does_not_trust_object_paths(tmp_path):
    cache = CharacterCache(tmp_path)
    object_path = "../../outside.png"
    path = cache.path("user-a", object_path)
    assert path.is_relative_to(tmp_path)
    assert path != cache.path("user-b", object_path)
    assert path != CharacterCache(tmp_path / "other-project").path("user-a", object_path)


def test_invalid_cloud_image_does_not_replace_cache(storage):
    service, _ = storage
    row = save(storage)
    cached = Path(row["local_image_path"])
    cached.unlink()
    service.client.storage.from_.return_value.download.return_value = b"not an image"
    loaded = service._load_character_image(row)
    assert loaded["local_image_path"] == ""
    assert not cached.exists()
    assert not list(cached.parent.glob("*.tmp"))


def test_legacy_character_is_not_silently_uploaded(storage):
    service, source = storage
    legacy = {"id": "old", "local_image_path": str(source), "storage_object_path": None}
    assert service._load_character_image(legacy) == legacy
    service.client.storage.from_.assert_not_called()
