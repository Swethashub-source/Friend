# One database, many private workspaces

All accounts use the same Supabase project and PostgreSQL database. Supabase Auth creates each
identity in `auth.users`. A database trigger creates its `profiles` row immediately at signup,
including the supplied name and email. Email confirmation is still required by Auth settings.
Signup does not start tracking and does not create a new database.

```mermaid
erDiagram
    AUTH_USERS ||--|| PROFILES : "id"
    PROFILES ||--o| DEVICE_REGISTRATIONS : "user_id (unique)"
    PROFILES ||--o{ CATEGORIES : user_id
    PROFILES ||--o{ REMINDER_TEMPLATES : user_id
    PROFILES ||--o{ REMINDER_OCCURRENCES : user_id
    PROFILES ||--o{ TASK_HISTORY : user_id
    PROFILES ||--o{ CHARACTER_PROFILES : user_id
    PROFILES ||--o{ ACTIVITY_SESSIONS : user_id
    PROFILES ||--o{ DAILY_ACTIVITY_SUMMARIES : user_id
    CATEGORIES ||--o{ REMINDER_TEMPLATES : "user_id + category_id"
    REMINDER_TEMPLATES ||--o{ REMINDER_OCCURRENCES : "user_id + template_id"
    REMINDER_OCCURRENCES ||--o{ TASK_HISTORY : "user_id + occurrence_id"
```

| Table | What a row means |
|---|---|
| `auth.users` | Identity managed by Supabase: email, confirmation and sign-in information. Passwords are managed by Auth. |
| `profiles` | The user's display name, email mirror, timezone, preferences and creation date. `id` references `auth.users.id`. |
| `device_registrations` | One registered Friend installation per account. The random `installation_id` is globally unique, so one installed copy cannot be claimed by a second account. It is not a hardware fingerprint. |
| `categories` | One user's category, such as Health. Different users can both have Health. |
| `reminder_templates` | One saved rule: category, message, schedule and priority. Active-use rules use `interval_minutes` and keep `scheduled_time` null; fixed-time rules use `scheduled_time`. |
| `reminder_occurrences` | One concrete reminder instance. `pending` is open, `acknowledged` is seen, `completed` is done, `snoozed` is postponed, `missed` passed its delivery grace window, and `skipped` is closed without completion. |
| `task_history` | An append-only action log for an occurrence. The action RPC updates the occurrence and writes history together. |
| `character_profiles` | User-owned image references and display preferences. New saves upload to private Storage and record `storage_object_path`; `local_image_path` is retained for historical profiles. |
| `activity_sessions` | One bounded observation interval, usually at most 60 seconds, with UTC start/end and active/idle seconds. An idle transition closes an active interval; idle intervals are also recorded until tracking pauses. |
| `daily_activity_summaries` | Server-derived daily totals in UTC. `session_count` currently counts stored intervals, not uninterrupted human work sessions. |
| `companion_schema_migrations` | Administrative record of applied schema versions. |

## Ownership and foreign keys

Application rows have `user_id NOT NULL REFERENCES profiles(id) ON DELETE CASCADE`, defaulted
from the authenticated request. Policies require `user_id = auth.uid()` for reads and writes.
A user cannot change a row's owner to another account. Profiles are visible only to their owner;
email is mirrored from Auth rather than accepted through profile updates.

Parent references also include `user_id`. A reminder belonging to Alice cannot reference Bob's
category, even if Alice learns its UUID. Category names, seed keys, default characters, occurrence
keys, daily totals, and operation identities are unique within an account where appropriate.

Activity INSERT additionally checks that its installation UUID matches the account's registered
installation. The UUID is an application installation identifier, not hardware attestation. A
malicious client with the same user's credentials can imitate that user's device; it still cannot
access another user's data.

The desktop ships only the publishable key. Trusted project administrators can see all users and
records through Supabase. RLS isolates ordinary users; it does not hide data from the service owner.
Use `scripts/admin_users.sql` in SQL Editor to view signup details. Do not grant desktop clients
permission to list everyone or put an administrative key in the executable.

## Migrations, in order

| File | Purpose |
|---|---|
| 001 | Original profiles, categories, seeds and timestamp triggers. |
| 002 | Reminder templates, concrete occurrences and action history. |
| 003 | Character metadata. |
| 004 | Activity intervals and summary storage. |
| 005 | Converts the above to shared ownership, replaces permissive policies, adds tenant-safe foreign keys and unique indexes, signup profile trigger, device registration, atomic task action and server-derived totals. |
| 006 | Enforces the active-use `scheduled_time` rule and the three-snooze policy. The third snooze closes an occurrence as `skipped`. |
| 007 | Private character-image bucket, owner-only read/upload policies and object-path ownership constraint. |

Keep earlier migrations unchanged so existing installations can upgrade. Fresh projects apply all seven.
For an existing database, 005 assigns old unowned data only when exactly one old profile exists.
It aborts and rolls back if ownership is ambiguous. It never guesses which user owns existing rows.
An administrator must resolve ownership before retrying; do not delete real records to bypass this.
005 rebuilds the disposable summary totals from the retained activity rows. Migration 006
normalizes any old active-use clock values to null before adding the constraint.

Migration files are one-time, ordered upgrades. The migration ledger records what was applied, but
the SQL is not a promise that every statement can be repeated: table, column, policy, constraint,
and function creation can fail on a second run. Query the ledger and apply only missing files. A
failed file is transactional, so fix the error and rerun that file alone.

Saving a character uploads its image to private Storage and caches it in Friend's app-data folder.
The overlay loads the cached file, scales it to fit, and uses an eased entrance from the left side
of the screen. This is a positional entrance animation, not a sprite or frame-by-frame animation.

The previous SQLite adapter was incomplete and has been removed. No automatic import of any
SQLite file is performed. If you created one during experimentation, preserve it separately.

See [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security) and
[user-profile triggers](https://supabase.com/docs/guides/auth/managing-user-data).
