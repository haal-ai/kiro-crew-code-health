"""The app's HTTP surface."""

from __future__ import annotations

import pytest

#: Paths the gateway mounts itself under /api/apps/{name}/ (checked on KiroCrew 0.9.0).
#: A route with one of these first segments is answered by the gateway, not the app.
RESERVED = {
    "config",
    "dev",
    "disable",
    "enable",
    "manifest",
    "migrate-cleanup",
    "open",
    "token",
    "uninstall",
    "update",
}


def test_no_route_uses_a_path_the_gateway_reserves() -> None:
    routes = pytest.importorskip("backend.routes")
    paths = [r.path for r in routes.register_routes(None)]
    clashes = [p for p in paths if p.strip("/").split("/")[0] in RESERVED]
    assert clashes == []


def test_the_page_only_calls_routes_the_backend_declares() -> None:
    import re
    from pathlib import Path

    routes = pytest.importorskip("backend.routes")
    declared = {r.path.split("{")[0].rstrip("/") for r in routes.register_routes(None)}
    ui = (Path(__file__).resolve().parent.parent / "ui" / "index.mjs").read_text(encoding="utf-8")
    called = {m.split("?")[0].rstrip("/") for m in re.findall(r'api\(\s*[`"](/[a-z/-]+)', ui)}
    assert called and called <= declared, called - declared
