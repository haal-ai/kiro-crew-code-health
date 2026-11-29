from __future__ import annotations

from pathlib import Path

import pytest

from code_health import gates, store
from code_health.editor import EditorResult
from code_health.loop import Engine

from .conftest import git

FLAT = '''"""Core helpers for the sample package."""


def classify(a, b, c, d):
    """Classify four numbers into a single score value."""
    if not (a > 0 and b > 0 and c > 0 and d > 0):
        return a + b + c + d
    return a + b + c + d + 3
'''


class FakeEditor:
    """Stands in for kiro-cli: applies a scripted edit per call."""

    def __init__(self, *edits):
        self.edits = list(edits)
        self.prompts: list[str] = []

    def __call__(self, worktree: Path, prompt: str, **kw) -> EditorResult:
        self.prompts.append(prompt)
        edit = self.edits.pop(0) if self.edits else None
        if edit:
            edit(worktree)
        return EditorResult(True, 0, 0.1, "changed things")


def _run(config, metric, cycles, editor):
    eng = Engine(editor=editor)
    eng.start_run(config, metric, cycles)
    eng.wait(120)
    return eng.status()["job"]


def _flatten_keep_double(wt: Path) -> None:
    (wt / "pkg" / "core.py").write_text(
        FLAT + '\n\ndef double(x):\n    """Return the given number multiplied by two."""\n    return x * 2\n'
    )


def test_a_real_improvement_is_committed_on_the_run_branch_only(sample_config, sample_repo: Path) -> None:
    head_before = git("rev-parse", "HEAD", cwd=sample_repo).strip()
    job = _run(sample_config, "srp", 1, FakeEditor(_flatten_keep_double))
    assert job["status"] == "done", job["error"]
    assert job["calibration"]["passed"]
    [res] = job["results"]
    assert res["outcome"] == "kept", res["reason"]
    assert res["delta"] == -1
    # the user's checkout is untouched; the commit is on the run branch
    assert git("rev-parse", "HEAD", cwd=sample_repo).strip() == head_before
    assert git("status", "--porcelain", cwd=sample_repo) == ""
    log = git("log", "--format=%s", f"{head_before}..{job['branch']}", cwd=sample_repo)
    assert log.startswith("code-health(srp): pkg/core.py -1.0 units")
    assert len(git("worktree", "list", cwd=sample_repo).strip().splitlines()) == 1
    saved = store.load_job(job["id"])
    assert saved and "def classify" in saved["results"][0]["diff"]


def test_a_change_that_breaks_the_tests_is_rejected_and_the_branch_removed(
    sample_config, sample_repo: Path
) -> None:
    def break_it(wt: Path) -> None:
        (wt / "pkg" / "core.py").write_text(
            FLAT.replace("+ 3", "+ 4")
            + '\n\ndef double(x):\n    """Return the given number multiplied by two."""\n    return x * 2\n'
        )

    job = _run(sample_config, "srp", 1, FakeEditor(break_it))
    [res] = job["results"]
    assert res["outcome"] == "rejected" and res["reason"].startswith("tests fail")
    assert job["branch"] is None
    assert "code-health/" not in git("branch", cwd=sample_repo)


@pytest.mark.parametrize(
    "edit, reason",
    [
        (None, "the AI made no change"),
        (
            lambda wt: (wt / "tests" / "test_core.py").write_text("def test_x():\n    pass\n"),
            "changed files it may not touch",
        ),
        (lambda wt: (wt / "pkg" / "core.py").write_text("def broken(:\n"), "does not compile"),
        (
            lambda wt: (wt / "pkg" / "core.py").write_text(
                (wt / "pkg" / "core.py").read_text() + "\n# a comment\n"
            ),
            "not enough improvement",
        ),
    ],
)
def test_rejections_name_their_reason(sample_config, edit, reason) -> None:
    job = _run(sample_config, "srp", 1, FakeEditor(edit))
    assert job["results"][0]["reason"].startswith(reason), job["results"][0]["reason"]


