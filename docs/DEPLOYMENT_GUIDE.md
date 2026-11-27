# Friend: run, test, share, deploy, and grow

Last reviewed: 16 November 2026. This guide describes the current source code and a proposed
release process. It does not certify that the hosted database or distributed executable passed
the release checks. See [SETUP.md](SETUP.md) for account setup and
[VERIFICATION.md](VERIFICATION.md) for recorded verification.

## 1. What deployment means for this app

Friend has two parts: a Windows desktop application on each person's laptop and a shared
Supabase backend on the internet. Each person creates their own account; their rows belong to
their `user_id`. All users of an environment share its database. Their laptops do not need to
be on the same network, and your laptop does not need to remain running.

```text
Alice's laptop: Friend + Alice's login ──┐
                                       ├── HTTPS ── Supabase Auth + one PostgreSQL database
Bob's laptop: Friend + Bob's login ──────┘                     │
                                              RLS isolates each account's rows
```

Uploading a website or the Python source to a hosting service will not monitor a user's laptop.
Users must run the desktop app. A website can later provide downloads, documentation, account
support, and billing. Friend starts automatically after Windows sign-in only if the user enables
that option. It cannot collect activity while the laptop is shut down or asleep.

Recommended sequence: a private Windows beta, then a signed installer, then a wider launch.
Use one shared project for the beta. A separate staging project is useful later to protect live
customers from test migrations; that is separation by environment, not a database per user.

## 2. What people can verify today

| Area | Current state |
|---|---|
| Account signup and sign-in | Implemented; hosted confirmation email and registration still need real-device verification. |
| Remembered sign-in, tray, optional Windows startup | Implemented; test on each supported Windows version and clean user account. |
| Opt-in activity tracking | Implemented: idle sampling, lock/sleep handling, encrypted upload queue, UTC summaries. |
| Categories and reminder rules | Can be saved. Active-use rules require `scheduled_time = NULL`. |
| Snooze policy | Migration 006 supports two postponements; the third snooze closes the occurrence as `skipped` (not done). |
| Character overlay | Component includes a slide-in animation and a 15-second no-response snooze signal. |
| Automatic reminder delivery | Dashboard timer delivers fixed-time occurrences; activity samples deliver active-use reminders while Friend is running. |
| Payment, automatic updates, signed installer, self-service device replacement | Not implemented. |

Treat this as an account/activity beta. A timeout component test and a SQL snooze test do not
prove a complete reminder delivery flow. Complete that flow before advertising reliable reminders
or charging for that feature. The existing `dist/Friend/Friend.exe` may predate source changes;
rebuild and verify a specific release rather than assuming it is current.

## 3. Run on your own laptop

Open PowerShell in the repository folder:

```powershell
Set-Location 'C:\Users\sweth\Downloads\Friend'
uv sync --locked --python 3.12
.\.venv\Scripts\python.exe main.py
```

If `uv` is unavailable and Python 3.12 is installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

The `uv` path uses the locked dependency versions. The requirements file allows version ranges.
You do not need to activate the environment because these commands use its interpreter directly.
Keep the process running for tracking. VS Code is optional. Once you use the packaged app, no
terminal or Python installation is needed.

Your source `.env` needs only `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. They have been
configured in this workspace; syntactic validity does not prove the server is reachable or migrated.
For a new checkout, copy `.env.example` only if `.env` does not already exist, then fill it in.
Never put a database password, service-role key, or secret key in a desktop build.

Before signing in, use the Supabase SQL Editor as administrator to check:

```sql
select version from public.companion_schema_migrations order by version;
-- Expected: 1, 2, 3, 4, 5, 6, 7
```

If the table does not exist, apply migrations 001 through 007 in order. Otherwise apply only
missing migrations. Back up existing data first. Migration 005 refuses ambiguous ownership of
legacy data: resolve that with the administrator rather than deleting records or rerunning older
migrations. A publishable key cannot administer the schema.

In Friend, open Account, create an account, confirm email, and sign in. Then open Activity and
explicitly enable tracking. Closing the window normally hides it in the tray. **Quit Friend**
in the tray stops the process; **Pause tracking** stops collection while keeping the app open.
Signing out stops collection and removes the remembered login on that installation.

## 4. Verify before sharing

### Automated source checks

Run these in a separate test terminal; `offscreen` deliberately hides test windows:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check companion tests scripts
.\.venv\Scripts\python.exe -m compileall -q companion scripts
Remove-Item Env:QT_QPA_PLATFORM
```

