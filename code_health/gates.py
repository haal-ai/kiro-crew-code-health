"""The checks every AI change must pass before it is measured.

1. ``allowed_changes`` — the change only touches what the metric allows: source
   files for a source metric, NEW test files for the coverage metric.
2. ``compile_errors`` — every changed Python file still compiles.
3. ``sloc_grew_too_much`` — the source did not balloon (a reward-hack guard: many
   tiny files or functions can game a size-based score).
4. ``run_tests`` — the target's own test suite still passes.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import pyfiles

try:  # the gateway's redactor, when running inside Kiro Crew
    from kiro_crew.platform.context import redact_via_context as _redact
except Exception:  # pragma: no cover - outside the gateway

    def _redact(text: str) -> str:  # type: ignore[misc]
        return text


def redact_tail(text: str, limit: int = 4000) -> str:
    """Redact the WHOLE text first, then cut: cutting first can split a secret."""
    return _redact(text or "")[-limit:]


def _under(path: str, dirs: list[str]) -> bool:
    for d in dirs:
        d = d.strip("/").rstrip("/")
        if d in ("", "."):
            return True
        if path == d or path.startswith(d + "/"):
            return True
    return False


def allowed_changes(
    changes: list[tuple[str, str]], *, edits: str, source_dirs: list[str], test_dirs: list[str]
) -> tuple[bool, list[str]]:
    """``(ok, offending paths)`` for the git status entries of one AI change."""
    bad: list[str] = []
    for code, path in changes:
        if path.startswith("/") or ".." in Path(path).parts or path.startswith(".git"):
            bad.append(path)
            continue
        if edits == "tests":
            new = code.strip() == "??" or "A" in code
            name = path.rsplit("/", 1)[-1]
            if not (new and name.startswith("test_") and name.endswith(".py") and _under(path, test_dirs)):
                bad.append(path)
        else:
            if not path.endswith(".py") or pyfiles.is_test_path(path) or not _under(path, source_dirs):
                bad.append(path)
            elif "D" in code:
                bad.append(path)  # deleting a source file is never a maintainability fix
    return (not bad), bad


def failure_summary(tail: str, limit: int = 800) -> str:
    """The lines that say WHAT failed (pytest's summary), not the warnings around them."""
    keep = [
        line
        for line in (tail or "").splitlines()
        if line.startswith(("FAILED", "ERROR", "E   ", "SyntaxError", "ImportError", "ModuleNotFoundError"))
        or (" passed" in line or " failed" in line or " error" in line)
        and line.strip().startswith(("=", "1", "2", "3", "4", "5", "6", "7", "8", "9"))
    ]
    text = "\n".join(keep[-12:]) if keep else (tail or "")[-limit:]
    return text[-limit:]


def _public_api(code: str) -> dict[str, list[str]] | None:
    """``{qualified public name: its named parameters}`` for one module, plus every
    name the module imports (``None`` params), so a function moved to another module
    and imported back still counts as present. ``None`` when the code does not parse."""
    import ast

    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None

    def params(fn: ast.AST) -> list[str]:
        a = fn.args  # type: ignore[attr-defined]
        return [x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)]

    api: dict[str, list[str] | None] = {}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                api[(alias.asname or alias.name).split(".")[0]] = None
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            api[node.name] = params(node)
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            api[node.name] = []
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not item.name.startswith("_") or item.name == "__init__"
                ):
                    api[f"{node.name}.{item.name}"] = params(item)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name) and not t.id.startswith("_"):
                    api[t.id] = None
    return api  # type: ignore[return-value]


def public_api_breaks(before: str, after: str) -> list[str]:
    """What a change broke in a module's public surface: a public name that is gone,
    or a named parameter removed from a public function. Hiding parameters behind
    ``**kwargs`` is the typical way to game a parameter-count limit, and it costs the
    reader (and the AI) the signature and its types."""
    old, new = _public_api(before), _public_api(after)
    if old is None or new is None:
        return []
    breaks = []
    for name, old_params in old.items():
        if name not in new:
            if old_params is not None:  # a dropped IMPORT is not an API break
                breaks.append(f"{name} is gone")
            continue
        new_params = new[name]
        if old_params and new_params is not None:
            missing = [p for p in old_params if p not in new_params]
            if missing:
                breaks.append(f"{name}() lost parameter(s) {', '.join(missing)}")
    return breaks


