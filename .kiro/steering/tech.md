---
inclusion: always
---

# Technology — kiro-crew-code-health

> Orientation summary; verify facts against `app.json`, `pyproject.toml`, `install.sh`
> and the source. Facts below are **declared**, not tested here.

## Stack

- **App:** `code-health` ("Code Health"), version `0.1.0`, license MIT, author `Kiro Crew Maintainers`.
- **Backend:** Python, aiohttp handlers. Entry `backend.routes:register_routes`
  (declared under `backend.hooks.routes`). Routes are relative to `/api/apps/code-health`.
- **Core package:** `code_health/` (loop, gates, metrics, git ops, editor, store).
- **UI:** one ES module `ui/index.mjs`, page route `/code-health`.
- **Tooling:** `pyproject.toml` (black and isort, line length 110; pytest `testpaths = ["tests"]`),
  `.flake8`.

## Key dependencies (declared)

- **Commands on the gateway PATH:** `git`, `kiro-cli` (`app.json` `dependencies.commands`).
- **Optional Python libs:** `radon` in the gateway Python (AI-maintainability metric);
  `coverage` in the target repo's test Python (coverage metric).
- No `requirements.txt`. `install.sh` installs nothing: it checks the two commands,
  creates `data/runs` and `data/worktrees`, and prints the optional-lib notes.

## External services

- None. `network: false`. The AI step is a local `kiro-cli` turn (`code_health/editor.py`).

## Permissions (from `app.json`)

- `storage: true`, `network: false`, `mcpTools: []`; no `spawn` key declared.
- `api`: `/api/apps/code-health`, `/api/apps/code-health/*`.
- AI editor agent `agents/code-health-editor.json`: tools `fs_read`, `fs_write`, `grep`,
  `glob`, `thinking`; **no shell**; `fs_write.allowedPaths: ["./**"]` (run worktree only).
  The app copies it into `<worktree>/.kiro/agents/` for each step and removes it before
  checking the change.

## Git safety (from `code_health/gitops.py`)

- Git runs as argument lists, never through a shell.
- Repo hooks and fsmonitor programs are disabled on every call.

## Persistence

- `data/` under the app root, or `CODE_HEALTH_DATA_DIR` if set (`code_health/store.py`):
  `config.json`, `runs/<job_id>.json`, `worktrees/`.
- Kept changes live as commits on the `code-health/<run>` branch of the target repo.

## Tests

- `tests/` (`test_loop.py`, `test_metrics.py`, `test_routes.py`, `conftest.py`).
  README command: `~/repos/third-party/KiroCrew/.venv/bin/python -m pytest -q -p no:xdist tests`.
  Not run for this document.
