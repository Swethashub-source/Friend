# Friend: every project file and why it exists

This guide covers the current application source, configuration, migrations, scripts, tests,
documentation, and generated files. Paths below are relative to the project root. You do not
run every file separately: launch `main.py`, and Python imports the pieces it needs.

## 1. Start with the execution flow

```text
main.py
  -> companion/app.py: start Qt, prevent duplicate app instances
       -> dashboard/window.py: build the window, controls, tray and timers
            -> config.py: load the public Supabase settings
            -> system/private_store.py: encrypted login and upload files
            -> sync/worker.py: run cloud calls off the UI thread
                 -> database/cloud.py: authenticate and read/write Supabase

After sign-in and explicit tracking consent:
  window.py timer -> activity/tracker.py -> read Windows idle timing
    -> close an observation interval -> private_store.py saves it locally
    -> window.py retry timer -> worker.py -> cloud.py uploads the interval
    -> PostgreSQL trigger from migration 005 updates the daily total

Windows lock/sleep/shutdown events:
  system/lifecycle.py -> window.py -> pause/stop tracker.py
```

Qt is the desktop UI library. Its event loop waits for clicks, timer events and Windows messages.
The worker is a background thread inside Friend, not a separate cloud server. SQL triggers and
functions run on PostgreSQL; Python methods run on the laptop.

## 2. Files at the project root

| File | What it does | Why we need it |
|---|---|---|
| [main.py](../main.py) | Imports `companion.app.main()` and calls it when launched directly. | Gives the developer and packaging tool one small, predictable entry point. |
| [pyproject.toml](../pyproject.toml) | Declares the project name/version, supported Python versions, runtime libraries, development tools, pytest configuration and Ruff rules. | Centralizes project and tooling settings. It does not contain database credentials. |
| [uv.lock](../uv.lock) | Records resolved dependency versions and package information for `uv`. | Makes `uv sync --locked` reproducible rather than choosing new compatible versions on every installation. Update it through the dependency tool. |
| [requirements.txt](../requirements.txt) | Lists runtime and verification dependencies for a pip-based installation. | Provides an alternative to `uv`; its version ranges do not pin the exact environment as the lock file does. Keep it aligned with project dependencies. |
| [requirements-build.txt](../requirements-build.txt) | Declares the PyInstaller build dependency. | Building an EXE needs tools beyond those needed to run the Python app. End users do not install this. |
| `.env` | Stores this installation's public Supabase URL and publishable key. | Selects the backend without hard-coding it in Python. Authentication tokens are stored elsewhere. |
| [.env.example](../.env.example) | Shows the required configuration variable names with blank values. | Gives new developers an editable template without personal configuration. |
| [.gitignore](../.gitignore) | Lists local configuration, environments, caches and generated artifacts to exclude from Git. | Keeps generated or machine-specific files out of source history. It is not encryption or an access-control mechanism. |
| [README.md](../README.md) | Introduces the product, current limits, run command and other guides. | Provides the first page for someone opening the project. |

The key libraries have specific jobs: PySide6 creates the desktop UI; `supabase` provides the
Auth/database client; `python-dotenv` reads configuration; `tzdata` supplies timezone data;
Pillow validates images. pytest and pytest-qt run tests, Ruff checks code, and pglast parses SQL.
These external libraries live in the environment, not in your application source folders.

## 3. The `companion/` application package

### `companion/app.py`: process startup and shutdown

Creates `QApplication`, which runs the desktop event loop. Acquires `friend.lock` through
`QLockFile` so opening Friend twice does not start two trackers. Creates the dashboard, enables
its tray icon and Windows event listener, and schedules remembered-account restoration.

`--background` starts with the dashboard hidden when a tray is available. `--smoke-test` builds
the UI and exits shortly afterwards without authentication or tracking. When the application
quits, an additional callback asks the tracker to close its current interval.

