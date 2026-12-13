"""The documented dependency direction, enforced by a test.

See docs/architecture.md: domain is pure, adapters do not know about services,
and services never reach up into the app or the UI. Without this check a lazy
import added under time pressure silently re-inverts a layer.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "youmudow"

FORBIDDEN = {
    "domain": {"adapters", "services", "app", "ui", "cli", "server"},
    "adapters": {"services", "app", "ui", "cli", "server"},
    "services": {"app", "ui", "cli", "server"},
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def test_layers_only_depend_downwards():
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        layer = path.relative_to(SRC).parts[0]
        forbidden = FORBIDDEN.get(layer)
        if not forbidden:
            continue
        for module in sorted(_imports(path)):
            parts = module.split(".")
            if len(parts) >= 2 and parts[0] == "youmudow" and parts[1] in forbidden:
                violations.append(f"{path.relative_to(SRC)} imports {module}")

    assert violations == []
