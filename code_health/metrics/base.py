"""The metric contract.

A metric is one Python class. To add a new one: write a subclass of :class:`Metric`
in this package and add it to ``REGISTRY`` in ``metrics/__init__.py``. Nothing else
in the app needs to change — the loop, the gates and the page work from this
contract alone.

Every metric is MINIMIZED (lower is better) and is a SUM of per-file contributions.
Both rules are deliberate:

- one direction means the loop has a single "improved" test;
- a sum (not an average) means one improved file moves the total by its own change,
  whatever the size of the repository. An average divides that change by the number
  of files, so on a real repo every single-file win looks like noise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


@dataclass
class FileScore:
    """One file's contribution to a metric."""

    path: str  # repo-relative POSIX path
    value: float  # this file's share of the total
    detail: str = ""  # short note for people: why the file scores this
    items: list[str] = field(default_factory=list)  # named offenders, for the AI prompt


@dataclass
class Measurement:
    """A metric measured over the whole source scope."""

    metric: str
    value: float
    files: list[FileScore]
    summary: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    error: str = ""

    def top(self, n: int = 5, exclude: set[str] | None = None) -> list[FileScore]:
        """The ``n`` files that contribute most, worst first, skipping ``exclude``."""
        skip = exclude or set()
        ranked = [f for f in self.files if f.value > 0 and f.path not in skip]
        ranked.sort(key=lambda f: (-f.value, f.path))
        return ranked[:n]

    def to_dict(self, top: int = 10) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "value": self.value,
            "ok": self.ok,
            "error": self.error,
            "summary": self.summary,
            "top": [vars(f) for f in self.top(top)],
            "files": len(self.files),
        }


@dataclass
class MeasureContext:
    """Everything a metric may read. ``root`` is the tree being measured."""

    root: Path
    source_dirs: list[str]
    test_dirs: list[str]
    config: dict[str, Any]
    #: Runs the target's test suite under coverage in ``root``; only the coverage
    #: metric uses it. Returns ``(passed, coverage_json_or_None, output_tail)``.
    run_tests_with_coverage: Callable[[Path], tuple[bool, dict | None, str]] | None = None


class Metric:
    """Base class. Subclasses set the attributes and implement the four methods."""

    id: str = ""
    label: str = ""
    unit: str = ""
    description: str = ""
    #: The smallest change that counts. A candidate must lower the metric by MORE
    #: than this to be kept, and may raise a guard metric by at most this much.
    floor: float = 1.0
    #: What the AI may edit to improve this metric: "source" or "tests".
    edits: str = "source"
    #: True when measuring runs the test suite (slow); the page warns about it.
    slow: bool = False

    def available(self, config: dict[str, Any]) -> tuple[bool, str]:
        """``(True, "")`` when the metric can run here, else ``(False, reason)``."""
        return True, ""

    def measure(self, ctx: MeasureContext) -> Measurement:
        raise NotImplementedError

    def canary(self) -> tuple[str, str]:
        """``(file_name, content)`` of a NEW source file that makes this metric
        clearly worse (by at least twice the floor). Calibration adds it to a copy,
        measures, and refuses to run if the metric does not see it."""
        raise NotImplementedError

    def guidance(self, target: FileScore) -> str:
        """The instruction given to the AI for one target file."""
        raise NotImplementedError
