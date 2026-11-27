"""Compile default artwork into Python so runtime never depends on an external image path."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    executable = Path(sys.executable).with_name(
        "pyside6-rcc.exe" if sys.platform == "win32" else "pyside6-rcc"
    )
    target = ROOT / "companion/character/resources_rc.py"
    subprocess.run(
        [str(executable), str(ROOT / "assets/characters/characters.qrc"), "-o", str(target)],
        check=True,
    )
    content = target.read_text(encoding="utf-8")
    target.write_text("# ruff: noqa\n" + content, encoding="utf-8")


if __name__ == "__main__":
    main()