We keep this separate from `main.py` so process setup has a clear home and the entry point stays
simple. Starting the process does not automatically grant tracking consent.

### `companion/config.py`: backend configuration

`load_config()` reads `.env` from the project root during development or beside the packaged EXE.
Explicit environment variables take precedence. `CloudConfig` holds the URL and publishable key;
its `issue` property validates the URL and acceptable client key format and rejects privileged keys.

This keeps configuration rules out of the dashboard and cloud request code. Validation is local:
a correctly shaped URL/key does not establish that the server exists, accepts it, or has migrations.

### `companion/dashboard/window.py`: screens and coordination

`Dashboard` is the main window. It creates Overview, Account, How Friend works, My reminders,
Add reminder, Character studio and Activity pages. It handles form input, navigation, messages,
loading state, theme switching and tray actions.

It also coordinates services, so this file currently contains more than visual layout:

| Methods or fields | Responsibility |
|---|---|
| `_submit()`, `_success()`, `_failure()`, `_finished()` | Send a job to the worker and update the UI when it finishes. |
| `sign_up()`, `sign_in()`, `restore_account()`, `sign_out()` | Connect account controls to the cloud service and remembered login. |
| `_toggle_activity()`, `_start_activity_tracking()`, `_stop_activity_tracking()` | Apply consent and start/stop tracking. |
| `_activity_tick()`, `_activity_snapshot()`, `_activity_session()` | Sample activity, display counters and save completed intervals. |
| `_retry()`, `_flush_activity_session()` | Retry connectivity and upload pending activity through the worker. |
| `save_reminder()`, `save_character()`, `create_category()` | Validate/collect form data and submit the corresponding cloud operation. |
| `_handle_system_event()` | React to lock, sleep, unlock, resume and shutdown notifications. |
| `enable_tray()`, `closeEvent()`, `quit_friend()` | Distinguish hiding the window from exiting Friend. |
| `activity_timer`, `retry` | Trigger activity sampling and 30-second retry checks. |

The dashboard uses `QSettings` to remember tracking consent under a key that includes the project
and user. The cloud `Snapshot` is cached in memory for display. `busy` and a single-thread worker
pool serialize cloud jobs. A slow request should not freeze window navigation.

### `companion/dashboard/theme.py`: appearance

`stylesheet(dark)` returns the Qt stylesheet for light/dark colors, labels, cards, buttons and
input fields. It styles named widgets created in `window.py`.

We keep visual rules here so changing colors or spacing does not require editing authentication,
activity calculations or SQL. This file does not fetch data or control tracking.

### `companion/database/cloud.py`: authentication and cloud data

`CloudService` owns the Supabase client and account state. It signs up/signs in users, restores
and refreshes tokens, calls registration/bootstrap functions, fetches a `Snapshot`, saves
categories/reminders/character metadata, and uploads activity intervals.

`Snapshot` groups the loaded profile, categories, reminders, occurrences, characters and daily
summaries for the dashboard. `CloudError` provides safe error messages rather than displaying raw
server exceptions that might contain private details.

The service asks `private_store.py` to save remembered tokens and pending activity. During sync,
it uploads up to 50 pending intervals, removing each local file only after a successful response.
It calls SQL functions through RPC (a request to execute a named server function), including
`bootstrap_companion`, `register_companion_device`, and `act_on_occurrence`.

We centralize these operations so UI code does not construct every HTTP request. This is a
desktop client for the shared database, not the database itself. RLS and constraints enforce
server-side ownership even when a user bypasses the normal UI.

### `companion/sync/worker.py`: keep the UI responsive

`CloudJob` wraps one callable, such as “refresh my cloud data.” It runs in the dashboard's
thread pool and emits succeeded, failed and finished signals. The dashboard receives these
signals on its UI side and updates the controls. Captured values such as sign-in passwords are
released after the job finishes.

Without this separation, slow network operations on the UI thread would block clicks and
repainting. This file does not schedule reminders, persist a queue or upload by itself; the
dashboard submits jobs and `cloud.py` performs their cloud work.

