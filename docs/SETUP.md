# Setup once, onboard many users

For a complete release walkthrough, see [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).
Share [TESTER_GUIDE.md](TESTER_GUIDE.md) with beta users alongside a verified build.

## Administrator: one shared project

1. Create one Supabase project for Friend. Keep its database password for administration only.
2. Back up any existing project. In SQL Editor, apply migrations **001, 002, 003, 004, 005, 006, 007** in
   order. If 001–006 are already applied, apply only 007. These are ordered upgrade scripts, not
   fully idempotent scripts: they do not all use `IF NOT EXISTS`, and rerunning a successful file
   can fail on an existing table, column, policy, constraint, function, or migration-ledger row.
   Check the ledger first and apply only missing versions:

   ```sql
   select version from public.companion_schema_migrations order by version;
   ```

   A failed migration runs inside a transaction and should be fixed, then rerun by itself. Do not
   rerun all files or drop tables to suppress errors. Read the ownership guard in
   [DB_DESIGN.md](DB_DESIGN.md).
3. Enable email/password Auth and email confirmation. Configure production SMTP and confirmation
   URLs for the service before inviting users. Test confirmation delivery with a real test account.
4. Copy `.env.example` to `.env`. Set the shared project HTTPS URL and publishable key from
   Supabase's Connect/API settings. Use no service-role key, secret key or database password.
5. Run Friend, create two test accounts and execute the release checks in VERIFICATION.md.
   A publishable key identifies the project; RLS and the user's access token protect the rows.

```dotenv
SUPABASE_URL=https://YOUR-PROJECT.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_YOUR_PUBLIC_KEY
```

The service administrator does this once. Every user's installation receives the same public
configuration. Users create Friend accounts, not Supabase administrator accounts. They never
create databases or edit SQL.

Migration 007 creates the private `companion-characters` Storage bucket with an 8 MB limit and
PNG/JPEG/WebP content types. Authenticated users can upload and read only their own user-ID
folder. The client uses immutable object names and has no overwrite/delete policy. New character
profiles store the object path, while local cache paths stay on the device. Save each historical
local-only character image once to upload it. A deleted original cannot be reconstructed from
its old database path.

After migration, test with two accounts: upload and download your own image, deny the other
account and anonymous access, then delete the original and local cache and refresh to restore.
The existing one-installation-per-account rule still applies: an administrator must release the
old registration before the user can sign in on a replacement installation. The image remains
owned by the account. Cloud retention depends on keeping the project and stored objects intact.

With Supabase **Confirm Email** enabled, signup creates the `profiles` row immediately but sends a
confirmation email; the user must follow that link before the first sign-in. With Confirm Email
disabled, Supabase auto-confirms the account and no confirmation email is required. Friend now uses
the returned session in that case and opens the workspace immediately. When confirmation is
enabled, the confirmation link verifies the email but does not send or reveal the password; the
user returns to Friend and signs in once to register the installation and load the workspace.

## Development launch

```powershell
uv sync --locked --python 3.12
.\.venv\Scripts\python.exe main.py
```

Or with an existing Python 3.12 installation:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

The unconfigured app can open, but account actions require valid service configuration.
Reload configuration on Account after saving `.env`. Windows environment variables override
file values, so remove stale overrides if a different project keeps being selected.

## Debug locally in VS Code

1. Quit any running Friend process from the Windows tray.
2. Select the project `.venv` interpreter in VS Code.
3. Open **Run and Debug**, choose **Friend (local debug)**, and press `F5`.
4. Set breakpoints in `companion/database/cloud.py` (`sign_up`, `sign_in`, and
   `_prepare_workspace`) or `companion/dashboard/window.py` (`_success` and `_failure`).
5. Use a fresh test email while debugging signup. The password is cleared before the worker starts;
   do not add it to logs or breakpoint watches.

The launch profile is stored in `.vscode/launch.json`. It loads `.env` for the local process only.
The **Check service connection** button tests the public Supabase Auth endpoint without requiring
database credentials. After changing `.env`, use **Reload configuration** or restart the debug
session; Windows environment variables take precedence over the file.

## Debug reminders and notifications

The dashboard now runs a local reminder-delivery loop. Fixed-time occurrences are checked every
15 seconds, while active-use reminders are checked against the opt-in activity counter whenever
tracking samples the laptop. The character overlay is shown even when the main window is hidden
in the tray. The default Nobita companion walks in from the left, reveals the message and buttons,
then reacts with a smile and hop for Acknowledge or a disappointed face for Snooze before
walking away. The 15-second response timeout starts after the entrance finishes.
All priorities show the message and Acknowledge/Snooze buttons directly; Important reminders
have an IMPORTANT label, with no separate reveal step. The native popup stays within the monitor
work area while its contents animate, avoiding offscreen window resizing at Windows DPI boundaries.