def compile_errors(root: Path, paths: list[str]) -> list[str]:
    errors = []
    for p in paths:
        f = root / p
        if not f.exists() or not p.endswith(".py"):
            continue
        try:
            compile(pyfiles.read(f), str(f), "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as exc:
            errors.append(f"{p}: {exc}")
    return errors


def total_sloc(root: Path, source_dirs: list[str]) -> int:
    return sum(pyfiles.sloc(pyfiles.read(p)) for p in pyfiles.source_files(root, source_dirs))


def sloc_grew_too_much(before: int, after: int, limit: float = 0.10) -> bool:
    return after > before * (1 + limit) + 5  # +5: tiny repos must not be blocked by a few lines


@dataclass
class TestResult:
    passed: bool
    exit_code: int
    seconds: float
    tail: str
    coverage: dict | None = None


def _env(root: Path, config: dict[str, Any]) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for key, value in (config.get("env") or {}).items():
        parts = []
        for part in str(value).split(os.pathsep):
            parts.append(part if (not part or os.path.isabs(part)) else str(root / part))
        env[str(key)] = os.pathsep.join(parts)
    return env


def test_command(config: dict[str, Any]) -> list[str]:
    """The configured test command, with a leading ``python`` replaced by the
    configured interpreter so the target's tests run in the target's environment."""
    argv = shlex.split(config.get("test_cmd") or "python -m pytest -q -x -p no:cacheprovider")
    python = config.get("python") or ""
    if python and argv and argv[0] in ("python", "python3"):
        argv[0] = python
    return argv


def run_tests(root: Path, config: dict[str, Any], *, with_coverage: bool = False) -> TestResult:
    argv = test_command(config)
    cov_dir = None
    if with_coverage:
        if len(argv) < 3 or argv[1] != "-m":
            return TestResult(
                False, -1, 0.0, "coverage needs a test command of the form 'python -m <runner> ...'"
            )
        cov_dir = Path(tempfile.mkdtemp(prefix="code-health-cov-"))
        sources = ",".join(str(root / d) for d in config.get("source_dirs") or ["."])
        argv = [
            argv[0],
            "-m",
            "coverage",
            "run",
            f"--data-file={cov_dir / 'cov.data'}",
            f"--source={sources}",
            "-m",
            *argv[2:],
        ]
    start = time.monotonic()
    try:
        r = subprocess.run(
            argv,
            cwd=str(root),
            env=_env(root, config),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=float(config.get("test_timeout_s") or 900),
        )
        code, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as exc:
        code, out = -9, f"tests timed out after {exc.timeout}s"
    except OSError as exc:
        code, out = -1, f"could not run tests: {exc}"
    seconds = time.monotonic() - start
    report = None
    if cov_dir is not None:
        try:
            if code == 0:
                report, why = _coverage_json(argv[0], cov_dir, root, config)
                if report is None:
                    out += "\n[code-health] coverage report failed: " + why
                    code = -2
        finally:
            for p in cov_dir.iterdir():
                p.unlink(missing_ok=True)
            cov_dir.rmdir()
    return TestResult(code == 0, code, seconds, redact_tail(out), report)


def _coverage_json(python: str, cov_dir: Path, root: Path, config: dict[str, Any]) -> tuple[dict | None, str]:
    """Report the run as JSON. A repo with ``[coverage:run] parallel = true`` writes
    ``cov.data.<host>.<pid>.<n>`` files instead of ``cov.data``: combine them first."""
    data = cov_dir / "cov.data"
    env = _env(root, config)

    def cov(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [python, "-m", "coverage", *args],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )

    try:
        if not data.exists() and any(cov_dir.glob("cov.data.*")):
            r = cov("combine", f"--data-file={data}", str(cov_dir))
            if r.returncode != 0:
                return None, (r.stderr or r.stdout)[-500:]
        out = cov_dir / "cov.json"
        r = cov("json", f"--data-file={data}", "-o", str(out), "-q")
        if r.returncode != 0:
            return None, (r.stderr or r.stdout)[-500:]
        return json.loads(out.read_text(encoding="utf-8")), ""
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return None, str(exc)