### `companion/activity/tracker.py`: estimate active and idle time

`WindowsLastInputReader` obtains the Windows last-input timestamp and compares it with system
uptime. It returns elapsed idle seconds, not key values or mouse coordinates.

`ActivityTracker` samples that reader, normally every 15 seconds. It classifies the interval using
the idle threshold, tracks durations, handles large timer gaps, and closes bounded intervals on
checkpoints, state changes, stopping or UTC date changes. `ActivitySession` holds a completed
interval; `ActivitySnapshot` holds current counters for display. `ActivityUnavailable` represents
an unavailable OS signal.

The tracker reports completed intervals through a callback supplied by the dashboard. It neither
logs into Supabase nor draws the UI. This separation also lets tests provide fake clocks and idle
readers instead of requiring real keyboard activity. Measurements are sampled estimates.

### `companion/system/lifecycle.py`: respond to Windows events

`WindowsLifecycleMonitor` registers for session notifications and inspects native messages passed
through Qt. It translates them into app events such as lock, unlock, sleep, resume and shutdown.
It also distinguishes a proposed session end from a confirmed or cancelled shutdown.

We need these events because waiting for the idle polling timer alone cannot reliably handle a
locked or sleeping laptop. The monitor informs `window.py`; the dashboard decides what to pause
or resume. It does not upload anything or measure input content.

### `companion/system/startup.py`: launch after Windows sign-in

Builds a launch command and adds/removes/checks the current Windows user's registry Run entry.
For a packaged app it targets the EXE; for development it targets Python and `main.py`. Both use
`--background`.

This implements the Account page's optional startup checkbox. It is separate from tracking
consent: opening Friend on login and authorizing activity collection are different choices.
It does not install a system service or run while Windows is shut down.

### `companion/system/private_store.py`: local encrypted state

`PrivateStore` reads/writes small encrypted files with Windows DPAPI. It partitions data by
project URL and uses a temporary file plus replacement for writes. If encryption fails, it does
not fall back to plaintext. `installation_id()` generates and retains a random installation UUID.

`ActivityOutbox` stores pending activity records in per-account folders and checks their owner
when reading them. This is needed to survive temporary network failures and process restarts
without sending one account's pending activity as another account.

This is local credential storage and a retry queue. Supabase remains the application database;
there is no SQLite database. The exact stored files are described in section 9 below.

### `companion/scheduler/models.py`: reminder vocabulary and validation

Defines `Priority`, `SchedulingMode`, `Recurrence` and `OccurrenceStatus`, so code uses consistent
values instead of unrelated strings. `ReminderDraft` holds form data and validates titles,
messages, schedule fields, dates and snooze duration. For `active_use`, a fixed `scheduled_time`
is rejected. Constants define a snooze limit of 3 and a response timeout of 15 seconds.

`ReminderOccurrence` is a typed representation of one reminder instance. Much of the current
cloud/UI code still uses dictionary rows instead; declaring a model does not make it a database
table or automatically route data through it.

### `companion/scheduler/recurrence.py`: pure reminder calculations

`fixed_occurrences()` calculates dates/times for once, daily and weekly rules and returns UTC
instants. `cloud.py` uses it when saving fixed-time reminders to create a bounded set of instances.

`mark_missed()` describes the pending-to-missed transition after a 30-minute grace period.
`apply_snooze()` calculates the next status/count, with the third attempt becoming skipped.
These helpers can be tested without a UI or database. The actual database snooze operation is
implemented separately in migration 006.

The dashboard owns the delivery loop: fixed-time occurrences are checked on a 15-second Qt
timer, and active-use rules are checked from activity snapshots. Missed/recurrence horizon
management remains separate from this local delivery path.

### `companion/character/profile.py`: validate the chosen image

