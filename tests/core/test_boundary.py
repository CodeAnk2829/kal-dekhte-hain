"""The agent must work in any app, so it can't depend on one app, a web framework or one operating system."""
import ast
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "packages/core/src/agent"
ALLOWED = {"agent", "httpx", "PIL", "pillow_heif"}


def imported(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (name.name.split(".")[0] for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


def test_the_agent_uses_nothing_from_the_apps():
    files = list(CORE.rglob("*.py"))
    assert len(files) > 10
    outside = {f"{path.relative_to(CORE)}: {name}" for path in files for name in imported(path)
               if name not in ALLOWED | sys.stdlib_module_names}
    assert outside == set()
