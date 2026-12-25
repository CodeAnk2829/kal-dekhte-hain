"""The spending record and the undo records must stay where past runs left them."""
from pathlib import Path

from local_app.paths import CACHE, ROOT, RUNS

PROJECT = Path(__file__).resolve().parents[2]


def test_records_stay_at_the_top_of_the_project():
    assert (PROJECT / "uv.lock").is_file()
    assert ROOT == PROJECT and RUNS == PROJECT / "runs" and CACHE == PROJECT / ".cache"
