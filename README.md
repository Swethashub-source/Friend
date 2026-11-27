# Friend

Friend is a little companion that helps you stay organized, focused, and consistent!

Friend uses **one shared Supabase PostgreSQL database for all users**. Each user registers an
account, signs in on one Windows installation, and chooses whether to track activity. Every
application row belongs to that account through `user_id` and PostgreSQL row-level security.
No database is provisioned for each signup. End users do not need Supabase accounts or VS Code.

An unconfigured Windows preview is available at `dist/Friend/Friend.exe`. Keep its whole folder
together. The administrator supplies the shared service configuration in `dist/Friend/.env`.

The implemented account/activity flow includes email signup, automatic profiles, installation
registration, Windows-encrypted remembered sign-in, opt-in tracking, a durable encrypted upload
queue, automatic retries, daily UTC totals, tray controls, and optional Windows startup.
The local SQLite provider and local-account shortcut have been removed. Temporary encrypted
files hold credentials and pending uploads; Supabase is the only application database.

**Deployment still requires hosted validation and a current configured build.** The source
`.env` is configured in this workspace; the existing packaged preview has blank settings.
Rebuild and test it before sharing. Apply migrations 001 through 007 before allowing multiple users.
Never deploy only 001?004: those historical migrations allowed all authenticated accounts to
access the original single-user data.

- [Setup and deployment](docs/SETUP.md): administrator setup once, then end-user onboarding.
- [Run, verify, share, deploy and grow](docs/DEPLOYMENT_GUIDE.md): practical release steps,
  deployment options, success metrics, feature priorities and revenue experiments.
- [Beta tester handout](docs/TESTER_GUIDE.md): send with a verified release ZIP.
- [Database diagram and table purposes](docs/DB_DESIGN.md).
- [Code flow and privacy](docs/ARCHITECTURE.md).
- [Every file explained](docs/CODE_WALKTHROUGH.md): responsibilities, why each file exists,
  runtime examples and a suggested reading order.
- [Tests and release checks](docs/VERIFICATION.md).
- [Administrator user directory query](scripts/admin_users.sql).

For development:

```powershell
uv sync --locked --python 3.12
.\.venv\Scripts\python.exe main.py
```

## Restart after code changes

1. In the Windows system tray (including the hidden-icons arrow), right-click Friend and choose
   **Quit Friend**. Closing the dashboard with **X** only hides it; it does not load new code.
2. If a VS Code debug session is still active, stop it with **Shift+F5**.
3. From this project's terminal, run `.\.venv\Scripts\python.exe main.py`, or launch
   **Friend (local debug)** with **F5**. The source version uses the project-root `.env`.
4. Open **Character studio**, enable **Use animated Nobita for reminders**, and click
   **Preview animated reminder**. Try Acknowledge and Snooze in separate previews.

If you changed the bundled artwork, run `.\.venv\Scripts\python.exe scripts/embed_characters.py`
before launching. Ordinary Python edits need only a restart. If you changed SQL, apply only the
unapplied migrations in Supabase; restarting Python does not change the database schema.

If testing `dist/Friend/Friend.exe`, quit it first, then rebuild and launch the new executable:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe scripts/build_windows.py
.\dist\Friend\Friend.exe
```

The build validates the root `.env`, copies only public client configuration into `dist/Friend/.env`,
and embeds the default artwork. Editing Python files does not update an already-built EXE.

## Prepare a GitHub commit

Commit source, tests, migrations, documentation, `uv.lock`, the blank `.env.example`, and the
bundled Nobita artwork/resource module. `.gitignore` excludes local `.env` variants, virtual
environments, tool caches, builds, test screenshots, temporary files and personal editor settings.
Keep `.env` on your machine. For a fresh clone, copy `.env.example` to `.env` and configure it.

Review the files before committing; the final two commands show filenames and staged changes:

```powershell
git status --short
git add .
git diff --cached --stat
git diff --cached
```

`.gitignore` does not remove files already tracked by Git. This repository had no tracked files
when the initial cleanup was performed.

The reminder/category editor and character-image editor are retained. Active-use rules keep
`scheduled_time` empty, and the database enforces a three-snooze policy. The dashboard delivers
fixed-time occurrences and active-use reminders through the character overlay while Friend is
running, including when the main window is in the tray. The overlay automatically emits a snooze
action after 15 seconds without a response. Nobita is the default animated companion: he walks
in from the left, blinks and waves, smiles/hops on Acknowledge, and looks disappointed on Snooze
before turning and walking away. Try it from
**Character studio → Preview animated reminder**; no image upload or sign-in is needed to preview.
The 16-frame artwork lives in `assets/characters/nobita/sprites-clean.png` and is embedded in
`companion/character/resources_rc.py`. Runtime does not depend on the original PNG or internet.
The Windows build regenerates this embedded resource automatically. **Character studio → Use
animated Nobita for reminders** restores the default; the choice is remembered per account/project
on this Windows profile. Choose an image and **Save character** to use your own image instead.
Saving uploads a private copy to your account in Supabase Storage and keeps a disposable local
cache under `%LOCALAPPDATA%/Friend`. Moving or deleting the original image no longer breaks it.
Missing cache files are downloaded on sign-in, refresh, or the background retry check. Recovery
requires a connection; Nobita remains available while the image cannot be downloaded.
After applying migration 007, choose and save any older character image once to back it up.
Images already deleted before backup must be selected again from another copy.
Uploaded characters keep the animated entrance, happy/sad body motion and exit (the original
facial artwork stays unchanged). Reminders offer only **Acknowledge** and **Snooze**.
