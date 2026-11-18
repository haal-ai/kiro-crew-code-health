"""Test coverage: source lines the test suite never runs.

Measured with coverage.py in the TARGET's Python (the one that runs its tests), over
the configured source dirs. The value is the number of uncovered statements (lower is
better). It is a count, not a percentage, so adding a test for one file moves it by
that file's gain whatever the repo size.

To improve it the AI writes NEW test files only. It may not edit existing tests or
source code, so coverage cannot be raised by deleting code or weakening a test.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .. import pyfiles
from .base import FileScore, MeasureContext, Measurement, Metric


class Coverage(Metric):
    id = "coverage"
    label = "Uncovered lines"
    unit = "lines"
    description = "Statements in the source dirs that no test runs (coverage.py). Measuring runs the tests."
    floor = 2.0
    edits = "tests"
    slow = True

    def available(self, config: dict[str, Any]) -> tuple[bool, str]:
        python = config.get("python") or ""
        if not python:
            return False, "set the Python that runs the target's tests"
        try:
            r = subprocess.run([python, "-c", "import coverage"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"cannot run {python}: {exc}"
        if r.returncode != 0:
            return False, f'needs coverage in the test Python: {python} -m pip install "coverage==7.10.7"'
        return True, ""

    def measure(self, ctx: MeasureContext) -> Measurement:
        if ctx.run_tests_with_coverage is None:
            return Measurement(self.id, 0.0, [], ok=False, error="no test runner available")
        passed, report, tail = ctx.run_tests_with_coverage(ctx.root)
        if not passed or report is None:
            return Measurement(
                self.id,
                0.0,
                [],
                ok=False,
                error="tests failed or coverage could not report:\n" + tail[-1500:],
            )
        wanted = {pyfiles.rel(ctx.root, p) for p in pyfiles.source_files(ctx.root, ctx.source_dirs)}
        files: list[FileScore] = []
        statements = 0
        for name, data in (report.get("files") or {}).items():
            path = _repo_rel(ctx.root, name)
            if path not in wanted:
                continue
            missing = data.get("missing_lines") or []
            statements += int((data.get("summary") or {}).get("num_statements", 0))
            files.append(
                FileScore(
                    path=path,
                    value=float(len(missing)),
                    detail=f"{len(missing)} uncovered of {(data.get('summary') or {}).get('num_statements', 0)} statements",
                    items=[_ranges(missing)] if missing else [],
                )
            )
        # A source file coverage never saw at all (never imported) is fully uncovered.
        seen = {f.path for f in files}
        for path in sorted(wanted - seen):
            n = _statement_estimate(ctx.root / path)
            if n:
                statements += n
                files.append(FileScore(path=path, value=float(n), detail=f"never imported ({n} statements)"))
        uncovered = sum(f.value for f in files)
        return Measurement(
            metric=self.id,
            value=uncovered,
            files=files,
            summary={
                "statements": statements,
                "covered_ratio": round(1 - uncovered / statements, 3) if statements else 1.0,
            },
        )

    def canary(self) -> tuple[str, str]:
        body = "".join(f"    total = total + {i}\n" for i in range(10))
        return (
            "_code_health_canary_cov.py",
            f"def canary_uncovered():\n    total = 0\n{body}    return total\n",
        )

    def guidance(self, target: FileScore) -> str:
        lines = f" (uncovered lines: {target.items[0]})" if target.items else ""
        return (
            f"Write NEW tests that run the uncovered code of `{target.path}`{lines}. "
            "Read the module and the existing tests first. Put the tests in ONE new file "
            "named `test_<something>.py` inside the test directory given below. Test real "
            "behaviour with clear assertions (return values, raised errors, side effects); "
            "a test that only imports or calls without asserting does not count. Do not "
            "change any source file and do not edit existing tests."
        )


def _repo_rel(root: Path, name: str) -> str:
    p = Path(name)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    return p.as_posix()


def _ranges(lines: list[int]) -> str:
    """``[3, 4, 5, 9]`` -> ``"3-5, 9"`` (kept short for the prompt)."""
    out: list[str] = []
    start = prev = None
    for n in sorted(lines):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}-{prev}" if start != prev else f"{start}")
            start = prev = n
    if start is not None:
        out.append(f"{start}-{prev}" if start != prev else f"{start}")
    text = ", ".join(out)
    return text if len(text) <= 300 else text[:300] + "…"


def _statement_estimate(path: Path) -> int:
    import ast

    try:
        tree = ast.parse(pyfiles.read(path))
    except (SyntaxError, ValueError, OSError):
        return 0
    return sum(1 for n in ast.walk(tree) if isinstance(n, ast.stmt))
