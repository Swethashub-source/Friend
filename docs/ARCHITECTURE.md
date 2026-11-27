# How Friend works

For a file-by-file explanation, see [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md).

The Windows application is installed on each laptop. Supabase hosts one shared database and
handles authentication. A hosted web page cannot receive Windows idle, lock or power events;
the desktop process must be running for activity collection.

```mermaid
flowchart TD
    A[Windows login or open Friend] --> B[Single-process lock and tray]
    B --> C[Restore encrypted sign-in or show account form]
    C --> D[Supabase Auth validates user]
    D --> E[Register installation and load private rows]
    E --> F{This user enabled tracking?}
    F -->|Yes| G[Windows idle sampling every 15 seconds]
    F -->|No| H[Wait without sampling]
    G --> I[Close bounded activity interval]
    I --> J[Encrypted temporary upload file]
    J --> K[Serial background worker retries every 30 seconds]
    K --> L[Supabase RLS checks owner and installation]
    L --> M[Activity row and daily UTC totals]
    M --> N[Delete acknowledged temporary file]
```

## Flow from the entry point

1. `main.py` calls `companion/app.py`. Qt starts, a process lock prevents duplicate trackers,
   and the dashboard/tray and Windows lifecycle listener are created.
2. `config.py` loads the service's public URL/key. A packaged app reads `.env` beside its EXE;
   development reads the project file. Privileged keys are rejected.
3. `Dashboard.restore_account()` submits authentication work to `sync/worker.py`, keeping the
   window responsive. `database/cloud.py` restores a saved session, validates the user through
   Auth, registers the installation, seeds that user's categories, and loads their rows.
4. First-time users submit their name/email/password and confirm their email. Migration 005's
   Auth trigger creates the profile at signup. First successful sign-in registers the laptop.
5. Only after authentication does the dashboard restore **that account's** saved tracking
   choice. Another account on the same Windows login does not inherit consent.
6. `activity/tracker.py` samples the Windows last-input timestamp and a monotonic clock. Below
   the configured idle threshold (default 300 seconds), time is classified active. This is an
   estimate of presence, not a record of work or of every input.
7. Intervals close on state changes and at about 60 seconds, limiting unsaved work. Idle intervals
   are recorded as idle durations. Large timer gaps are excluded entirely. UTC day boundaries
   split intervals; sampling around transitions can differ by one polling interval.
8. `system/private_store.py` writes each interval atomically to an encrypted per-project,
   per-user retry spool. No SQLite database exists. Every 30 seconds the cloud worker uploads up
   to 50 pending intervals; failed files remain. Stable IDs prevent duplicate inserts, and only
   newly inserted rows add to daily totals.
9. Lock/sleep closes the current interval and suspends sampling. Unlock/resume starts again only
   if consent remains enabled and all suspension reasons have cleared. Pausing from Activity or
   the tray persists the off choice. Signing out stops tracking and deletes saved tokens.
10. Closing the window hides it in the tray. Quit stops collection, saves the final interval,
    and exits after any current network job finishes. Windows shutdown saves locally rather
    than relying on a last-second upload. Next successful sign-in resumes pending uploads.

## Files and responsibilities

| File or folder | Responsibility |
|---|---|
| `main.py`, `companion/app.py` | Entry point, Qt process lifecycle, duplicate-process guard. |
| `companion/config.py` | Public service configuration and key validation. |
| `companion/dashboard/` | User controls, status, signup/sign-in, tracking consent and tray. |
| `companion/database/cloud.py` | Supabase Auth, account registration, reads/writes and activity upload. |
| `companion/sync/worker.py` | Serial network work off the GUI thread; safe error messages. |
| `companion/system/private_store.py` | Windows DPAPI encryption, installation identity and retry files. |
| `companion/system/startup.py` | Current-user startup entry; packaged EXE starts with `--background`. |
| `companion/system/lifecycle.py` | Lock, unlock, sleep, resume and session-end notifications. |
| `companion/activity/tracker.py` | Idle measurement, duration estimates and bounded intervals. |
| `companion/scheduler/` | Reminder validation and fixed-time recurrence calculations. |
| `companion/character/` | Image validation/cache, embedded Nobita sprite animation and the reminder overlay. The overlay emits acknowledge and snooze actions. |
| `migrations/` | Shared PostgreSQL schema and authorization. |
| `scripts/` | Windows packaging and administrator user-directory query. |
| `tests/` | Offline tests and an executable PostgreSQL isolation test. |