`inspect_image()` checks the selected local file, its size, readable image format and pixel count,
then returns a `CharacterImage` containing its resolved path, format and dimensions. It accepts
PNG, JPEG and WebP; `CharacterImageError` explains validation failures.

This rejects unsuitable images before display/save. `character/cache.py` creates validated,
atomic app-data copies scoped by project/account. `CloudService.create_character()` uploads the
bytes to private Storage and records the object path and dimensions in `character_profiles`.
Refresh restores missing/corrupt cache files. Legacy local-only profiles require an explicit save.

### `companion/character/overlay.py`: reusable popup component

`CharacterOverlay` creates a transparent, borderless, always-on-top window. Its Nobita companion
walks in from the left; the message and buttons fade and bounce into place together. On a response,
it stays visible for a happy or sad reaction, then walks off to the left. Owned animation timers
stop on hide/close, and repeated clicks cannot submit duplicate actions.
The native window stays within the monitor work area; only a child scene moves for the entrance
and departure, avoiding Windows DPI geometry negotiation for offscreen native windows. Important
reminders show the same message and actions directly, with a priority label instead of a reveal step.

`character/sprite_friend.py` animates the embedded 4×4 Nobita atlas with blinking, waving,
walking and happy/disappointed expressions. `resources_rc.py` contains the image bytes; regenerate
it with `scripts/embed_characters.py` after changing the source artwork. `pixel_friend.py` remains
the portrait renderer and emergency pixel fallback. Saving an uploaded image selects it and uses
bounce/tilt without changing its face. Character Studio's Nobita checkbox switches back to the
built-in animation and remembers the choice per account/project on this Windows profile.
Both use the same reminder lifecycle. Studio preview never updates a reminder.

A one-shot timer emits a snooze action if no response arrives within 15 seconds after the message
and controls finish appearing. The component
emits action signals but does not know which DB occurrence to update; the dashboard supplies that
context and sends fixed-occurrence actions through the cloud service. Active-use delivery uses a
local delivery event while the opt-in activity tracker is running.

### All `__init__.py` files

These identify regular Python packages and document their purpose. Their current contents are
short docstrings; they do not start services or import the whole application automatically.

| File | Package it identifies |
|---|---|
| `companion/__init__.py` | Main application package. |
| `companion/activity/__init__.py` | Activity reader and tracker. |
| `companion/character/__init__.py` | Image and overlay components. |
| `companion/dashboard/__init__.py` | Main UI and appearance. |
| `companion/database/__init__.py` | Supabase data access. |
| `companion/scheduler/__init__.py` | Reminder models/calculations. |
| `companion/sync/__init__.py` | Background cloud jobs. |
| `companion/system/__init__.py` | Windows integration and private storage. |
| `tests/__init__.py` | Test package, rather than runtime product behavior. |

## 4. `migrations/`: change the database in sequence

A migration is a numbered SQL script that advances the database schema. These scripts are
applied by an administrator, not run on every app launch. Once installed, their tables, triggers,
functions and policies stay in PostgreSQL. New users get rows in these tables, not fresh tables
or a new database. The migration ledger records which versions have been applied.

| File | What it creates/changes | Why it is needed |
|---|---|---|
| [001_foundation.sql](../migrations/001_foundation.sql) | Profiles, categories, migration ledger, timestamp trigger and initial bootstrap function. | Establishes the initial identity/profile and category structure. |
| [002_reminders.sql](../migrations/002_reminders.sql) | `reminder_templates`, `reminder_occurrences`, `task_history`, constraints and indexes. | Separates reusable rules, individual instances and their action log. |
| [003_characters.sql](../migrations/003_characters.sql) | `character_profiles` with image references and display preferences. | Retains selected character metadata; migration 007 enables private image storage. |
| [004_activity.sql](../migrations/004_activity.sql) | `activity_sessions` and `daily_activity_summaries`. | Stores detailed observed intervals and readable daily totals. |
| [005_shared_workspace.sql](../migrations/005_shared_workspace.sql) | Adds `user_id` ownership, tenant-safe foreign keys/uniqueness/RLS, signup profile trigger, device registration, task-action RPC, and activity-summary trigger. | Converts the original single-user schema to one shared database for multiple users. |
| [006_reminder_policy.sql](../migrations/006_reminder_policy.sql) | Clears legacy active-use clock values, requires their clock field to be null, caps snooze count, replaces the task-action function. | Enforces the updated schedule and three-snooze policy on the server. |
| [007_character_storage.sql](../migrations/007_character_storage.sql) | Creates private character Storage and owner-only policies. | Allows account-based image recovery after local deletion. |