Use a new `--basetemp=artifacts/pytest-beta-run` path if an old temporary test folder has access
problems. These checks exercise local behavior; they do not prove hosted authentication, email
delivery, Windows suspend events, or real-token database isolation.

### Real-device acceptance checks

| Test | Action and expected evidence |
|---|---|
| Signup | Create your own test account and confirm email. Auth Users and `profiles` contain it. First sign-in creates a device registration. |
| Privacy before consent | Leave tracking off. No new activity is collected. Previously queued intervals may still upload; compare their start/end times. |
| Active and idle | Enable tracking, use the laptop for 2 minutes, then leave it untouched beyond the configured idle threshold (default 5 minutes). UI changes to idle; uploaded intervals reflect the transition approximately. |
| Cloud totals | Allow about 60 seconds for a checkpoint and another upload cycle (normally 30 seconds); refresh. `activity_sessions` and the UTC daily summary appear. Network delays can extend this. |
| Pause | Pause, leave it for 2 minutes, then resume. No new observation interval covers the paused time. A final pre-pause interval may upload afterwards. |
| Lock and sleep | Lock with Win+L, unlock, then test actual sleep/resume. Suspended time must not be counted as active. |
| Offline retry | Sign in online, disconnect, keep tracking, then reconnect. Pending uploads drain; stable session IDs prevent duplicate daily totals. An offline cold start waits for authentication. |
| Restart | Test tray Quit/reopen and Windows restart separately. Remembered login and the saved tracking choice should return after successful authentication. |
| Startup | Enable startup, sign out of Windows and sign back in. Friend appears in the tray. Only one tracker should run. |
| Isolation | Two testers use separate accounts on separate laptops. Each creates a distinctive category and sees only their own rows. Also test authenticated cross-account REST requests in staging; administrator SQL queries bypass RLS. |
| Saved reminders | Save, edit, and deliver fixed-time and active-use rules; verify schedule fields and popup behavior. |
| Character | Save an image, verify its private Storage object and profile, move the original, then delete the app-data cache and refresh. Verify automatic recovery and use in reminders. Deny another account access to the image. |

Run `tests/shared_database.sql` only in a disposable migrated test project. It uses temporary
identities inside a rollback transaction. Never run `tests/postgres_bootstrap.sql` in Supabase;
that file creates stand-ins for Auth only for local PostgreSQL tests.

Daily summaries update when each new activity interval reaches PostgreSQL; there is no nightly
job to wait for. Dates are UTC, so India local midnight is not a new summary boundary. Detailed
activity time is an estimate of computer presence, not proof of productivity.

## 5. Share a beta before public deployment

You can share a private desktop build before a public launch. Account and sync testing still
requires the shared backend to be configured and reachable. Testers use Friend accounts and do
not need administrator access to Supabase, SQL, your code, or VS Code.

### Prepare signup for outsiders

