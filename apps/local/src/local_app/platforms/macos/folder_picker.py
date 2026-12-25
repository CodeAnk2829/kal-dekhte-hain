"""The macOS folder picker."""
import subprocess
from pathlib import Path

# AppleScript's own "activate" also brings the window to the front, but takes 2 seconds here.
SCRIPT = """
use framework "AppKit"
use scripting additions
current application's NSApplication's sharedApplication()'s setActivationPolicy:1
current application's NSApp's activateIgnoringOtherApps:true
POSIX path of (choose folder with prompt "Pick the folder of screenshots to read")
"""


def ask_for_folder() -> Path | None:
    """None if the user cancels."""
    answer = subprocess.run(["osascript", "-e", SCRIPT], capture_output=True, text=True)
    return Path(answer.stdout.rstrip("\n")) if answer.returncode == 0 and answer.stdout.strip() else None