If you still see **Tap to reveal** or geometry warnings mentioning **360x300**, an older process
is running. Choose **Quit Friend** from the Windows tray, then restart with
`.\.venv\Scripts\python.exe main.py`. Closing the dashboard only hides it; source edits cannot
update an already running Python process. The standalone preview below runs the current source
without the main app's single-instance lock.

Open **Character studio → Preview animated reminder** to try it without signing in or saving
a reminder. Nobita is embedded and needs no uploaded image. **Choose image → Save character** automatically
replaces the bot with your latest saved image for subsequent reminders, including after sign-in.
The image keeps the entrance, animated message/buttons, happy bounce/sparkles, sad tilt/tear,
and exit; only the built-in bot changes its drawn facial features. Preview can try a selected
image before saving. Missing/unreadable images fall back to Nobita. Use **Character studio → Use
animated Nobita for reminders** to switch back; this choice is remembered on this device per
account/project. The only reminder
buttons are **Acknowledge** and **Snooze**; there is no separate Dismiss/skip action.

For a standalone local animation preview (no account or tracking), run:

```powershell
.\.venv\Scripts\python.exe scripts/preview_reminder.py
```

For headless visual checks, set `QT_QPA_PLATFORM=offscreen` and add
`--capture-dir artifacts/pixel-preview`. This saves waiting, happy and sad screenshots and exits.
Remove the offscreen setting before running the interactive app.

My reminders includes an Edit reminder action. Editing updates the existing template, closes its
open occurrences, and regenerates fixed-time occurrences for the new schedule. Active-use
reminders require activity tracking to be enabled and Friend to remain running.

To check the parts that are implemented:

1. Quit Friend from its tray menu (closing the window leaves it running). Start **Friend
   (local debug)** with `F5`, using the project `.venv` interpreter. This runs the current
   source; an existing packaged EXE is not updated when source files change.
2. On Account, use **Check service connection**, then sign in and refresh the workspace.
   The connection check tests Auth reachability, not reminder delivery or the full schema.
3. Set breakpoints in `companion/dashboard/window.py` at `save_reminder`, `_success`, and
   `_failure`, and in `companion/database/cloud.py` at `create_reminder`. Save a test
   fixed-time reminder. Inspect the draft's date/time and the `zone` argument, then confirm
   the rule still appears after refreshing. The timezone comes from Windows.
4. If you administer the Supabase project, inspect that test user's `reminder_templates`
   row and its `reminder_occurrences` rows, joined by `template_id`. Check `timezone`,
   `scheduled_for`, `due_at`, and `status`. Occurrence timestamps are stored as UTC instants;
   for example, 10:00 in Asia/Kolkata is 04:30 UTC. A saved or overdue pending occurrence
   proves storage; the local popup additionally requires Friend to remain running. Active-use
   rules generate delivery events locally from the activity counter rather than creating rows in
   `create_reminder`.
5. To debug popup delivery, keep Friend running (the window may be minimized to the tray), save
   a reminder due shortly, and confirm the character overlay appears. For active-use reminders,
   enable Activity tracking and keep using the unlocked laptop until the configured interval is
   reached. To debug tracking separately, enable it on Activity and keep using the unlocked laptop.
   Break at `_activity_tick` (roughly every 15 seconds), `_activity_session`, and
   `CloudService.sync_activity`. Intervals are normally queued after about 60 counted
   seconds or on a state transition. Check the pending-upload count and refreshed totals.

Run the existing component checks from a separate PowerShell terminal:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pytest -q tests/test_recurrence.py tests/test_character.py tests/test_dashboard.py tests/test_cloud.py tests/test_activity.py --basetemp=artifacts/pytest-reminder-check -p no:cacheprovider
Remove-Item Env:QT_QPA_PLATFORM
```

Use a fresh `--basetemp` path if an earlier test directory has permission problems. Remove
the offscreen setting before launching the interactive app from that terminal. These tests
check schedule calculations, popup behavior, dashboard behavior, mocked cloud operations, and
activity calculations. They do not verify hosted Supabase or automatic reminder delivery.
The overlay timeout test invokes the timeout handler directly; it is not an end-to-end
15-second delivery test.

## Activity timing and stored rows

When tracking is enabled, Friend polls Windows every **15 seconds**. Each poll reads only the
elapsed idle counter from `GetLastInputInfo`; it does not read the key, mouse, application, or
screen data that caused the counter to change. The default idle threshold is **300 seconds
(5 minutes)** without keyboard or mouse input. The Activity page lets you choose 30–3,600 seconds
before tracking starts.

The database does not receive one row per 15-second poll. Friend closes an interval when active/
idle state changes or after roughly **60 counted seconds**, then queues that interval locally and
uploads it during the next sync. Timer scheduling and boundary rounding can make the displayed
timestamps span somewhat longer than 60 seconds. `active_seconds` and `idle_seconds` are the
durations retained; a row with `idle_seconds = 0` means the five-minute idle threshold was not
crossed during that interval.

## Build a desktop distribution

An older unconfigured preview exists at `dist/Friend/Friend.exe`. Rebuild from the current source
and configured `.env` before sharing it; setting its configuration alone does not update its code.
To reproduce an unconfigured preview, append `--unconfigured` to the build command below.
For an isolated launch check, run `Friend.exe --smoke-test`; it exits automatically without
authentication, tracking or startup registration.

On Windows, with the runtime dependencies installed and `.env` configured:

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-build.txt
.\.venv\Scripts\python.exe scripts/build_windows.py
```

