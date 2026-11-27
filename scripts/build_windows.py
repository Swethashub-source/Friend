"""Build a portable Windows folder; no account secrets or personal files are bundled."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from companion.config import load_config  # noqa: E402


def main() -> None:
    config = load_config()
    unconfigured = "--unconfigured" in sys.argv
    if config.issue and not unconfigured:
        raise SystemExit(
            "Configure the service URL and publishable key before building: " + config.issue
        )
    subprocess.run([sys.executable, str(ROOT / "scripts/embed_characters.py")], check=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--windowed",
            "--onedir",
            "--name",
            "Friend",
            "--collect-data",
            "tzdata",
            "--collect-data",
            "supabase_auth",
            "--distpath",
            str(ROOT / "dist"),
            "--workpath",
            str(ROOT / "build"),
            "--specpath",
            str(ROOT / "build"),
            str(ROOT / "main.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    target = ROOT / "dist" / "Friend"
    # Write just the two validated public values, never copy a developer's whole .env.
    (target / ".env").write_text(
        "SUPABASE_URL=\nSUPABASE_PUBLISHABLE_KEY=\n"
        if unconfigured
        else f"SUPABASE_URL={config.url}\nSUPABASE_PUBLISHABLE_KEY={config.publishable_key}\n",
        encoding="utf-8",
    )
    (target / "START_HERE.txt").write_text(
        "Keep this entire folder in a permanent location. Double-click Friend.exe.\n"
        "Create your account, confirm email, and sign in. Enable tracking on Activity.\n"
        "Choose Start Friend with Windows on Account. Closing the window keeps it in the tray.\n"
        "Use the tray menu to pause, resume, open or quit. No Python or VS Code is needed.\n",
        encoding="utf-8",
    )
    print("Built dist/Friend. Test on a clean Windows account before distributing.")
    if unconfigured:
        print("Unconfigured preview only: the administrator must set dist/Friend/.env.")


if __name__ == "__main__":
    main()
