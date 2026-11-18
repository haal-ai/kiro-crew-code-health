"""Code Health — HTTP routes, mounted by the gateway under ``/api/apps/code-health``.

Thin layer: every handler validates input, then calls :mod:`code_health.loop`.
Long work (measuring, runs) happens on the engine's background thread; the page
polls ``GET /status``.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from aiohttp import web
from kiro_crew.apps.route_registry import AppRoute

# The app dir name is hyphenated and not importable; put it on sys.path so
# ``code_health`` resolves when the gateway loads this file by path.
_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from code_health import editor, gitops, store  # noqa: E402
from code_health.loop import Engine, check_config  # noqa: E402
from code_health.metrics import REGISTRY  # noqa: E402

_ENGINE = Engine()


def _json(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=lambda o: json.dumps(o, default=str))


async def _body(request: web.Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


async def _config_get(request: web.Request, ctx: Any) -> web.Response:
    cfg = store.load_config()
    return _json(
        {"config": cfg, "problems": await asyncio.to_thread(check_config, cfg) if cfg.get("repo") else []}
    )


async def _config_post(request: web.Request, ctx: Any) -> web.Response:
    cfg, errors = store.save_config(await _body(request))
    problems = await asyncio.to_thread(check_config, cfg) if cfg.get("repo") else []
    return _json({"config": cfg, "errors": errors, "problems": problems}, status=400 if errors else 200)


async def _metrics(request: web.Request, ctx: Any) -> web.Response:
    cfg = store.load_config()
    out = []
    for m in REGISTRY.values():
        ok, why = await asyncio.to_thread(m.available, cfg)
        out.append(
            {
                "id": m.id,
                "label": m.label,
                "unit": m.unit,
                "description": m.description,
                "floor": m.floor,
                "edits": m.edits,
                "slow": m.slow,
                "available": ok,
                "why": why,
            }
        )
    return _json({"metrics": out, "kiro_cli": editor.find_kiro_cli()})


async def _status(request: web.Request, ctx: Any) -> web.Response:
    return _json(_ENGINE.status())


async def _measure(request: web.Request, ctx: Any) -> web.Response:
    try:
        job = await asyncio.to_thread(_ENGINE.start_measure, store.load_config())
    except (ValueError, RuntimeError) as exc:
        return _json({"error": str(exc)}, status=409)
    return _json({"job": job}, status=202)


async def _run(request: web.Request, ctx: Any) -> web.Response:
    body = await _body(request)
    metric = str(body.get("metric") or "")
    try:
        cycles = int(body.get("cycles") or 3)
        job = await asyncio.to_thread(_ENGINE.start_run, store.load_config(), metric, cycles)
    except (ValueError, RuntimeError, TypeError) as exc:
        return _json({"error": str(exc)}, status=409)
    return _json({"job": job}, status=202)


async def _stop(request: web.Request, ctx: Any) -> web.Response:
    _ENGINE.stop()
    return _json({"ok": True})


async def _jobs(request: web.Request, ctx: Any) -> web.Response:
    return _json({"jobs": store.list_jobs()})


async def _job(request: web.Request, ctx: Any) -> web.Response:
    job = store.load_job(request.match_info.get("job_id", ""))
    if job is None:
        return _json({"error": "not found"}, status=404)
    return _json({"job": job})


async def _branches(request: web.Request, ctx: Any) -> web.Response:
    """Run branches still present in the repo (what is left to review or merge)."""
    cfg = store.load_config()
    repo = cfg.get("repo") or ""
    if not repo or not await asyncio.to_thread(gitops.is_repo, Path(repo)):
        return _json({"branches": []})
    out = await asyncio.to_thread(
        gitops.git,
        "for-each-ref",
        "--format=%(refname:short)\t%(committerdate:iso)",
        f"refs/heads/{gitops.BRANCH_PREFIX}",
        cwd=Path(repo),
        check=False,
    )
    rows = [dict(zip(("branch", "date"), line.split("\t", 1))) for line in out.splitlines() if line.strip()]
    return _json({"branches": rows, "data_dir": os.fspath(store.data_dir())})


def register_routes(ctx: Any) -> list:
    # NOTE: the gateway reserves /api/apps/{name}/ + config, dev, disable, enable,
    # manifest, migrate-cleanup, open, token, uninstall, update. A route with one of
    # those names is answered by the gateway, never by this app — hence /settings.
    return [
        AppRoute("GET", "/settings", _config_get),
        AppRoute("POST", "/settings", _config_post),
        AppRoute("GET", "/metrics", _metrics),
        AppRoute("GET", "/status", _status),
        AppRoute("POST", "/measure", _measure),
        AppRoute("POST", "/run", _run),
        AppRoute("POST", "/stop", _stop),
        AppRoute("GET", "/jobs", _jobs),
        AppRoute("GET", "/jobs/{job_id}", _job),
        AppRoute("GET", "/branches", _branches),
    ]