Configure custom SMTP and a reachable confirmation landing URL in Supabase Auth; test a signup
using an address outside your project team. Supabase's default email service restricts delivery
to team members and is unsuitable for general beta onboarding. Do not add testers as project
administrators to work around this. After confirmation, the tester returns to Friend and signs in.
[Supabase SMTP documentation](https://supabase.com/docs/guides/auth/auth-smtp).

### Build a release folder

Quit any running packaged Friend before rebuilding it. From the repository root:

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-build.txt
.\.venv\Scripts\python.exe scripts/build_windows.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed; do not distribute the old output.' }
```

The build must finish with `Built dist/Friend`. The script writes the public service settings
next to the EXE. `--unconfigured` is for a preview only; do not use it for account/sync testing.
Build on Windows for Windows and verify the intended CPU architecture. The current local
interpreter is Windows x64. Other platforms need their own build and OS activity integration.
[PyInstaller bundle behavior](https://www.pyinstaller.org/en/stable/operating-mode.html).

The complete distribution looks like this:

```text
Friend/
  Friend.exe
  .env                 public project URL/key only
  START_HERE.txt
  _internal/           bundled runtime libraries; retain the whole folder
```

Smoke-test the bundle, then run the acceptance checks on a clean Windows account or another laptop.
The smoke test constructs the UI and exits without authentication or tracking:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$smoke = Start-Process -FilePath '.\dist\Friend\Friend.exe' -ArgumentList '--smoke-test' -WindowStyle Hidden -PassThru -Wait
Remove-Item Env:QT_QPA_PLATFORM
if ($smoke.ExitCode -ne 0) { throw "Packaged smoke test failed: $($smoke.ExitCode)" }
```

### Zip, check, and share

Use a new release name for every build. This example creates a ZIP containing the whole Friend
folder, including the public `.env`, without including your workspace or private app data:

```powershell
Add-Type -AssemblyName System.IO.Compression.FileSystem
$releaseSource = (Resolve-Path '.\dist\Friend').Path
$releaseZip = Join-Path (Resolve-Path '.\dist').Path 'Friend-beta-2026-11-16-01.zip'
if (Test-Path -LiteralPath $releaseZip) { throw 'Choose a new release filename.' }
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $releaseSource, $releaseZip, [System.IO.Compression.CompressionLevel]::Optimal, $true
)
$archive = [System.IO.Compression.ZipFile]::OpenRead($releaseZip)
try {
    $entries = @($archive.Entries.FullName | ForEach-Object { $_.Replace('\', '/') })
    if ('Friend/.env' -notin $entries -or 'Friend/Friend.exe' -notin $entries) {
        throw 'Incomplete archive: executable or public configuration missing.'
    }
} finally { $archive.Dispose() }
Get-FileHash -LiteralPath $releaseZip -Algorithm SHA256
```

This uses the .NET ZIP API because PowerShell `Compress-Archive` skips hidden files. Independently
extract and test the archive you will send, not just the original build folder.
[Microsoft archive documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.archive/compress-archive?view=powershell-5.1).

Share that ZIP through a restricted download link to an initial group of 3–5 volunteers, together
with [TESTER_GUIDE.md](TESTER_GUIDE.md), its release ID, known limitations, and the SHA-256 hash.
You choose and send the link; no files or messages have been sent by preparing this guide.
Never share `%LOCALAPPDATA%\Friend`, tokens, pending upload files, your whole workspace, or
administrator credentials. Every tester creates a different account. Reusing your own account
on their laptop conflicts with the one-installation registration rule.

Unsigned builds may be blocked or show Windows reputation warnings. Do not instruct testers to
disable antivirus or organization policies. If blocked, record the error and provide a signed
build or use an approved testing environment. Signing helps establish publisher identity but
does not guarantee an immediate reputation pass.
[Microsoft signing guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options),
[SmartScreen behavior](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation).

## 6. Deployment options and updates

| Option | Best stage | Work needed beyond the current code |
|---|---|---|
| Portable ZIP through a private link | Small beta; recommended now | Reproducible build, clean-machine tests, release notes, manual updates. |
| Signed installer from your download page | Public Windows release | Installer/uninstaller, signing, update strategy, support page, backups and monitoring. |
| Signed MSIX with App Installer | Managed install/update experience | Package identity, signing, update hosting, test filesystem paths and startup behavior under packaging. |
| Microsoft Store | Broader discovery and distribution | Supported packaging route, listing, policy review, certification, and validation of desktop behavior. |

The existing PyInstaller folder is not an MSIX package or installer. Those options require
implementation and verification. See Microsoft's
[distribution comparison](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/choose-distribution-path)
and [publishing guide](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/publish-first-app).

For beta updates, stop Friend, retain a copy of the previous build, and extract the new full
folder into a stable location. Preserve the same public project configuration. If its path changes,
re-enable startup from the new copy. Do not delete the private application-data folder during an
update: it holds the installation identity, remembered session, and unsent records. Switching
Supabase projects creates a separate account/data environment; it does not migrate existing users.

Apply backward-compatible server migrations before clients that need them. Keep a backup and
test both old and new clients. Reverting an executable does not undo a database migration;
prefer a forward fix over destructive schema rollback. There is no automatic update mechanism yet.

## 7. Roll out to multiple people

1. **Owner verification:** complete the acceptance checks and record build ID, schema version,
   date, tester environment, and evidence. Fix privacy/isolation failures before sharing.
2. **Small private beta:** invite 3–5 people on their own Windows laptops for one week. Observe
   onboarding, collect failures and confusion, and ask whether the activity view is useful.
3. **Larger beta:** after critical fixes, invite 20–30 people for 2–4 weeks. Use the same shared
   backend per environment. Watch email delivery, database growth, error reports, and support effort.
4. **Public launch:** finish reminder delivery, account recovery, privacy controls, signed
   distribution, and update handling. Publish an accurate feature list and support contact.

Before public launch, test backups/restores, configure service monitoring and budget alerts,
review RLS on every exposed table, and decide data retention and account-deletion procedures.
Supabase documents production considerations; free projects can pause after low activity, so
evaluate a service tier suitable for your availability expectations rather than assuming an
unattended beta will always stay online.
[Production checklist](https://supabase.com/docs/guides/deployment/going-into-prod).

As a volume estimate, eight hours at one stored interval per minute is about 480 activity rows
per tracking user per day; transitions can add rows. For 100 such users, that is roughly 48,000
rows per day. Measure actual payload sizes, request counts, indexes, and costs before scaling.
Choose and implement a retention period for raw intervals while preserving useful summaries;
automatic retention is not implemented today.

## 8. Measure success after deployment

Start with a weekly beta scorecard. More computer time is not a success metric for a productivity
companion. Judge whether people find it useful, trust its controls, and choose to return.

| Metric | Definition and current collection method |
|---|---|
| Onboarding completion | Testers who confirm email and sign in / testers who actually try onboarding. Record manually; database users alone do not tell you how many attempts failed. |
| Tracking activation | Registered accounts with at least one positive activity interval / registered accounts. Proxy available in existing DB; opt-out is a valid choice, not a failure. |
| Seven-day return | Among activated users old enough to observe seven days, fraction with a positive interval in days 7–13 after activation. Use observation dates, not upload dates. This measures tracking return, not app opens or satisfaction. |
| Reliability | Completed test scenarios / attempted scenarios; count crashes, duplicate intervals, stuck uploads and sign-in failures separately. Test reports currently provide the evidence. |
| User value | Ask each week: “Did Friend help you?”, “What was confusing?”, “Would you keep it installed?” Record scores plus comments. |
| Reminder usefulness (future) | Done occurrences / delivered occurrences, and snooze/skip/timeout rates. Wait until real delivery, action history and a reliable delivery denominator exist. |
| Support burden | Issues and support minutes per active tester per week. Track manually by release ID. |
| Sustainability | Recurring revenue minus hosting, email, payment, distribution, and support costs. No payment system exists yet. |

Example private-beta targets, chosen for this product rather than industry benchmarks: all
two-account isolation and pause checks pass; at least 4 of 5 testers can onboard without a live
walkthrough; no unresolved crash or data-loss issue; at least 3 of 5 want to keep using it after
a week. Record counts beside percentages because small samples fluctuate.

These read-only queries provide a starting point for an administrator in SQL Editor. They
return aggregate counts; do not expose an administrator credential or this access in the client:

```sql
select
  (select count(*) from public.profiles) as signed_up_accounts,
  (select count(*) from public.device_registrations) as registered_accounts,
  (select count(distinct user_id) from public.activity_sessions
    where active_seconds + idle_seconds > 0) as accounts_with_tracking_data,
  (select count(distinct user_id) from public.activity_sessions
    where started_at >= now() - interval '7 days'
      and active_seconds + idle_seconds > 0) as tracking_accounts_last_7_days;

with first_activity as (
  select user_id, min(started_at) as first_at
  from public.activity_sessions
  where active_seconds + idle_seconds > 0
  group by user_id
), eligible as (
  select * from first_activity where first_at <= now() - interval '14 days'
)
select count(*) as eligible_accounts,
       count(*) filter (where exists (
         select 1 from public.activity_sessions a
         where a.user_id = e.user_id
           and a.started_at >= e.first_at + interval '7 days'
           and a.started_at < e.first_at + interval '14 days'
           and a.active_seconds + a.idle_seconds > 0
       )) as returned_in_days_7_to_13
from eligible e;
```

Exclude staff/test accounts consistently when calculating launch metrics. These queries assume
raw intervals are retained; record activation separately before introducing raw-data deletion.
Delayed offline uploads can revise recent results. The app does not currently collect crash-rate,
page-view, app-launch, or consent-event analytics. If added, make diagnostics opt-in, use minimal
event names/version/error codes, and omit reminder text, image paths, input content and tokens.
Do not infer a user's consent setting merely from an absence of uploads.

## 9. Additional features, in a useful order

| Priority | Feature | Why it matters |
|---|---|---|
| Before a reminder-focused launch | Connect scheduler, popup delivery, actions, retries, missed reminders, active-use clocks and recurrence extension | Completes the central product promise, including three snoozes and the 15-second timeout. |
| Before a broad beta | Password recovery, clear sync errors, app version display, guided onboarding | Reduces blocked registrations and support effort. |
| Before public launch | Account/data deletion, export, explicit retention, self-service device replacement | Gives users practical control over their data and laptop changes. |
| Before public launch | Signed installer, safe updates and opt-in diagnostics | Makes distribution and support reliable. |
| Next | Quiet hours, focus sessions, keyboard/screen-reader support, local-time daily summaries | Makes the app less distracting and easier to use. |
| Next | Weekly personal insights and flexible reminders | Creates ongoing value beyond counting laptop time. |
| Later | Sprite animation and optional theme packs | Extends the existing cloud-backed character customization. Use artwork with redistribution rights. |
| Later | Calendar integration and optional web dashboard | Adds context; requires separate, explicit permissions and a secure service design. |

These are proposals, not features added by this document. Prioritize measured user needs over
adding more collection. Employer surveillance or reading application contents is not needed for
this product's current privacy model.

## 10. Can Friend earn money?

Potentially, if users repeatedly find it useful and are willing to pay. That has not been validated.
First complete the core reminder experience and run the beta. Ask which improvement people would
pay for and test a clear offer before building a complex subscription system.

| Model | Possible offer | Main tradeoff |
|---|---|---|
| Free core + subscription | Basic reminders free; richer personal reports, customization, sync features paid | Recurring revenue can fund ongoing cloud costs; paid value must be clear. |
| Paid theme/character packs | Optional cosmetic purchases | Preserves useful free features; requires licensed or original art. |
| One-time purchase | Paid desktop license with a clearly bounded service/support promise | Simple purchase, but unlimited lifetime cloud service creates continuing costs. |
| Team licenses later | Voluntary personal-wellbeing tools funded by an organization | Requires team billing/admin design and clear employee privacy boundaries. |

An illustrative experiment could test a price around INR 149 per month, not a market recommendation
or a forecast. At 100 paying users that is INR 14,900 monthly gross, before payment fees, refunds,
taxes, hosting, email and support. If contribution per payer were INR 100 and fixed monthly costs
INR 5,000, arithmetic break-even would be 50 payers. Replace every assumption with actual costs
and include unpaid users' infrastructure use. Signups alone are not revenue.

Payments need a trusted server component: verify payment-provider webhooks, store subscription
entitlements securely, and prevent clients from setting their own paid status. Never ship payment
secrets in Friend. Plan cancellations, failed renewals, refunds, invoices and support. Review
distribution/dependency/artwork licenses before selling; billing and commercial-release work
are not implemented here. Avoid funding the product by selling personal activity records.

For the next step, run the local acceptance checks, rebuild a verified beta folder, configure
external signup email, and send the tester handout to a few volunteers. Expand only after their
results show the basic experience is reliable and useful.
