"""Read public client configuration. Never load administrative credentials."""

import base64
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class CloudConfig:
    url: str = ""
    publishable_key: str = field(default="", repr=False)

    @property
    def issue(self) -> str | None:
        if not self.url or not self.publishable_key:
            return "Add the Supabase URL and publishable key to .env, then reload configuration."
        try:
            parsed = urlparse(self.url)
        except ValueError:
            return "SUPABASE_URL is not a valid HTTPS project URL."
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            return "SUPABASE_URL must be an HTTPS project origin without credentials or a path."
        if self.publishable_key.startswith("sb_publishable_"):
            return None
        # Legacy anon JWTs remain supported; reject privileged and malformed keys.
        try:
            parts = self.publishable_key.split(".")
            if len(parts) != 3:
                raise ValueError
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
            if payload.get("role") == "anon":
                return None
        except (ValueError, TypeError, AttributeError):
            pass
        return "Use a publishable or legacy anon key. Secret and service-role keys are rejected."


def load_config(path: Path | None = None) -> CloudConfig:
    # Explicit environment values take precedence. dotenv_values avoids stale .env values on reload.
    from dotenv import dotenv_values

    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else PROJECT_ROOT
    values = dotenv_values(path or base / ".env")
    return CloudConfig(
        url=(os.environ.get("SUPABASE_URL", values.get("SUPABASE_URL")) or "").strip().rstrip("/"),
        publishable_key=(
            os.environ.get("SUPABASE_PUBLISHABLE_KEY", values.get("SUPABASE_PUBLISHABLE_KEY")) or ""
        ).strip(),
    )
