import subprocess

import pytest

from local_app.platforms.macos import keychain as keys


@pytest.fixture
def keychain(monkeypatch):
    """Stands in for the macOS Keychain, so tests never read a real key."""
    stored = {}

    def run(command, **options):
        service = command[command.index("-s") + 1]
        if service in stored:
            return subprocess.CompletedProcess(command, 0, stored[service] + "\n", "")
        return subprocess.CompletedProcess(command, 44, "", "could not be found")

    monkeypatch.setattr(keys.subprocess, "run", run)
    return stored


@pytest.mark.parametrize("name", ["sarvam", "tavily"])
def test_reads_each_key_from_its_own_entry(keychain, name):
    keychain[f"kal-agent-{name}"] = f"fake-{name}"
    assert keys.get_key(name) == f"fake-{name}"


def test_missing_key_explains_how_to_add_it(keychain):
    with pytest.raises(keys.MissingKey) as error:
        keys.get_key("tavily")
    assert 'security add-generic-password -U -a "$USER" -s kal-agent-tavily -w' in str(error.value)


def test_empty_key_counts_as_missing(keychain):
    keychain["kal-agent-sarvam"] = ""
    with pytest.raises(keys.MissingKey):
        keys.get_key("sarvam")


def test_unknown_name_is_refused(keychain):
    keychain["kal-agent-other"] = "fake"
    with pytest.raises(ValueError):
        keys.get_key("other")
