# Verification and release status

## Verified locally

- Python regression tests cover account/activity behavior, reminder validation, snooze transitions,
  and the 15-second overlay fallback.
- Ruff lint checked the application and existing tests; final checks also include packaging code.
- Migrations 001–006 previously executed successfully in an isolated PostgreSQL 17 container.
  Migration 007 adds Supabase Storage policies; it requires hosted Storage validation before release.
- Character storage regression tests cover original-file moves/deletion, cache recovery after
  restart, corrupted downloads, account isolation, upload failures and local-only legacy profiles.
- Two-account SQL test verified private profiles/categories/activity, the three-snooze policy,
  blocked forged owners and
  cross-owner foreign keys, blocked anonymous reads, rejected a second installation, and proved
  duplicate activity uploads do not inflate daily totals.
- Windows DPAPI round trip, encrypted content, tamper rejection, project separation, persisted
  installation identity, upload retry after failure, account switching, remembered token rotation,
  explicit sign-out, activity checkpoints and lock/sleep/resume controls have regression coverage.
- Single-user upgrade preserves categories/activity; ambiguous ownership aborts and rolls back
  without changing migration version or deleting rows. Atomic completion/history and account
  deletion cascades passed PostgreSQL checks as well.
- `dist/Friend/Friend.exe` was built using PyInstaller 6.22.3. Its isolated offscreen UI smoke
  test exited with code 0. Light/dark dashboard and account/activity previews were inspected.

Local SQL tests use a minimal stand-in for Supabase's `auth.users` and `auth.uid()`. They exercise
real PostgreSQL policies/triggers/constraints, but do not test hosted Auth, PostgREST or SMTP.
`tests/postgres_bootstrap.sql` is exclusively for local disposable PostgreSQL; never run it in
Supabase. `tests/shared_database.sql` is the rollback-only authorization test for a migrated
project. Migrations are still unapplied to your hosted project by this change.

## Repeat checks

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check companion tests scripts
.\.venv\Scripts\python.exe -m compileall -q companion scripts
```

If the old test temporary directory has permission problems, pass a new workspace path with
`--basetemp=artifacts/pytest-new-run -p no:cacheprovider`. Do not delete arbitrary directories.

## Before inviting users

| Scenario | Required result |
|---|---|
| New account | Confirmation email arrives; profile records supplied name/email and signup date. |
| Two accounts on separate installations | Each sees only its own categories, reminders and activity. |
| REST request with another user's ID | Rejected or empty under the real authenticated token. |
| App restart | Session restored without password; consent belongs to the same user. |
| Manual pause then restart | No activity collection until the user enables it again. |
| Active/idle transitions | Bounded intervals and matching UTC daily totals appear in Supabase. |
| Offline after login | Pending count increases; records survive app restart and upload after reconnect. |
| Offline cold start | No sampling before successful authentication. |
| Lock, sleep, shutdown/restart | Tracking pauses; no sleep time is added; completed intervals survive. |
| Duplicate upload after server timeout | One row and one addition to totals. |
| Sign out then another account | First account's queue never uploads as the second. |
| Tray close/quit and Windows startup | Close hides; Quit stops; next login follows saved consent. |
| Packaged EXE on clean Windows | Starts without Python/VS Code and loads the deployed service configuration. |

## Still unverified or unavailable

The source project URL/key pass local configuration validation. The existing packaged preview
has blank settings and may predate source changes; rebuild and verify it before distribution.
Hosted confirmation, Auth rotation, PostgREST policies, actual Windows suspend/restart delivery,
and a clean-machine packaged launch remain release checks. Local configuration validation does
not verify the hosted schema or connectivity. See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md)
for release steps and [TESTER_GUIDE.md](TESTER_GUIDE.md) for the tester handout.
The reminder policy is now stored and tested, but automatic occurrence delivery from the scheduler
to the overlay remains outside the completed account/activity flow. The source UI states this
limitation instead of implying that reminders are already delivered automatically.
