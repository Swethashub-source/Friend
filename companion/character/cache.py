"""Disposable, account-scoped image copies; the private cloud object is authoritative."""

import hashlib
from pathlib import Path
from uuid import uuid4

from companion.character.profile import MAX_BYTES, CharacterImageError, inspect_image

BUCKET = "companion-characters"
FORMATS = {
    "PNG": ("png", "image/png"),
    "JPEG": ("jpg", "image/jpeg"),
    "WEBP": ("webp", "image/webp"),
}


class CharacterCache:
    def __init__(self, root: Path):
        self.root = root / "characters"

    def path(self, user_id: str, object_path: str) -> Path:
        # Compact opaque names also work on Windows without long-path support.
        owner = hashlib.sha256(user_id.encode()).hexdigest()[:24]
        key = hashlib.sha256(object_path.encode()).hexdigest()[:32]
        return self.root / owner / key

    def put(self, user_id: str, object_path: str, content: bytes) -> Path:
        if len(content) > MAX_BYTES:
            raise CharacterImageError("Character images must be 8 MB or smaller.")
        target = self.path(user_id, object_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{uuid4().hex[:16]}.tmp")
        try:
            temporary.write_bytes(content)
            inspect_image(temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target