## What is accessed and retained

The default Nobita animation is a 4×4 RGBA atlas: idle/blink/wave, walk, happy, sad rows.
`sprite_friend.py` chooses frames and mirrors the character during departure. It shares the
overlay's existing state machine and stops its timer while hidden. Uploaded still images keep
their portrait motion; they do not gain new facial expressions from one photo. The old pixel
renderer remains an emergency fallback if the embedded resource is unavailable.

Source artwork lives in `assets/characters/nobita/sprites-clean.png`. `scripts/embed_characters.py`
compiles `characters.qrc` to `companion/character/resources_rc.py`; `build_windows.py` runs it
before packaging. The default therefore needs no local-file path, Storage upload or account.
QSettings remembers the default/custom choice separately for each project/account on the device.

Activity collection accesses the Windows last-input timestamp, system uptime and lock/power
notifications. It does not read input content, window titles, process lists, browser history,
clipboard, screenshots, microphone, camera or arbitrary documents. Character import reads only
the image selected by the user. Explicit Save character uploads its bytes to the private
`companion-characters` bucket under the authenticated user's ID. The database stores its object
path and dimensions. The original file can then be moved or deleted. Historical local-only
profiles remain usable but require an explicit save to upload their images.

Cloud data: signup email/name; account IDs; a random installation ID and generic device label;
activity start/end/active/idle totals; user-entered reminders/categories, character metadata and
saved character image bytes. Storage policies restrict image reads/uploads to the account folder.
The raw Windows counter never leaves the laptop.

Local data: `%LOCALAPPDATA%/Friend` holds Windows-encrypted authentication and pending upload
files, partitioned by project and account. It also holds disposable character image cache files
(ordinary image bytes, not DPAPI encrypted), scoped by project and account. Missing or unreadable
cache images are downloaded by the background worker during refresh. Download failure preserves
account/reminder data and retries later. Qt settings hold consent and startup preferences.

Storage uploads and profile inserts are separate operations. An interrupted or failed insert can
leave an unreferenced private object; the client does not delete it because a lost response may
hide a committed insert. Administrative cleanup must check profile references first.
The password is never saved. Successful uploads delete their pending files. Pending files remain
across sign-out and can only upload under their original account. Anyone running as the same
Windows user may have access to that user's DPAPI credentials; encryption is not a defense
against compromise of that Windows account.

## Explicit limits

- On a cold offline start, authentication must succeed before tracking begins. During a network
  outage after login, tracking continues and queues uploads. No cached cloud workspace is loaded.
- An abrupt power loss can lose the unfinished interval (usually under 60 seconds). Completed
  queued intervals survive. Exact shutdown delivery cannot be guaranteed by a desktop process.
- Idle/active values are sampled estimates. Historical totals use UTC; the dashboard labels this.
- Token refresh normally avoids repeated login. Revocation, expiry policy or Windows credential
  changes may require sign-in again. Corrupted private storage fails closed without plaintext.
- Reminder templates and fixed-time occurrences exist. The overlay emits a snooze signal after
  15 seconds without a response; the database policy caps snoozes at three and closes the third
  as skipped. The current dashboard still does
  not run the automatic occurrence delivery loop; wiring the scheduler to the overlay is future work.
- Device replacement is an administrator workflow. This is installation registration, not a
  hardware security boundary. No automatic device fingerprinting is performed.

References: [Supabase sessions](https://supabase.com/docs/guides/auth/sessions),
[Python session restoration](https://supabase.com/docs/reference/python/auth-setsession),
[Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata).
