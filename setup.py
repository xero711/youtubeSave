# -*- coding: utf-8 -*-
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
VENV_DIR = PROJECT_DIR / ".venv"
SPEC_FILE = PROJECT_DIR / "YoutubeSave.spec"


def venv_python() -> Path:
    return VENV_DIR / "Scripts" / "python.exe"


def run(command: list[str | Path], check: bool = True) -> subprocess.CompletedProcess[str]:
    printable = " ".join(str(part) for part in command)
    print(f"+ {printable}")
    return subprocess.run(
        [str(part) for part in command],
        cwd=PROJECT_DIR,
        text=True,
        check=check,
    )


def ensure_venv() -> Path:
    python = venv_python()
    if not python.exists():
        run([sys.executable, "-m", "venv", VENV_DIR])
    return python


def install_dependencies() -> Path:
    python = ensure_venv()
    run([python, "-m", "pip", "install", "--upgrade", "pip"])
    run([python, "-m", "pip", "install", "--upgrade", "-r", PROJECT_DIR / "requirements.txt"])
    return python


def run_app() -> None:
    python = install_dependencies()
    run([python, PROJECT_DIR / "YoutubeSave.py"], check=False)


def build_executable() -> None:
    python = install_dependencies()
    run([python, PROJECT_DIR / "YoutubeSave.py", "--download-ytdlp"])
    run([python, "-m", "PyInstaller", "--clean", "--noconfirm", SPEC_FILE])
    exe = PROJECT_DIR / "dist" / "YoutubeSave_v2.0.exe"
    print()
    if exe.exists():
        print(f"Build complete: {exe}")
    else:
        print("Build finished, but the expected exe was not found. Check the dist folder.")


def main() -> None:
    parser = argparse.ArgumentParser(description="YoutubeSave setup helper")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("install", "run", "build"),
        default="install",
        help="install dependencies, run the app, or build the exe",
    )
    args = parser.parse_args()

    if not (PROJECT_DIR / "YoutubeSave.py").exists():
        raise SystemExit("YoutubeSave.py was not found. Run this script from the project folder.")

    if args.command == "install":
        install_dependencies()
        print("Install complete.")
    elif args.command == "run":
        run_app()
    elif args.command == "build":
        build_executable()


if __name__ == "__main__":
    main()
