"""Single responsibility: functions and classes that probably do more than one job.

There is no exact test for "one responsibility", so this uses the usual size and
shape signals. A function or method is NON-SRP when ANY of these is over its limit:

- cyclomatic complexity (branches) > ``max_complexity``
- lines of code > ``max_lines`` (docstrings, comments and blank lines not counted,
  so documenting a function never makes it an offender)
- parameters (without ``self``/``cls``) > ``max_params``
- nesting depth of if/for/while/with/try > ``max_nesting``

A class is NON-SRP when it has more than ``max_methods`` methods or more than
``max_class_lines`` lines.

The optimized value is the COUNT of non-SRP units (lower is better). The page also
shows ``srp_score = 1 - non_srp / all_units``. The count is optimized, not the score,
because the score can be raised by adding many tiny functions without fixing any big
one; the count only drops when a real offender is split.

Limits are configurable under ``srp`` in the app config.
"""

from __future__ import annotations

import ast
from typing import Any

from .. import pyfiles
from .base import FileScore, MeasureContext, Measurement, Metric

DEFAULT_LIMITS = {
    "max_complexity": 10,
    "max_lines": 40,
    "max_params": 5,
    "max_nesting": 4,
    "max_methods": 20,
    "max_class_lines": 300,
}

_BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.Assert)
_NESTING = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)
_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _own_nodes(fn: ast.AST):
    """Nodes inside ``fn`` that belong to it, not to nested functions or classes."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (*_FUNCS, ast.ClassDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def complexity(fn: ast.AST) -> int:
    """McCabe-style complexity: 1 + decision points owned by ``fn``."""
    score = 1
    for node in _own_nodes(fn):
        if isinstance(node, _BRANCHES):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        elif hasattr(ast, "match_case") and isinstance(node, ast.match_case):
            score += 1
    return score


def nesting(fn: ast.AST) -> int:
    """Deepest chain of nested compound statements inside ``fn``."""

    def depth(node: ast.AST) -> int:
        best = 0
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (*_FUNCS, ast.ClassDef, ast.Lambda)):
                continue
            d = depth(child)
            if isinstance(child, _NESTING):
                d += 1
            best = max(best, d)
        return best

    return depth(fn)


def _docstring_lines(tree: ast.AST) -> set[int]:
    """Line numbers taken by every docstring in the module."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, *_FUNCS, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                if isinstance(first.value.value, str):
                    lines.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return lines


class _Source:
    """The module's lines, for counting CODE lines: documenting or commenting a
    function must never push it over the length limit."""

    def __init__(self, code: str, tree: ast.AST) -> None:
        self.lines = code.splitlines()
        self.doc = _docstring_lines(tree)

    def code_lines(self, node: ast.AST) -> int:
        start, end = node.lineno, getattr(node, "end_lineno", None) or node.lineno  # type: ignore[attr-defined]
        n = 0
        for i in range(start, end + 1):
            text = self.lines[i - 1].strip() if i - 1 < len(self.lines) else ""
            if text and not text.startswith("#") and i not in self.doc:
                n += 1
        return n


def _params(fn: ast.AST) -> int:
    a = fn.args  # type: ignore[attr-defined]
    names = [x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)]
    if names and names[0] in ("self", "cls"):
        names = names[1:]
    return len(names) + (1 if a.vararg else 0) + (1 if a.kwarg else 0)


def check_function(fn: ast.AST, limits: dict[str, int], src: _Source) -> list[str]:
    """Reasons ``fn`` is non-SRP; empty when it is within every limit."""
    why = []
    cc, ln, pr, ns = complexity(fn), src.code_lines(fn), _params(fn), nesting(fn)
    if cc > limits["max_complexity"]:
        why.append(f"complexity {cc} > {limits['max_complexity']}")
    if ln > limits["max_lines"]:
        why.append(f"{ln} lines > {limits['max_lines']}")
    if pr > limits["max_params"]:
        why.append(f"{pr} params > {limits['max_params']}")
    if ns > limits["max_nesting"]:
        why.append(f"nesting {ns} > {limits['max_nesting']}")
    return why


