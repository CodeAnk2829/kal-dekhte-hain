import subprocess
from pathlib import Path

import pytest

from local_app.platforms.macos import folder_picker


@pytest.mark.parametrize("code, printed, folder", [
    (0, "/Users/me/My shots/\n", Path("/Users/me/My shots")),
    (1, "", None),  # cancelled
])
def test_the_picked_folder_or_none(monkeypatch, code, printed, folder):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code, printed, ""))
    assert folder_picker.ask_for_folder() == folder


def test_the_slow_activate_command_is_not_used():
    assert "activate" not in [line.strip() for line in folder_picker.SCRIPT.splitlines()]