Read the schema cumulatively: migration 005 replaces earlier permissive policies, and 006
replaces the task-action function from 005. Do not infer current multi-user protection from 001
alone. Fresh projects need all seven; an existing project needs only unapplied migrations.

The distinction between Python and SQL is useful here: `cloud.py` requests an operation,
PostgreSQL validates it against ownership/constraints, and a trigger can update another table
within the same transaction. For example, inserting a new activity interval updates the UTC
daily summary through migration 005's `companion_activity_total()` function.

## 5. `scripts/`: build and administrative utilities

| File | What it does and why |
|---|---|
| [build_windows.py](../scripts/build_windows.py) | Runs PyInstaller to produce `dist/Friend`, includes runtime resources, and writes only the two public config settings plus `START_HERE.txt`. Converts the development project into a folder users can launch without Python. It does not apply migrations, sign an installer or publish files. |
| [admin_users.sql](../scripts/admin_users.sql) | Read-only user directory query joining Auth, profiles and device registrations for a trusted administrator. Includes a commented manual device-replacement procedure. Needed because ordinary users must not have access to everyone's signup details. |

## 6. `tests/`: evidence that behavior works

Tests run during development/verification, not during a normal Friend launch. Python tests mostly
use fake data, clocks or clients so they do not need real account credentials. Real Windows and
hosted testing are still separate release checks.

| File | What it checks or supplies | Why it matters |
|---|---|---|
| [test_config.py](../tests/test_config.py) | URL/key acceptance and rejection, configuration reload and environment precedence. | Avoids loading privileged keys or using stale configuration. |
| [test_cloud.py](../tests/test_cloud.py) | Bootstrap/read flow, token refresh, error redaction, partial-session cleanup, client construction and active-use validation. | Checks cloud-service behavior without depending on a live backend. |
| [test_dashboard.py](../tests/test_dashboard.py) | Navigation, theme, responsive UI during a delayed cloud call, failures and retries. | Checks that network work does not make the desktop window unusable. |
| [test_activity.py](../tests/test_activity.py) | Active/idle duration calculations and excluding large sleep gaps with fake clocks. | Catches incorrect time accounting reproducibly. |
| [test_reliability.py](../tests/test_reliability.py) | Windows encryption, project/account separation, durable uploads, remembered login, checkpoints and consent/lifecycle interactions. | Covers failures that can lose data, mix accounts or resume tracking incorrectly. These tests are Windows-specific. |
| [test_recurrence.py](../tests/test_recurrence.py) | Daily/weekly UTC schedule results, missed grace period and three-snooze helper. | Checks reminder calculations independently of rendering/network. |
| [test_character.py](../tests/test_character.py) | Image acceptance/rejection and the timeout handler emitting a snooze signal. | Checks validation and component behavior; it does not prove full automatic delivery or measure a real 15-second wait. |
| [test_migration.py](../tests/test_migration.py) | Parses all migrations as PostgreSQL SQL using pglast. | Finds syntax errors; parsing alone cannot prove RLS or stored-function behavior. |
| [render_preview.py](../tests/render_preview.py) | Renders real UI pages offscreen into `artifacts/shared-ui`. | Produces screenshots for visual review without contacting Supabase. Run explicitly; it is not a pytest test. |
| [postgres_bootstrap.sql](../tests/postgres_bootstrap.sql) | Creates minimal Auth stand-ins and roles for disposable local PostgreSQL. | Allows local schema tests. Never run this file on hosted Supabase, which already provides Auth. |
| [shared_database.sql](../tests/shared_database.sql) | Creates two temporary identities in a rollback transaction and tests isolation, foreign keys, registration, snoozes, history, summary deduplication and cascades. | Exercises real PostgreSQL behavior beyond SQL parsing. Use a disposable migrated database. |
| [legacy_single_user.sql](../tests/legacy_single_user.sql) | Creates old-format sample data after 001–004 and before 005. | Provides an upgrade fixture rather than testing only empty databases. |
| [legacy_upgrade_assert.sql](../tests/legacy_upgrade_assert.sql) | Checks ownership and rebuilt totals after upgrading the legacy fixture. | Detects migration changes that lose or misassign existing data. |

