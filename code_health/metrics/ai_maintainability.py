"""AI maintainability: how much code an AI editor must hold in mind to change safely.

Per file: ``sloc * (100 - MI) / 100`` — "debt-lines" — where MI is radon's
Maintainability Index (Halstead volume + cyclomatic complexity + lines + comments),
computed with radon's formula but WITHOUT its [0, 100] clamp. The total is the sum.

- Uncapped, because radon reads 0 for every large, complex file, so the files that
  most need work could not be told apart and improving them showed no gain.
- Weighted by lines, so splitting an oversized module scores as progress (each piece
  has a higher MI), which is the right direction for an AI with a limited context.
"""

from __future__ import annotations

import math
from typing import Any

from .. import pyfiles
from .base import FileScore, MeasureContext, Measurement, Metric

#: A deliberately bad function: deep nesting, many branches, no types. Added as its
#: own file, so its effect is the same on every repository (about 8.7 debt-lines).
_CANARY = """
def _canary_ugly(a, b, c, d, e):
    if a:
        if b:
            if c:
                if d:
                    if e:
                        for i in range(a):
                            for j in range(b):
                                while c > 0:
                                    if i % 2 == 0:
                                        if j % 3 == 0:
                                            c -= 1
                                        elif j % 5 == 0:
                                            c -= 2
                                        else:
                                            c -= 3
                                    else:
                                        c -= 1
    return a + b + c + d + e
"""


def mi_uncapped(code: str) -> float:
    """radon's MI for one file without the clamp. An empty file scores 100, as in radon."""
    from radon.metrics import mi_parameters

    volume, complexity, lloc, comments = mi_parameters(code, count_multi=True)
    if volume <= 0 or lloc <= 0:
        return 100.0
    nn_mi = (
        171
        - 5.2 * math.log(volume)
        - 0.23 * complexity
        - 16.2 * math.log(lloc)
        + 50 * math.sin(math.sqrt(2.46 * math.radians(comments)))
    )
    return nn_mi * 100 / 171.0


def debt_lines(mi: float, lines: float) -> float:
    """Lines weighted by how far MI is below 100. Never negative."""
    return lines * max(0.0, 100.0 - mi) / 100.0


class AiMaintainability(Metric):
    id = "ai-maintainability"
    label = "AI maintainability debt"
    unit = "debt-lines"
    description = (
        "Lines of code weighted by how hard they are to maintain (radon MI, uncapped). "
        "Lower means smaller, simpler, less branchy modules."
    )
    floor = 2.0

    def available(self, config: dict[str, Any]) -> tuple[bool, str]:
        try:
            import radon  # noqa: F401
        except ImportError:
            return False, 'needs radon in the gateway Python: pip install "radon==6.0.1"'
        return True, ""

    def measure(self, ctx: MeasureContext) -> Measurement:
        from radon.complexity import cc_visit
        from radon.raw import analyze

        files: list[FileScore] = []
        mis: list[float] = []
        for p in pyfiles.source_files(ctx.root, ctx.source_dirs):
            code = pyfiles.read(p)
            try:
                mi = mi_uncapped(code)
                lines = float(analyze(code).sloc)
                blocks = sorted(cc_visit(code), key=lambda b: -b.complexity)
            except (SyntaxError, ValueError):
                continue  # the compile gate, not the metric, rejects broken files
            mis.append(mi)
            worst = [f"{b.name} (complexity {b.complexity})" for b in blocks[:3] if b.complexity > 5]
            files.append(
                FileScore(
                    path=pyfiles.rel(ctx.root, p),
                    value=debt_lines(mi, lines),
                    detail=f"MI {mi:.0f}, {lines:.0f} lines",
                    items=worst,
                )
            )
        return Measurement(
            metric=self.id,
            value=sum(f.value for f in files),
            files=files,
            summary={"files": len(files), "mean_mi": round(sum(mis) / len(mis), 1) if mis else 100.0},
        )

    def canary(self) -> tuple[str, str]:
        return "_code_health_canary_mi.py", _CANARY

    def guidance(self, target: FileScore) -> str:
        worst = "\n".join(f"  - {i}" for i in target.items) or "  - (no single hot spot)"
        return (
            f"Make `{target.path}` easier for an AI agent to maintain. It scores "
            f"{target.value:.0f} debt-lines ({target.detail}). Most complex parts:\n{worst}\n"
            "Good changes: split long or deeply nested functions into small named helpers, "
            "replace nested if/else chains with early returns or lookup tables, remove "
            "duplicated code, add type hints, and if the module is very long, move a "
            "coherent group of functions into a new module next to it and update the imports. "
            "Keep the behaviour exactly the same and keep every public name importable "
            "from where it is today."
        )