def test_a_guard_metric_that_gets_worse_rejects_the_change(sample_config) -> None:
    def flatten_but_drop_docs(wt: Path) -> None:
        _flatten_keep_double(wt)
        p = wt / "pkg" / "core.py"
        p.write_text(
            p.read_text()
            .replace('    """Return the given number multiplied by two."""\n', "")
            .replace('    """Classify four numbers into a single score value."""\n', "")
        )

    job = _run(sample_config, "srp", 1, FakeEditor(flatten_but_drop_docs))
    res = job["results"][0]
    assert res["outcome"] == "rejected" and "got worse" in res["reason"]
    assert res["guards"]["docstrings"] == 2


def test_a_retry_sees_the_reason_and_can_fix_the_change(sample_config) -> None:
    def break_it(wt: Path) -> None:
        _flatten_keep_double(wt)
        p = wt / "pkg" / "core.py"
        p.write_text(p.read_text().replace("+ 3", "+ 4"))

    editor = FakeEditor(break_it, _flatten_keep_double)
    job = _run(dict(sample_config, attempts=2), "srp", 1, editor)
    res = job["results"][0]
    assert res["outcome"] == "kept" and res["attempts"] == 2, res["reason"]
    assert "PREVIOUS ATTEMPT" in editor.prompts[1] and "tests fail after the change" in editor.prompts[1]


def test_tests_failing_before_any_change_stop_the_run(sample_config, sample_repo: Path) -> None:
    (sample_repo / "tests" / "test_core.py").write_text("def test_fail():\n    assert False\n")
    git("commit", "-q", "-am", "break", cwd=sample_repo)
    job = _run(sample_config, "srp", 1, FakeEditor())
    assert job["status"] == "error" and "already fail" in job["error"]


def test_the_coverage_metric_only_accepts_new_test_files(sample_config, sample_repo: Path) -> None:
    (sample_repo / "pkg" / "extra.py").write_text(
        '"""Extra helpers."""\n\n\ndef triple(x):\n    """Return x times three, as a number."""\n    return x * 3\n'
    )
    git("add", "-A", cwd=sample_repo)
    git("commit", "-q", "-m", "extra", cwd=sample_repo)
    cfg = dict(sample_config, metrics=["coverage", "docstrings"])

    def add_test(wt: Path) -> None:
        (wt / "tests" / "test_extra.py").write_text(
            "from pkg.extra import triple\n\n\ndef test_triple():\n    assert triple(2) == 6\n"
        )

    job = _run(cfg, "coverage", 1, FakeEditor(add_test))
    res = job["results"][0]
    assert res["outcome"] == "kept", res["reason"]
    assert res["file"] == "pkg/extra.py" and res["delta"] == -2


def test_allowed_changes_rules() -> None:
    src = dict(edits="source", source_dirs=["pkg"], test_dirs=["tests"])
    assert gates.allowed_changes([(" M", "pkg/a.py"), ("??", "pkg/new.py")], **src) == (True, [])
    assert gates.allowed_changes([(" M", "setup.cfg")], **src)[0] is False
    assert gates.allowed_changes([(" D", "pkg/a.py")], **src)[0] is False
    tst = dict(edits="tests", source_dirs=["pkg"], test_dirs=["tests"])
    assert gates.allowed_changes([("??", "tests/test_new.py")], **tst) == (True, [])
    assert gates.allowed_changes([(" M", "tests/test_core.py")], **tst)[0] is False


def test_public_api_breaks_catch_parameters_hidden_in_kwargs() -> None:
    """Seen on the first real SRP run: named, typed parameters were folded into
    ``**kwargs`` to get under the parameter limit."""
    before = "class R:\n    def counter(self, name, value=1, unit='1', attrs=None, app_id=None, description=''):\n        pass\n"
    after = "class R:\n    def counter(self, name, value=1, **kwargs):\n        pass\n"
    [msg] = gates.public_api_breaks(before, after)
    assert "R.counter() lost parameter(s) unit, attrs, app_id, description" == msg


def test_public_api_allows_moving_a_function_and_importing_it_back() -> None:
    before = "def helper(x):\n    return x\n\n\ndef main(a, b):\n    return helper(a) + b\n"
    after = "from .helpers import helper\n\n\ndef main(a, b, c=0):\n    return helper(a) + b + c\n"
    assert gates.public_api_breaks(before, after) == []
    assert gates.public_api_breaks(before, "def main(a, b):\n    return a + b\n") == ["helper is gone"]


