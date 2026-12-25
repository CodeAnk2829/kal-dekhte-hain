import pytest


@pytest.fixture
def ledger(tmp_path):
    return tmp_path / "runs" / "spending.json"
