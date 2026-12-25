"""Where the evals keep things."""
from local_app.paths import CACHE, ROOT, RUNS

CASES = ROOT / "evals" / "cases"

__all__ = ["CACHE", "CASES", "RUNS"]