Distribute the **entire `dist/Friend` folder**. The script builds a windowed executable, writes
only the two validated public configuration values next to it, and includes START_HERE.txt.
It does not copy personal tokens, pending activity, passwords or a developer's arbitrary `.env`
contents. End users need neither Python nor VS Code. Keep the folder in a permanent location;
Windows startup points to that path. Re-enable startup after moving it.

This is a portable folder build, not a signed installer or an automatic update service. Test on a
clean Windows user account and sign your release through your chosen distribution workflow.
See [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html).

## End user: register once

1. Open `Friend.exe` and go to Account.
2. Enter your name, email and password. Choose Create account, then confirm your email.
3. Sign in. Friend registers this installation and Windows encrypts the remembered session.
4. Enable **Start Friend when I sign in to Windows** if desired.
5. Open Activity, read what is collected, and enable tracking. It remains off until you choose.
6. Close the window to keep Friend in the tray. Use the tray to open, pause, resume or quit.

After a normal restart, Friend restores authentication and the signed-in user's tracking choice.
You may need to sign in again if the session is revoked or cannot be refreshed. Offline upload
retries resume automatically; an offline cold start waits for authentication before sampling.

The account form has a **Show password** checkbox for checking what you typed. It only changes the
local field display; Friend clears the password before submitting it and never stores it. Turn it
off again before leaving the screen if someone else can see your display.

Each account is linked to one random Friend installation UUID. The UUID is kept in the private
Windows app-data folder, so the same installed copy continues to represent the same installation
after restart. A second email creates a new Supabase Auth user and profile, but the same installed
copy cannot register that UUID for the second account. To transfer a laptop, an administrator must
release the old `device_registrations` row after the old account signs out. This is an installation
rule, not a hardware fingerprint: reinstalling after deleting private app data, or using another
Windows profile, creates a new UUID.

## View new users as administrator

Open Supabase **Authentication ? Users** for email, confirmation and sign-in state. The public
`profiles` table also receives name/email at signup. Run `scripts/admin_users.sql` in SQL Editor
for one list including device-registration details. Ordinary desktop users cannot read this list.
No signup emails or Slack messages to the administrator are sent by this code.

For a laptop replacement: have the user sign out on the old laptop, revoke its Auth sessions
using a trusted administrator workflow, and delete only that user's `device_registrations` row.
The next sign-in registers the new installation. Existing cloud data remains owned by that user.
Do not ship an administrative key to implement this procedure in the desktop.

## Verify schema and troubleshoot

```sql
select version from public.companion_schema_migrations order by version;
-- Expected: 1, 2, 3, 4, 5, 6
select tablename, policyname, qual, with_check
from pg_policies where schemaname='public' order by tablename;
```

Run `tests/shared_database.sql` in a disposable migrated project's SQL Editor. It creates two
throwaway identities inside a transaction, checks isolation, then rolls back. Never use only
administrator SELECT queries to conclude RLS works: administrators bypass ordinary policies.

- Registration fails: apply 005 and 006, verify email confirmation, connectivity and existing registration.
- No confirmation email: use **Resend confirmation email** on Account, check spam/promotions,
  and verify the Auth email provider and SMTP settings. Disabling Confirm Email changes how new
  signups are handled; an account created earlier can still show as unconfirmed in Authentication
  → Users, so check that user's confirmation state or create a fresh test account.
- Signup says no login session: this is a diagnostic message, not proof that an email was sent.
  Confirm that `.env` points to the intended project, click **Reload configuration**, and check
  Authentication → Users in that same project. With Confirm Email disabled and a genuinely new
  email, Friend should receive a session and open the workspace immediately.
- Sign-in cannot connect: click **Check service connection** on Account. It tests the public Auth
  endpoint and reports whether the project URL/key is reachable without exposing database access.
- New device rejected: follow the administrator replacement procedure.
- Saved sign-in cannot open: sign in again; never copy encrypted token files between Windows users.
- Upload count grows: check connectivity/project availability, refresh the account and verify 005/006.
- Tracking stays off: authenticate, enable tracking, and check that Windows is unlocked/awake.
- Quit waits: a bounded cloud request is finishing; activity has already been queued locally.

Supabase project capacity, SMTP delivery, backups and restore procedures are deployment
responsibilities. Choose production settings based on your expected load; do not rely on a
free development project's availability for an unattended service.
