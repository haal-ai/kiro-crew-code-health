"""Which files a metric reads, and how it reads them.

Every metric walks the same set of files, so they all agree on what "the source"
is: the ``.py`` files under the configured source dirs, minus tests and the usual
generated or vendored trees.
"""

from __future__ import annotations

from pathlib import Path

#: Directory names never read: generated, vendored or tool-owned trees.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)


def is_test_path(rel: str) -> bool:
    """True for a test module, a conftest, or any file under a ``test``/``tests`` dir."""
    parts = rel.replace("\\", "/").split("/")
    name = parts[-1]
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return True
    return any(p in ("test", "tests") for p in parts[:-1])


def rel(root: Path, path: Path) -> str:
    """``path`` relative to ``root``, POSIX-style (the form used in reports and prompts)."""
    return path.relative_to(root).as_posix()


def source_files(root: Path, source_dirs: list[str]) -> list[Path]:
    """Every non-test ``.py`` file under ``source_dirs`` (relative to ``root``), sorted."""
    out: list[Path] = []
    seen: set[str] = set()
    for d in source_dirs or ["."]:
        base = (root / d).resolve()
        if not base.is_dir() or not _inside(root.resolve(), base):
            continue
        for p in sorted(base.rglob("*.py")):
            r = p.relative_to(root.resolve()).as_posix()
            if r in seen or is_test_path(r):
                continue
            if any(part in SKIP_DIRS for part in Path(r).parts):
                continue
            seen.add(r)
            out.append(root / r)
    return out


def read(path: Path) -> str:
    """Source text, decoded the same way on every platform."""
    return path.read_text(encoding="utf-8", errors="replace")


def sloc(code: str) -> int:
    """Non-blank, non-comment lines: the size measure the balloon guard uses."""
    return sum(1 for line in code.splitlines() if line.strip() and not line.strip().startswith("#"))


def _inside(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
