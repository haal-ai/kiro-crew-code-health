"""Config and run history, stored as JSON in the app's ``data/`` directory."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CONFIG: dict[str, Any] = {
    "repo": "",  # absolute path to a local git repository
    "source_dirs": ["."],  # dirs (relative to the repo) whose .py files are measured
    "test_dirs": ["tests"],  # where tests live; coverage writes new tests here
    "test_cmd": "python -m pytest -q -x -p no:cacheprovider",
    "python": sys.executable,  # interpreter that runs the target's tests
    "env": {},  # extra env for tests; relative path values resolve inside the worktree
    "metrics": ["ai-maintainability", "docstrings", "srp"],  # measured + used as guards
    "model": "",  # kiro-cli model for the editor; empty = the agent's default
    "agent": "code-health-editor",
    "editor_timeout_s": 900,
    "test_timeout_s": 900,
    "attempts": 2,  # AI tries per cycle; a retry sees why the previous try was refused
    "guard_tolerance_pct": 1.0,  # a guard may worsen per cycle by max(floor, this % of its start value)
    "max_rejected_in_a_row": 3,  # stop a run after this many rejected cycles in a row; 0 = never
    "srp": {},  # optional overrides of the non-SRP limits
}

_LIST_KEYS = ("source_dirs", "test_dirs", "metrics")
_STR_KEYS = ("repo", "test_cmd", "python", "model", "agent")
_INT_KEYS = ("editor_timeout_s", "test_timeout_s")


def data_dir() -> Path:
    d = Path(os.environ.get("CODE_HEALTH_DATA_DIR") or (APP_ROOT / "data"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=str)
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in _read_json(data_dir() / "config.json", {}).items() if k in DEFAULT_CONFIG})
    return cfg


def validate_patch(patch: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep only known keys with the right types; return ``(clean, errors)``."""
    clean: dict[str, Any] = {}
    errors: list[str] = []
    for key, value in (patch or {}).items():
        if key in _STR_KEYS:
            if not isinstance(value, str):
                errors.append(f"{key} must be text")
                continue
            clean[key] = value.strip()
        elif key in _LIST_KEYS:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                errors.append(f"{key} must be a list of text")
                continue
            items = [v.strip().strip("/") or "." for v in value if v.strip()]
            if any(Path(v).is_absolute() or ".." in Path(v).parts for v in items if key != "metrics"):
                errors.append(f"{key} must be paths inside the repo")
                continue
            clean[key] = items
        elif key in _INT_KEYS:
            if not isinstance(value, int) or not 30 <= value <= 7200:
                errors.append(f"{key} must be a number of seconds between 30 and 7200")
                continue
            clean[key] = value
        elif key == "attempts":
            if not isinstance(value, int) or not 1 <= value <= 5:
                errors.append("attempts must be a number between 1 and 5")
                continue
            clean[key] = value
        elif key == "max_rejected_in_a_row":
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 50:
                errors.append("max_rejected_in_a_row must be a number between 0 and 50")
                continue
            clean[key] = value
        elif key == "guard_tolerance_pct":
            if not isinstance(value, (int, float)) or not 0 <= value <= 10:
                errors.append("guard_tolerance_pct must be a number between 0 and 10")
                continue
            clean[key] = float(value)
        elif key in ("env", "srp"):
            if not isinstance(value, dict):
                errors.append(f"{key} must be an object")
                continue
            clean[key] = {str(k): v for k, v in value.items()}
        else:
            errors.append(f"unknown setting: {key}")
    if "repo" in clean and clean["repo"] and not Path(clean["repo"]).is_absolute():
        errors.append("repo must be an absolute path")
        clean.pop("repo")
    return clean, errors


def save_config(patch: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    clean, errors = validate_patch(patch)
    cfg = load_config()
    cfg.update(clean)
    _write_json(data_dir() / "config.json", cfg)
    return cfg, errors


def save_job(job: dict[str, Any]) -> None:
    _write_json(data_dir() / "runs" / f"{job['id']}.json", job)


def load_job(job_id: str) -> dict[str, Any] | None:
    if not job_id.replace("-", "").replace("_", "").isalnum():
        return None
    return _read_json(data_dir() / "runs" / f"{job_id}.json", None)


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    out = []
    for p in sorted((data_dir() / "runs").glob("*.json"), reverse=True)[:limit]:
        job = _read_json(p, None)
        if job:
            out.append(
                {
                    k: job.get(k)
                    for k in (
                        "id",
                        "kind",
                        "status",
                        "metric",
                        "started",
                        "finished",
                        "branch",
                        "kept",
                        "rejected",
                        "error",
                    )
                }
            )
    return out
