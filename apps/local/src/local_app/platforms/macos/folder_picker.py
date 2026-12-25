"""The macOS folder picker."""
import subprocess
from pathlib import Path


def ask_for_folder() -> Path | None:
    """None if the user cancels."""
    answer = subprocess.run(
        ["osascript", "-e", "activate", "-e",
         'POSIX path of (choose folder with prompt "Pick the folder of screenshots to read")'],
        capture_output=True, text=True)
    return Path(answer.stdout.rstrip("\n")) if answer.returncode == 0 and answer.stdout.strip() else None