SQL test scripts do not run automatically just because pytest passes. Their execution order and
database setup matter. See [VERIFICATION.md](VERIFICATION.md).

## 7. `docs/`: which guide to read for each question

| File | Purpose |
|---|---|
| [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md) | This file: explains each project file and how code connects. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Explains runtime flow, privacy boundaries, storage and implementation limits. |
| [DB_DESIGN.md](DB_DESIGN.md) | Database relationship diagram, table purposes and ownership model. |
| [SETUP.md](SETUP.md) | Administrator setup, migrations, account onboarding, building and troubleshooting. |
| [VERIFICATION.md](VERIFICATION.md) | Records verified behavior and remaining release checks. |
| [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) | Run/test/share instructions, distribution options, rollout, metrics, feature priorities and revenue experiments. |
| [TESTER_GUIDE.md](TESTER_GUIDE.md) | Short handout for people trying the beta on their own laptops. |

## 8. Assets and generated files

| Path | Purpose; whether you edit/share it |
|---|---|
| `assets/characters/characters.qrc` | Maps the bundled Nobita artwork to its embedded Qt resource path. |
| `assets/characters/nobita/sprites-clean.png` | Selected default animation atlas; used to regenerate the embedded resource. Personal character images use private cloud storage and an app-data cache. |
| `.venv/` | Generated Python environment containing installed dependencies. Recreate using dependency commands; do not edit library files to change your app. |
| `.python/` | Locally downloaded Python interpreter used by development tooling. Not application source. |
| `.uv-cache/`, `.uv-cache2/`, `.uv-cache3/` | Dependency download/install caches from local tooling runs. Their numbered names reflect separate runs, not different app components. |
| `.pytest_cache/`, `.ruff_cache/` | Generated test/lint caches. No runtime product behavior. |
| `__pycache__/` and `*.pyc` | Python bytecode caches generated from source files. Some may remain from deleted modules; read the current `.py` files to understand the app. |
| `artifacts/` | Generated screenshots and test temporary files. Used for inspection, not the production application data store. |
| `build/Friend.spec` | Generated PyInstaller instructions. The build script currently recreates this; change `scripts/build_windows.py` for persistent packaging changes. |
| `build/Friend/*.toc` | PyInstaller inventories of analyzed/collected components. Useful during build diagnosis; not hand-written features. |
| `build/Friend/base_library.zip`, `PYZ-00.pyz`, `Friend.pkg` | Intermediate bundles of runtime/Python code assembled by the packager. |
| `build/Friend/Friend.exe` | Intermediate executable; use the completed distribution folder instead of sharing this file alone. |
| `build/Friend/warn-Friend.txt`, `xref-Friend.html` | Build warnings and import dependency report. Help investigate missing modules or packaging failures. |
| `dist/Friend/Friend.exe` | Generated desktop entry point for end users. Rebuild after source changes. |
| `dist/Friend/_internal/` | Bundled Python/Qt/libraries and runtime resources. Keep it together with the EXE. |
| `dist/Friend/.env` | Public backend configuration for the packaged app, separate from the source `.env`. |
| `dist/Friend/START_HERE.txt` | Generated short launch instructions for recipients. |
| `dist/Friend-beta-*.zip`, if created | A versioned archive of the distribution for sharing. Creating it does not publish it automatically. |

