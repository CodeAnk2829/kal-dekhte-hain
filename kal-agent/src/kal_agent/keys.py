"""Reads API keys from the macOS Keychain. Keys are never logged or saved."""
import subprocess
from typing import Literal, get_args

KeyName = Literal["sarvam", "tavily"]


class MissingKey(Exception):
    pass


def get_key(name: KeyName) -> str:
    if name not in get_args(KeyName):
        raise ValueError(f"Unknown key name: {name}")
    service = f"kal-agent-{name}"
    found = subprocess.run(
        ["security", "find-generic-password", "-s", service, "-w"],
        capture_output=True, text=True)
    key = found.stdout.strip()
    if found.returncode != 0 or not key:
        raise MissingKey(
            f"No {name} key found. Run this in Terminal, then paste the key when asked:\n"
            f'  security add-generic-password -U -a "$USER" -s {service} -w')
    return key
