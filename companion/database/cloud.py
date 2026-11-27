"""Cloud operations. Call only from the serial background worker."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from supabase import Client, ClientOptions, create_client

from companion.character.cache import BUCKET, FORMATS, CharacterCache
from companion.character.profile import MAX_BYTES, inspect_image
from companion.config import CloudConfig
from companion.scheduler.models import ReminderDraft
from companion.scheduler.recurrence import fixed_occurrences
from companion.system.private_store import ActivityOutbox, PrivateStore


class CloudError(Exception):
    """A safe, user-facing error that contains no server payload or credentials."""


@dataclass(frozen=True)
class Snapshot:
    email: str
    profile: dict[str, Any]
    categories: list[dict[str, Any]]
    fetched_at: datetime
    reminders: list[dict[str, Any]] = field(default_factory=list)
    occurrences: list[dict[str, Any]] = field(default_factory=list)
    characters: list[dict[str, Any]] = field(default_factory=list)
    activity_summaries: list[dict[str, Any]] = field(default_factory=list)


class CloudService:
    def __init__(self, config: CloudConfig, store: PrivateStore | None = None):
        self.config = config
        self.store = store
        self.character_cache = CharacterCache((store or PrivateStore(config.url)).root)
        self.outbox = ActivityOutbox(store) if store else None
        self.installation_id = "desktop"
        self.client: Client | None = None
        self.user_id: str | None = None
        self.email = ""

    def _new_client(self) -> Client:
        if self.config.issue:
            raise CloudError(self.config.issue)
        client = create_client(
            self.config.url,
            self.config.publishable_key,
            options=ClientOptions(
                persist_session=False,
                auto_refresh_token=False,
                postgrest_client_timeout=10,
                storage_client_timeout=10,
            ),
        )
        if self.store:
            client.auth.on_auth_state_change(self._auth_changed)
        return client

    def _auth_changed(self, event, session) -> None:
        if not self.store:
            return
        if session:
            self.store.write(
                "session.bin",
                {
                    "access_token": session.access_token,
                    "refresh_token": session.refresh_token,
                },
            )
        elif event == "SIGNED_OUT":
            self.store.remove("session.bin")

    def restore_session(self) -> Snapshot | None:
        if not self.store:
            return None
        try:
            saved = self.store.read("session.bin")
            if not saved:
                return None
            self.client = self._new_client()
            result = self.client.auth.set_session(saved["access_token"], saved["refresh_token"])
            # Validate with Auth rather than trusting the local JWT's user fields.
            user = self.client.auth.get_user().user
            if not user or not result.session:
                raise ValueError("Missing session")
            self.user_id, self.email = str(user.id), user.email or ""
            self._auth_changed("SIGNED_IN", result.session)
            self._prepare_workspace()
            return self.refresh()
        except Exception:
            self.disconnect()
            raise CloudError(
                "Could not reconnect. Check your connection or sign in again. "
                "Saved activity remains queued for its original account."
            ) from None

    def _prepare_workspace(self) -> None:
        self.client.rpc("bootstrap_companion", {}).execute()
        if self.store:
            self.installation_id = self.store.installation_id()
            self.client.rpc(
                "register_companion_device",
                {
                    "p_installation_id": self.installation_id,
                    "p_label": "Windows laptop",
                },
            ).execute()

    def ensure_session(self) -> None:
        if not self.client or not self.user_id:
            raise CloudError("Sign in to connect your workspace.")
        session = self.client.auth.get_session()
        if not session:
            raise CloudError("Your session has ended. Sign in again.")
        if (session.expires_at or 0) <= datetime.now(UTC).timestamp() + 60:
            self.client.auth.refresh_session()

    def sync_activity(self) -> int:
        self.ensure_session()
        if not self.outbox:
            return 0
        sent = 0
        for name, row in self.outbox.pending(self.user_id):
            self.record_activity_session(
                row["id"],
                self.installation_id,
                datetime.fromisoformat(row["started_at"]),
                datetime.fromisoformat(row["ended_at"]),
                row["active_seconds"],
                row["idle_seconds"],
            )
            self.store.remove(name)  # Only after a successful server response.
            sent += 1
            if sent == 50:
                break
        return sent

    def forget_session(self) -> None:
        if self.store:
            self.store.remove("session.bin")
        self.disconnect()

    def sign_in(self, email: str, password: str) -> Snapshot:
        if not email.strip() or not password:
            raise CloudError("Enter your email address and password.")
        try:
            self.client = self._new_client()
            result = self.client.auth.sign_in_with_password(
                {
                    "email": email.strip(),
                    "password": password,
                }
            )
            if not result.user or not result.session:
                raise CloudError("No sign-in session returned. Confirm your email and try again.")
            self.user_id = str(result.user.id)
            self.email = result.user.email or email.strip()
        except Exception as exc:
            self.disconnect()
            if isinstance(exc, CloudError):
                raise
            raise CloudError(self._auth_failure_message(exc)) from None
        try:
            self._prepare_workspace()
            return self.refresh()
        except Exception:
            self.disconnect()
            raise CloudError(
                "Signed in, but workspace registration failed. Apply migrations 001–006, "
                "check connectivity, or ask the administrator to release your old installation."
            ) from None

    def sign_up(self, email: str, password: str, display_name: str = "") -> str | Snapshot:
        if "@" not in email or len(password) < 8:
            raise CloudError("Enter an email address and a password of at least 8 characters.")
        client = self._new_client()
        try:
            result = client.auth.sign_up(
                {
                    "email": email.strip(),
                    "password": password,
                    "options": {"data": {"display_name": display_name.strip()[:100]}},
                }
            )
            session = getattr(result, "session", None)
            user = getattr(result, "user", None)
            if session and user:
                self.client = client
                self.user_id = str(user.id)
                self.email = user.email or email.strip()
                self._auth_changed("SIGNED_IN", session)
                try:
                    self._prepare_workspace()
                    return self.refresh()
                except Exception:
                    self.disconnect()
                    raise CloudError(
                        "Account created, but workspace setup failed. Apply migrations 001–006, "
                        "check connectivity, or ask the administrator to release this installation."
                    ) from None
            return (
                "Account created, but Supabase returned no login session. "
                "The account may require email confirmation, the email may already exist, "
                "or this installation may be using different project settings. "
                "Check Authentication "
                "→ Users, then try Sign in."
            )
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Account request failed. Check connectivity, project status, signup settings, "
                "and password requirements."
            ) from None

    @staticmethod
    def _auth_failure_message(error: Exception) -> str:
        detail = str(error).lower()
        if "email not confirmed" in detail or "email_not_confirmed" in detail:
            return (
                "This email is not confirmed. Ask Supabase to resend the confirmation email, "
                "or confirm the account in Authentication → Users."
            )
        if "invalid login credentials" in detail or "invalid_credentials" in detail:
            return "The email or password is incorrect. Check the spelling and try again."
        if any(
            token in detail for token in ("timed out", "timeout", "connection", "name resolution")
        ):
            return "Friend cannot reach Supabase. Check your internet connection and try again."
        if "project" in detail and ("not found" in detail or "does not exist" in detail):
            return (
                "The configured Supabase project could not be found. "
                "Ask the administrator to check its URL."
            )
        return (
            "Could not sign in. Check the email, password, email-confirmation setting, "
            "internet connection, and Supabase project configuration."
        )

    def resend_confirmation(self, email: str) -> str:
        if "@" not in email:
            raise CloudError("Enter the email address used for signup first.")
        try:
            client = self._new_client()
            client.auth.resend({"type": "signup", "email": email.strip()})
            return (
                "If this account needs confirmation, Supabase sent another email. "
                "Check spam and promotions."
            )
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Friend could not request a confirmation email. "
                "Check the project connection and try again."
            ) from None

    def check_service(self) -> str:
        if self.config.issue:
            raise CloudError(self.config.issue)
        request = Request(
            f"{self.config.url}/auth/v1/settings",
            headers={
                "apikey": self.config.publishable_key,
                "Authorization": f"Bearer {self.config.publishable_key}",
            },
        )
        try:
            with urlopen(request, timeout=8) as response:
                if 200 <= response.status < 300:
                    return "Supabase is reachable. You can try signing in."
                raise CloudError(f"Supabase responded with HTTP {response.status}.")
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise CloudError(
                    "Supabase is reachable, but the publishable key was rejected. "
                    "Ask the administrator to check .env."
                ) from None
            raise CloudError(
                f"Supabase responded with HTTP {exc.code}. "
                "The project may be paused or unavailable."
            ) from None
        except (URLError, TimeoutError, OSError):
            raise CloudError(
                "Friend cannot reach Supabase. Check internet access and the project URL in .env."
            ) from None

    def refresh(self) -> Snapshot:
        if not self.client or not self.user_id:
            raise CloudError("Sign in to load your cloud data.")
        try:
            self.ensure_session()
            profile = (
                self.client.table("profiles")
                .select("*")
                .eq("id", self.user_id)
                .single()
                .execute()
                .data
            )
            categories = (
                self.client.table("categories")
                .select("*")
                .eq("archived", False)
                .order("name")
                .execute()
                .data
            )
            reminders = (
                self.client.table("reminder_templates")
                .select("*, categories(name, icon, colour)")
                .order("created_at", desc=True)
                .execute()
                .data
                or []
            )
            occurrences = (
                self.client.table("reminder_occurrences")
                .select(
                    "*, reminder_templates(title, message, priority, scheduling_mode, enabled)"
                )
                .order("due_at", desc=False)
                .limit(100)
                .execute()
                .data
                or []
            )
            characters = (
                self.client.table("character_profiles")
                .select("*")
                .order("created_at", desc=True)
                .execute()
                .data
                or []
            )
            activity_summaries = (
                self.client.table("daily_activity_summaries")
                .select("*")
                .order("local_date", desc=True)
                .limit(31)
                .execute()
                .data
                or []
            )
            characters = [self._load_character_image(row) for row in characters]
            return Snapshot(
                self.email,
                profile,
                categories or [],
                datetime.now(UTC),
                reminders,
                occurrences,
                characters,
                activity_summaries,
            )
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Cloud unavailable. Last loaded data is retained in memory. Check your connection "
                "or resume a paused project. A read retry will run in 30 seconds."
            ) from None

    def create_category(
        self, name: str, icon: str = "folder", colour: str = "#6D9B8B"
    ) -> dict[str, Any]:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before creating a category.")
        clean = name.strip()
        if not 1 <= len(clean) <= 60:
            raise CloudError("Category name must be between 1 and 60 characters.")
        try:
            result = (
                self.client.table("categories")
                .insert(
                    {
                        "user_id": self.user_id,
                        "name": clean,
                        "icon": icon[:40],
                        "colour": colour,
                    }
                )
                .execute()
            )
            return (result.data or [{}])[0]
        except Exception:
            raise CloudError("Could not create that category. Names must be unique.") from None

    def archive_category(self, category_id: str) -> None:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before editing categories.")
        try:
            self.client.table("categories").update({"archived": True}).eq(
                "id", category_id
            ).execute()
        except Exception:
            raise CloudError(
                "Could not archive the category. Existing reminders keep their history."
            ) from None

    def create_reminder(self, draft: ReminderDraft, timezone: str = "UTC") -> dict[str, Any]:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before creating a reminder.")
        try:
            draft.validate()
        except ValueError as exc:
            raise CloudError(str(exc)) from None
        payload = self._reminder_payload(draft, timezone)
        try:
            result = self.client.table("reminder_templates").insert(payload).execute()
            template = (result.data or [{}])[0]
            self._create_fixed_occurrences(template.get("id"), draft, timezone)
            return template
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Could not save the reminder. Check its category and schedule."
            ) from None

    def _reminder_payload(self, draft: ReminderDraft, timezone: str) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "category_id": draft.category_id,
            "title": draft.title.strip(),
            "message": draft.message.strip(),
            "description": draft.description.strip(),
            "tags": list(draft.tags),
            "priority": draft.priority.value,
            "scheduling_mode": draft.mode.value,
            "interval_minutes": draft.interval_minutes,
            "scheduled_time": draft.scheduled_time.isoformat() if draft.scheduled_time else None,
            "recurrence": draft.recurrence.value,
            "weekdays": list(draft.weekdays),
            "timezone": timezone,
            "start_date": draft.start_date.isoformat() if draft.start_date else None,
            "end_date": draft.end_date.isoformat() if draft.end_date else None,
            "snooze_minutes": draft.snooze_minutes,
            "enabled": draft.enabled,
        }

    def _create_fixed_occurrences(
        self, template_id: str | None, draft: ReminderDraft, timezone: str
    ) -> None:
        if (
            not template_id
            or draft.mode.value != "fixed_time"
            or not draft.start_date
            or not draft.scheduled_time
        ):
            return
        end = draft.end_date or (
            draft.start_date
            if draft.recurrence.value == "once"
            else draft.start_date + timedelta(days=366)
        )
        horizon = min(end, draft.start_date + timedelta(days=366))
        rows = [
            {
                "user_id": self.user_id,
                "template_id": template_id,
                "occurrence_key": f"{template_id}:{instant.isoformat()}",
                "scheduled_for": instant.isoformat(),
                "due_at": instant.isoformat(),
            }
            for instant in fixed_occurrences(
                start=draft.start_date,
                end=horizon,
                scheduled_time=draft.scheduled_time,
                recurrence=draft.recurrence,
                weekdays=draft.weekdays,
                timezone=timezone,
            )
        ]
        if rows:
            self.client.table("reminder_occurrences").upsert(
                rows, on_conflict="user_id,occurrence_key", ignore_duplicates=True
            ).execute()

    def update_reminder(
        self, reminder_id: str, draft: ReminderDraft, timezone: str = "UTC"
    ) -> dict[str, Any]:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before updating a reminder.")
        if not reminder_id:
            raise CloudError("Choose a reminder to edit.")
        try:
            draft.validate()
        except ValueError as exc:
            raise CloudError(str(exc)) from None
        try:
            # Close only open occurrences from the old rule. New fixed-time occurrences
            # are then inserted with keys based on the updated schedule.
            self.client.table("reminder_occurrences").update({"status": "skipped"}).eq(
                "template_id", reminder_id
            ).in_("status", ["pending", "snoozed"]).execute()
            result = (
                self.client.table("reminder_templates")
                .update(self._reminder_payload(draft, timezone))
                .eq("id", reminder_id)
                .execute()
            )
            template = (result.data or [{}])[0]
            self._create_fixed_occurrences(reminder_id, draft, timezone)
            return template
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Could not update the reminder. Check its category and schedule."
            ) from None

    def set_occurrence_status(self, occurrence_id: str, status: str) -> None:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before updating a task.")
        allowed = {"acknowledged", "completed", "missed", "skipped", "snoozed"}
        if status not in allowed:
            raise CloudError("That task action is not available.")
        try:
            self.client.rpc(
                "act_on_occurrence",
                {
                    "p_id": occurrence_id,
                    "p_status": status,
                },
            ).execute()
        except CloudError:
            raise
        except Exception:
            raise CloudError("Could not update that occurrence. Refresh and try again.") from None

    def create_character(
        self, name: str, image_path: str, width: int, height: int
    ) -> dict[str, Any]:
        if not self.client or not self.user_id:
            raise CloudError("Sign in before saving a character.")
        clean = name.strip()
        if not 1 <= len(clean) <= 80:
            raise CloudError("Character name must be between 1 and 80 characters.")
        try:
            self.ensure_session()
            image = inspect_image(image_path)
            extension, content_type = FORMATS[image.format]
            object_path = f"{self.user_id}/{uuid4()}.{extension}"
            # Copy first, then validate and upload the exact saved bytes. The original
            # may be moved as soon as the operation finishes.
            with image.path.open("rb") as stream:
                content = stream.read(MAX_BYTES + 1)
            cached = self.character_cache.put(self.user_id, object_path, content)
            image = inspect_image(cached)
            if image.width > 4096 or image.height > 4096:
                raise CloudError("Character images must be at most 4096 pixels on each side.")
            self.client.storage.from_(BUCKET).upload(
                object_path, content, {"content-type": content_type, "upsert": "false"}
            )
            result = (
                self.client.table("character_profiles")
                .insert(
                    {
                        "user_id": self.user_id,
                        "name": clean,
                        "local_image_path": None,
                        "storage_object_path": object_path,
                        "width": image.width,
                        "height": image.height,
                        "is_default": not self._has_character(),
                    }
                )
                .execute()
            )
            row = (result.data or [{}])[0]
            return {**row, "local_image_path": str(cached)}
        except CloudError:
            raise
        except Exception:
            raise CloudError(
                "Could not back up the character. Check the image and connection, "
                "and ensure migration 007 is applied, then save again."
            ) from None

    def _load_character_image(self, character: dict[str, Any]) -> dict[str, Any]:
        row = dict(character)
        row.pop("image_error", None)
        object_path = row.get("storage_object_path")
        if not object_path:
            # Historical profiles remain usable, but require an explicit Save to
            # upload their image. Never silently upload a path read from a database.
            return row
        row["local_image_path"] = ""
        try:
            if not isinstance(object_path, str) or not object_path.startswith(f"{self.user_id}/"):
                raise ValueError("Character owner mismatch")
            cached = self.character_cache.path(self.user_id, object_path)
            try:
                inspect_image(cached)
            except (ValueError, OSError):
                content = self.client.storage.from_(BUCKET).download(object_path)
                cached = self.character_cache.put(self.user_id, object_path, content)
            row["local_image_path"] = str(cached)
        except Exception:
            # A missing portrait must not prevent reminders and account data loading.
            row["image_error"] = "Character image unavailable. Friend will retry the download."
        return row

    def _has_character(self) -> bool:
        if not self.client or not self.user_id:
            return False
        try:
            rows = self.client.table("character_profiles").select("id").limit(1).execute().data
            return bool(rows)
        except Exception:
            return False

    def record_activity_session(
        self,
        session_id: str,
        device_id: str,
        started_at: datetime,
        ended_at: datetime,
        active_seconds: int,
        idle_seconds: int,
    ) -> None:
        """Upload durations only; the raw Windows idle counter never leaves the device."""
        if not self.client or not self.user_id:
            raise CloudError("Sign in before syncing activity.")
        if ended_at < started_at or active_seconds < 0 or idle_seconds < 0:
            raise CloudError("Invalid activity session.")
        try:
            self.client.table("activity_sessions").upsert(
                {
                    "user_id": self.user_id,
                    "id": session_id,
                    "device_id": device_id,
                    "started_at": started_at.isoformat(),
                    "ended_at": ended_at.isoformat(),
                    "active_seconds": active_seconds,
                    "idle_seconds": idle_seconds,
                },
                on_conflict="id",
                ignore_duplicates=True,
            ).execute()
        except Exception:
            raise CloudError("Activity sync failed. The session can be retried safely.") from None

    def disconnect(self) -> None:
        # Release runtime state. Explicit sign-out additionally calls forget_session().
        self.client = None
        self.user_id = None
        self.email = ""
