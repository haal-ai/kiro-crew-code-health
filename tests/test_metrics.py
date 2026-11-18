from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from code_health import gates
from code_health.metrics import REGISTRY, MeasureContext
from code_health.metrics.docstrings import missing_docstrings
from code_health.metrics.srp import DEFAULT_LIMITS, analyze_module, complexity


def _ctx(root: Path, config: dict | None = None) -> MeasureContext:
    cfg = {
        "source_dirs": ["pkg"],
        "test_dirs": ["tests"],
        "python": sys.executable,
        "test_cmd": "python -m pytest -q -x -p no:cacheprovider tests",
        "env": {"PYTHONPATH": "."},
    }
    cfg.update(config or {})

    def run_cov(r: Path):
        res = gates.run_tests(r, cfg, with_coverage=True)
        return res.passed, res.coverage, res.tail

    return MeasureContext(root, cfg["source_dirs"], cfg["test_dirs"], cfg, run_cov)


def _filler(root: Path, n: int) -> None:
    for i in range(n):
        (root / "pkg" / f"mod_{i:03d}.py").write_text(
            f'"""Module number {i} for tests."""\n\n\ndef f_{i}(x: int) -> int:\n    """Return x plus a constant value."""\n    return x + {i}\n'
        )


@pytest.mark.parametrize("metric_id", ["ai-maintainability", "docstrings", "srp", "coverage"])
def test_every_canary_moves_its_metric_by_at_least_the_floor(sample_repo: Path, metric_id: str) -> None:
    metric = REGISTRY[metric_id]
    before = metric.measure(_ctx(sample_repo))
    assert before.ok, before.error
    name, content = metric.canary()
    (sample_repo / "pkg" / name).write_text(content)
    after = metric.measure(_ctx(sample_repo))
    assert after.ok, after.error
    assert after.value - before.value >= metric.floor


@pytest.mark.parametrize("metric_id", ["ai-maintainability", "docstrings", "srp"])
def test_the_same_change_moves_the_metric_equally_in_a_small_and_a_large_repo(
    sample_repo: Path, tmp_path: Path, metric_id: str
) -> None:
    """Sums, not averages: one file's change must not shrink as the repo grows."""
    metric = REGISTRY[metric_id]
    name, content = metric.canary()
    deltas = []
    for n in (0, 200):
        _filler(sample_repo, n)
        before = metric.measure(_ctx(sample_repo)).value
        (sample_repo / "pkg" / name).write_text(content)
        deltas.append(metric.measure(_ctx(sample_repo)).value - before)
        (sample_repo / "pkg" / name).unlink()
    assert deltas[0] == pytest.approx(deltas[1])


def test_maintainability_ranks_the_nested_file_first(sample_repo: Path) -> None:
    m = REGISTRY["ai-maintainability"].measure(_ctx(sample_repo))
    assert m.top(1)[0].path == "pkg/core.py"


def test_docstrings_need_real_words() -> None:
    missing, units = missing_docstrings(
        '"""Module docs are here."""\n\ndef a():\n    """x"""\n\ndef b():\n    """Does b things well."""\n\ndef _private():\n    pass\n'
    )
    assert units == 3 and missing == ["a()"]


def test_srp_flags_long_wide_and_nested_functions_and_reports_the_ratio(sample_repo: Path) -> None:
    code = "def ok(x):\n    return x\n\n\ndef wide(a, b, c, d, e, f):\n    return a\n"
    offenders, units = analyze_module(code, DEFAULT_LIMITS)
    assert units == 2 and len(offenders) == 1 and "6 params > 5" in offenders[0]
    m = REGISTRY["srp"].measure(_ctx(sample_repo, {"srp": {"max_nesting": 3}}))
    assert m.value == 1  # classify() nests 5 deep
    assert m.summary["srp_score"] == pytest.approx(1 - 1 / 2)


def test_documenting_a_function_never_makes_it_an_srp_offender() -> None:
    """Found on the first real run: a docstring pushed a 39-line function over the
    40-line limit, so the SRP guard rejected a pure documentation change."""
    body = "".join(f"    x{i} = {i}\n" for i in range(37))
    plain = f"def f():\n{body}    return x0\n"
    documented = (
        'def f():\n    """'
        + "Explain f.\n\n    "
        + "More words here.\n    " * 10
        + '"""\n'
        + body
        + "    return x0\n"
    )
    assert analyze_module(plain, DEFAULT_LIMITS)[0] == []
    assert analyze_module(documented, DEFAULT_LIMITS)[0] == []


def test_complexity_counts_branches_and_boolean_operators() -> None:
    fn = ast.parse(
        "def f(a, b):\n    if a and b:\n        return 1\n    for i in range(3):\n        pass\n    return 0\n"
    ).body[0]
    assert complexity(fn) == 4  # 1 + if + and + for


def test_coverage_works_when_the_repo_sets_parallel_true(sample_repo: Path) -> None:
    """Found on the real run: KiroCrew's setup.cfg sets [coverage:run] parallel = true,
    so data lands in suffixed files and must be combined before reporting."""
    (sample_repo / "setup.cfg").write_text("[coverage:run]\nparallel = true\n")
    (sample_repo / "pkg" / "extra.py").write_text("def unused():\n    return 1\n")
    m = REGISTRY["coverage"].measure(_ctx(sample_repo))
    assert m.ok, m.error
    assert m.value == 2


def test_coverage_counts_uncovered_statements(sample_repo: Path) -> None:
    m = REGISTRY["coverage"].measure(_ctx(sample_repo))
    assert m.ok, m.error
    assert m.value == 0  # the sample tests run every line
    (sample_repo / "pkg" / "extra.py").write_text("def unused():\n    return 1\n")
    m2 = REGISTRY["coverage"].measure(_ctx(sample_repo))
    assert m2.value == 2 and m2.top(1)[0].path == "pkg/extra.py"