Dependencies contain many third-party files; their role here is the bundled runtime. They are
not additional Friend modules to maintain individually. Generated outputs can be recreated,
but private runtime data in the next section must not be treated as a disposable build cache.

## 9. Files created outside the project while Friend runs

`system/private_store.py` normally uses `%LOCALAPPDATA%\Friend`. It hashes the project URL to
choose a project-specific subfolder. Pending uploads also use a hash of their account ID.

| Runtime item | Why it exists |
|---|---|
| `friend.lock` | Prevents two simultaneous Friend processes from starting duplicate trackers. |
| `<project-scope>/installation.bin` | Encrypted random installation UUID, preserving the identity registered with Supabase. |
| `<project-scope>/session.bin` | Encrypted access/refresh tokens so normal restarts can restore authentication without saving a password. |
| `<project-scope>/pending/<account-scope>/<session-id>.bin` | Encrypted activity waiting for successful upload under its original account. |
| Temporary `.tmp` file during a private write | Lets a completed encrypted write replace the destination rather than overwriting it piece by piece. |
| Qt `QSettings` preferences | Remember the account's tracking consent; on Windows the native settings normally live in the registry. |
| Windows registry Run entry | Remembers the optional launch command configured by `startup.py`. |

Deleting these can discard unsent data or installation identity. They are not included when
building `dist/Friend`. User-selected character files stay wherever the user selected them;
they are not implicitly stored here either.

## 10. Follow two concrete operations

**Saving a reminder:** a click calls `window.py:save_reminder()`, which builds and validates a
`ReminderDraft` from `models.py`. The dashboard submits a `CloudJob` from `worker.py`.
`cloud.py:create_reminder()` inserts the template; for fixed-time rules it calls
`recurrence.py:fixed_occurrences()` and inserts instances. The worker reports the result to the
dashboard. Its delivery timer then shows due fixed occurrences through `CharacterOverlay`; active
use is checked whenever the activity tracker reports another sample. Editing follows the same
form through `cloud.py:update_reminder()`.

**Recording one minute of activity:** `window.py`'s timer calls `tracker.py:tick()` approximately
four times. A closed interval reaches the dashboard callback, which writes it using
`private_store.py:ActivityOutbox`. A retry cycle submits `cloud.py:sync_activity()` through the
worker. PostgreSQL inserts the interval and updates its daily summary. On successful upload,
the service removes the pending local file. The UI loads cloud totals on refresh.

## 11. Where to make a particular change

| Desired change | Start here |
|---|---|
| New screen or button | `dashboard/window.py`; appearance in `dashboard/theme.py`. |
| Different active/idle accounting | `activity/tracker.py` and its tests. |
| Different lock/sleep handling | `system/lifecycle.py` plus dashboard event handling. |
| New cloud read/write | `database/cloud.py`, submitted through the worker. |
| New field/table/constraint | Add a new numbered migration, then update models/cloud/UI and relevant tests. Preserve already-applied migration history. |
| Reminder rule validation | `scheduler/models.py`; match server rules in a migration. |
| Reminder dates or repetition | `scheduler/recurrence.py`. |
| Character validation or entrance animation | `character/profile.py` or `character/overlay.py`. |
| Startup command or EXE contents | `system/startup.py` or `scripts/build_windows.py`. |

For a first reading, use this order: `main.py` → `companion/app.py` → the dashboard constructor
and `_submit()` → `sync/worker.py` → `database/cloud.py` → `activity/tracker.py` →
`system/private_store.py` → migrations 001–007. Then read tests for the feature you are changing.
