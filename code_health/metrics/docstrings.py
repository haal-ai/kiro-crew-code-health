"""Docstring presence: public modules, classes and functions without a real docstring.

Counted: each module, each public class, each public module-level function and each
public method. "Public" means the name does not start with ``_`` (dunder methods such
as ``__init__`` are not counted). A docstring counts only when it has at least
``MIN_WORDS`` words, so a one-word placeholder does not pay the debt.
"""

from __future__ import annotations

import ast

from .. import pyfiles
from .base import FileScore, MeasureContext, Measurement, Metric

MIN_WORDS = 3


def _documented(node: ast.AST) -> bool:
    doc = ast.get_docstring(node)  # type: ignore[arg-type]
    return bool(doc) and len(doc.split()) >= MIN_WORDS


def missing_docstrings(code: str) -> tuple[list[str], int]:
    """``(names missing a docstring, number of documentable units)`` for one module."""
    tree = ast.parse(code)
    missing: list[str] = []
    units = 0
    if tree.body:
        units += 1
        if not _documented(tree):
            missing.append("(module docstring)")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            units += 1
            if not _documented(node):
                missing.append(f"{node.name}()")
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            units += 1
            if not _documented(node):
                missing.append(f"class {node.name}")
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.name.startswith(
                    "_"
                ):
                    units += 1
                    if not _documented(item):
                        missing.append(f"{node.name}.{item.name}()")
    return missing, units


class Docstrings(Metric):
    id = "docstrings"
    label = "Missing docstrings"
    unit = "missing"
    description = (
        "Public modules, classes, functions and methods without a docstring of at least "
        f"{MIN_WORDS} words."
    )
    floor = 1.0

    def measure(self, ctx: MeasureContext) -> Measurement:
        files: list[FileScore] = []
        units = 0
        for p in pyfiles.source_files(ctx.root, ctx.source_dirs):
            try:
                missing, n = missing_docstrings(pyfiles.read(p))
            except (SyntaxError, ValueError):
                continue
            units += n
            files.append(
                FileScore(
                    path=pyfiles.rel(ctx.root, p),
                    value=float(len(missing)),
                    detail=f"{len(missing)} of {n} public items undocumented",
                    items=missing[:20],
                )
            )
        total = sum(f.value for f in files)
        coverage = 1.0 - (total / units) if units else 1.0
        return Measurement(
            metric=self.id,
            value=total,
            files=files,
            summary={"units": units, "documented_ratio": round(coverage, 3)},
        )

    def canary(self) -> tuple[str, str]:
        code = (
            "def canary_one(x):\n    return x + 1\n\n\n"
            "def canary_two(x):\n    return x * 2\n\n\n"
            "class CanaryThing:\n    def run(self):\n        return 3\n"
        )
        return "_code_health_canary_doc.py", code  # module + 2 functions + class + method = 5

    def guidance(self, target: FileScore) -> str:
        names = "\n".join(f"  - {i}" for i in target.items)
        return (
            f"Add docstrings to these public items in `{target.path}`:\n{names}\n"
            "Read the code first. Each docstring says in plain words what the item does, "
            "what its arguments mean and what it returns or raises. Do not repeat the name, "
            "do not invent behaviour, and do not change any code — only add docstrings."
        )
