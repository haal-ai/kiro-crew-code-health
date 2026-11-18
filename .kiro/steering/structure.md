---
inclusion: always
---

# Structure — kiro-crew-code-health

> Orientation to the real layout. Checked 2026-10-05.
> Branch: `main`. Working tree: **clean** (`git status --short` empty before these
> steering files were added). Last commit `d95005c` (2026-10-03).

## Top-level layout

```
kiro-crew-code-health/
├─ app.json          # manifest: permissions, backend hook, UI page, agent, setup
├─ README.md         # install, metrics, run lifecycle, AI editor, add a metric, develop
├─ install.sh        # onInstall/onUpdate: checks git + kiro-cli, makes data dirs
├─ pyproject.toml    # black / isort / pytest config
├─ .flake8           # lint config
├─ backend/          # routes.py: HTTP API for the page
├─ code_health/      # core package: loop, gates, editor, gitops, store, pyfiles, metrics/
├─ agents/           # code-health-editor.json (file tools only, no shell)
├─ ui/               # index.mjs (Code Health page), icon.svg
└─ tests/            # pytest suites + conftest.py
```

## Where to look

| Capability | Entry file |
|---|---|
| Route table (settings, metrics, status, measure, run, stop, jobs, branches) | `backend/routes.py` → `register_routes` |
| Run lifecycle (worktree → baseline → calibration → cycles) | `code_health/loop.py` |
| Keep-or-revert gates | `code_health/gates.py` |
| AI step (one kiro-cli turn) | `code_health/editor.py` |
| Git worktree / branch / commit / reset | `code_health/gitops.py` |
| Config + run history (JSON) | `code_health/store.py` |
| Python file discovery | `code_health/pyfiles.py` |
| Metric base class | `code_health/metrics/base.py` (`Metric`, `FileScore`) |
| Metric registry | `code_health/metrics/__init__.py` (`REGISTRY`) |
| One metric | `code_health/metrics/{ai_maintainability,docstrings,srp,coverage}.py` |
| Page UI | `ui/index.mjs` |

## Conventions

- Add a metric: subclass `Metric`, add it to `REGISTRY`, add a test that its canary
  moves it by at least its floor (README "Add a metric").
- The `/settings` route name avoids the gateway's reserved `/api/apps/{name}/config`
  route (last commit).
- `data/` is runtime state and is git-ignored.
