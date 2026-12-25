import pytest


@pytest.fixture
def journal(tmp_path):
    return tmp_path / "run" / "added.json"
