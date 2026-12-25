"""Where the evals keep things."""
from pathlib import Path

ROOT = Path(__file__).parent.parent
CASES = ROOT / "evals" / "cases"
RUNS = ROOT / "runs"  # never committed: results describe your screenshots
CACHE = ROOT / ".cache"
