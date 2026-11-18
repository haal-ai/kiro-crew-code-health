from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NESTED = '''"""Core helpers for the sample package."""


def classify(a, b, c, d):
    """Classify four numbers into a single score value."""
    if a > 0:
        if b > 0:
            if c > 0:
                if d > 0:
                    for i in range(3):
                        if i % 2:
                            a += 1
                        else:
                            b += 1
    return a + b + c + d


def double(x):
    """Return the given number multiplied by two."""
    return x * 2
'''

TEST = """from pkg.core import classify, double


def test_classify():
    assert classify(1, 1, 1, 1) == 7
    assert classify(0, 1, 1, 1) == 3


def test_double():
    assert double(2) == 4
"""


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture(autouse=True)
def _isolated_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODE_HEALTH_DATA_DIR", str(tmp_path / "data"))
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t.invalid",
    }.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "pkg" / "__init__.py").write_text('"""Sample package used by the tests."""\n')
    (repo / "pkg" / "core.py").write_text(NESTED)
    (repo / "tests" / "test_core.py").write_text(TEST)
    git("init", "-q", "-b", "main", cwd=repo)
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "seed", cwd=repo)
    return repo


@pytest.fixture
def sample_config(sample_repo: Path) -> dict:
    return {
        "repo": str(sample_repo),
        "source_dirs": ["pkg"],
        "test_dirs": ["tests"],
        "test_cmd": "python -m pytest -q -x -p no:cacheprovider tests",
        "python": sys.executable,
        "env": {"PYTHONPATH": "."},
        "metrics": ["ai-maintainability", "docstrings", "srp"],
        "agent": "code-health-editor",
        "editor_timeout_s": 60,
        "test_timeout_s": 120,
        "srp": {"max_nesting": 3},
    }
