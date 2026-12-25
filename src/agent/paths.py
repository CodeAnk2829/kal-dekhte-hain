"""Where the project keeps its records. Git ignores both folders."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs"  # spending and added items; the evals share the same spending record
CACHE = ROOT / ".cache"