def check_class(cls: ast.ClassDef, limits: dict[str, int], src: _Source) -> list[str]:
    why = []
    methods = sum(1 for n in cls.body if isinstance(n, _FUNCS))
    ln = src.code_lines(cls)
    if methods > limits["max_methods"]:
        why.append(f"{methods} methods > {limits['max_methods']}")
    if ln > limits["max_class_lines"]:
        why.append(f"{ln} lines > {limits['max_class_lines']}")
    return why


def analyze_module(code: str, limits: dict[str, int]) -> tuple[list[str], int]:
    """``(offenders with reasons, number of units)`` for one module."""
    tree = ast.parse(code)
    src = _Source(code, tree)
    offenders: list[str] = []
    units = 0
    for node in ast.walk(tree):
        if isinstance(node, _FUNCS):
            units += 1
            why = check_function(node, limits, src)
            if why:
                offenders.append(f"{node.name}() line {node.lineno}: {', '.join(why)}")
        elif isinstance(node, ast.ClassDef):
            units += 1
            why = check_class(node, limits, src)
            if why:
                offenders.append(f"class {node.name} line {node.lineno}: {', '.join(why)}")
    return offenders, units


class NonSrp(Metric):
    id = "srp"
    label = "Non-SRP functions and classes"
    unit = "units"
    description = (
        "Functions and classes over a size or complexity limit, so likely doing more than "
        "one job. The page also shows srp_score = 1 - non_srp / all units."
    )
    floor = 0.5  # removing ONE offender (a change of 1) must count

    def _limits(self, config: dict[str, Any]) -> dict[str, int]:
        limits = dict(DEFAULT_LIMITS)
        for key, value in (config.get("srp") or {}).items():
            if key in limits and isinstance(value, int) and value > 0:
                limits[key] = value
        return limits

    def measure(self, ctx: MeasureContext) -> Measurement:
        limits = self._limits(ctx.config)
        files: list[FileScore] = []
        units = 0
        for p in pyfiles.source_files(ctx.root, ctx.source_dirs):
            try:
                offenders, n = analyze_module(pyfiles.read(p), limits)
            except (SyntaxError, ValueError):
                continue
            units += n
            files.append(
                FileScore(
                    path=pyfiles.rel(ctx.root, p),
                    value=float(len(offenders)),
                    detail=f"{len(offenders)} of {n} units over a limit",
                    items=offenders[:15],
                )
            )
        non_srp = sum(f.value for f in files)
        return Measurement(
            metric=self.id,
            value=non_srp,
            files=files,
            summary={
                "units": units,
                "non_srp": int(non_srp),
                "srp_score": round(1 - non_srp / units, 3) if units else 1.0,
                "limits": limits,
            },
        )

    def canary(self) -> tuple[str, str]:
        params = ", ".join(f"p{i}" for i in range(8))
        body = "".join(f"    x{i} = p{i % 8} + {i}\n" for i in range(45))
        code = (
            f"def canary_long({params}):\n{body}    return x0\n\n\n"
            f"def canary_wide({params}):\n    return p0\n"
        )
        return "_code_health_canary_srp.py", code  # two offenders

    def guidance(self, target: FileScore) -> str:
        names = "\n".join(f"  - {i}" for i in target.items)
        return (
            f"In `{target.path}` these functions or classes do too much:\n{names}\n"
            "Split each one so every function or class has one clear job: extract steps "
            "into small, well-named private helper functions (named with a leading _), and "
            "move unrelated methods out of an oversized class. A PUBLIC function with too many "
            "parameters keeps its exact signature (never fold named parameters into **kwargs); "
            "simplify its body instead. Keep every public name importable from where it is "
            "today, so callers and tests do not change. Keep the behaviour exactly the same."
        )
