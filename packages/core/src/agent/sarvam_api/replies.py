"""Reads what a model sent back, which can be anything."""
import json
import re

JOINERS = "\u200c\u200d"  # invisible, but part of how some Hindi words are written
LINK = re.compile(r"://|\bwww\.|\b[\w-]+\.[a-z]{2,}/\S", re.IGNORECASE)


def read_call(raw) -> tuple[str, str, dict | None]:
    """A tool call's ID, tool name and arguments, which are None if they can't be read."""
    raw = raw if isinstance(raw, dict) else {}
    function = raw.get("function") if isinstance(raw.get("function"), dict) else {}
    try:
        arguments = json.loads(function.get("arguments"))
    except (ValueError, TypeError):
        arguments = None
    return str(raw.get("id") or ""), str(function.get("name") or "unknown"), (
        arguments if isinstance(arguments, dict) else None)


def tidy(text: str, longest: int) -> str:
    """One line, without control or other invisible characters, except those that Hindi needs."""
    return " ".join("".join(c if c.isprintable() or c in JOINERS else " " for c in text).split())[:longest]