def test_guard_allowance_is_the_floor_or_a_share_of_the_start_value() -> None:
    from code_health.loop import guard_allowance

    assert guard_allowance(2.0, 1143.0, 1.0) == pytest.approx(11.43)  # big codebase: 1%
    assert guard_allowance(1.0, 3.0, 1.0) == 1.0  # small value: the floor
    assert guard_allowance(2.0, 1143.0, 0.0) == 2.0  # 0% = floor only


def test_config_validation_rejects_bad_values() -> None:
    clean, errors = store.validate_patch(
        {"repo": "relative/path", "source_dirs": ["../up"], "editor_timeout_s": 5, "nope": 1}
    )
    assert len(errors) == 4 and clean == {}


def test_only_one_job_at_a_time(sample_config) -> None:
    import threading

    gate = threading.Event()

    def slow(wt: Path, prompt: str, **kw):
        gate.wait(10)
        return EditorResult(True, 0, 0.1, "")

    eng = Engine(editor=slow)
    eng.start_run(sample_config, "srp", 1)
    with pytest.raises(RuntimeError, match="already running"):
        eng.start_measure(sample_config)
    eng.stop()
    gate.set()
    eng.wait(60)
    assert eng.status()["job"]["status"] == "stopped"


def test_measure_job_reports_every_metric(sample_config) -> None:
    eng = Engine(editor=FakeEditor())
    eng.start_measure(sample_config)
    eng.wait(120)
    job = eng.status()["job"]
    assert job["status"] == "done", job["error"]
    assert set(job["baseline"]) == {"ai-maintainability", "docstrings", "srp"}
    assert job["baseline"]["srp"]["value"] == 1


def _add_wide_modules(repo: Path, n: int) -> None:
    for i in range(n):
        (repo / "pkg" / f"wide_{i}.py").write_text(
            f'"""Wide helper number {i}."""\n\n\ndef wide_{i}(a, b, c, d, e, f):\n'
            '    """Add six numbers into one total."""\n    return a + b + c + d + e + f\n'
        )
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "wide helpers", cwd=repo)


def test_a_run_stops_early_after_too_many_rejections_in_a_row(sample_config, sample_repo: Path) -> None:
    _add_wide_modules(sample_repo, 4)
    job = _run(dict(sample_config, max_rejected_in_a_row=2), "srp", 5, FakeEditor())
    assert job["status"] == "done", job["error"]
    assert job["kept"] == 0
    assert 0 < len(job["results"]) < 5
    assert all(r["reason"] == "the AI made no change" for r in job["results"])
    assert any("in a row were rejected" in a["msg"] for a in job["activity"])


def test_zero_rejections_in_a_row_never_stops_a_run_early(sample_config, sample_repo: Path) -> None:
    _add_wide_modules(sample_repo, 4)
    job = _run(dict(sample_config, max_rejected_in_a_row=0), "srp", 5, FakeEditor())
    assert len(job["results"]) == 5
    assert not any("in a row" in a["msg"] for a in job["activity"])


def test_a_kept_cycle_resets_the_rejection_count(sample_config, sample_repo: Path) -> None:
    _add_wide_modules(sample_repo, 4)
    job = _run(dict(sample_config, max_rejected_in_a_row=5), "srp", 3, FakeEditor(None, _flatten_keep_double))
    assert [r["outcome"] for r in job["results"]] == ["rejected", "kept", "rejected"]


def test_max_rejected_in_a_row_setting() -> None:
    from code_health.loop import max_rejected_in_a_row

    assert max_rejected_in_a_row({}) == 3
    assert max_rejected_in_a_row({"max_rejected_in_a_row": 0}) == 0
    assert store.validate_patch({"max_rejected_in_a_row": 4}) == ({"max_rejected_in_a_row": 4}, [])
    for bad in (-1, 51, "3", True):
        assert store.validate_patch({"max_rejected_in_a_row": bad})[1]
