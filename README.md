# Code Health — a Kiro Crew app

Measures a local Python repository with pluggable code-health metrics, then improves
one metric at a time with an AI keep-or-revert loop.

## Install

```bash
cd ~/repos/personal/kiro-crew-code-health
kirocrew app install .          # copies the app to ~/.kiro/crew/apps/code-health
```

Then, in the dashboard: enable it on the Apps page, trust it (Settings > Security >
trust "code-health"), and restart the gateway (Settings > About > Restart Gateway).

To update after a change here: `kirocrew app uninstall code-health && kirocrew app install .`
(app data is kept), or the app's Update button in the dashboard. This repo is the
source; the installed copy is what runs.

Needs `git` and `kiro-cli` on the gateway's PATH. The AI-maintainability metric needs
`radon` in the gateway's Python; the coverage metric needs `coverage` in the Python
that runs the target's tests. The page shows which metrics can run.

## Metrics

All metrics are **minimized** and are a **sum over files**, so one improved file
always moves the total by its own gain, whatever the size of the repo.

| id | Value | AI may edit |
|----|-------|-------------|
| `ai-maintainability` | debt-lines: `sloc × (100 − MI) / 100` per file, radon MI without its 0–100 clamp | source |
| `docstrings` | public modules, classes, functions and methods without a docstring of 3+ words | source |
| `srp` | functions/classes over a limit (complexity 10, 40 lines, 5 params, nesting 4; class 20 methods / 300 lines). Also shows `srp_score = 1 − non_srp / units` | source |
| `coverage` | statements no test runs (coverage.py) | new test files only |

## How a run works

1. A new worktree on branch `code-health/<run>` is created from HEAD. Your checkout is
   never changed.
2. The tests run once. If they already fail, the run stops.
3. Every enabled metric is measured (the baseline).
4. **Calibration**: the target metric's canary (a known-bad file) is added and
   measured. If the metric does not move by at least its floor, the run stops.
5. Each cycle takes the file that contributes most and asks the AI for one change.
   The change is kept only if, in order: it touches only allowed files, it compiles,
   it keeps every public name and named parameter (no folding into `**kwargs`), the
   source did not grow more than 10%, the tests pass, the target improved by at least
   its floor, and no other enabled metric got worse by more than
   max(its floor, `guard_tolerance_pct` (default 1%) of its value at the start).
   A refused try is retried once (`attempts`, default 2) with the reason in the prompt.
   After `max_rejected_in_a_row` (default 3, 0 = never) rejected cycles in a row the run
   stops early, so a run that keeps failing does not spend every remaining cycle.
   Kept: a commit on the run branch. Rejected: reset. The reason and diff are recorded.
6. The worktree is removed. The branch stays if something was kept: review and merge
   it yourself. Nothing is pushed.

## The AI editor

`agents/code-health-editor.json` — file tools only (read, write, grep, glob), **no
shell**. For each AI step the app copies it to `<worktree>/.kiro/agents/` (and removes
it before checking the change), so the editor always runs this app version's
definition. kiro-cli runs with `--no-interactive`; reads are trusted and writes are allowed
only inside the run worktree (`allowedPaths: ["./**"]`), so a write elsewhere needs an
approval that cannot be given and is refused (checked on kiro-cli 2.27.1).

## Add a metric

1. Write a subclass of `code_health.metrics.base.Metric` in `code_health/metrics/`:
   set `id`, `label`, `unit`, `floor`, `edits`, and implement `measure`, `canary`
   and `guidance`. `measure` returns per-file `FileScore`s; the total is their sum.
2. Add it to `REGISTRY` in `code_health/metrics/__init__.py`.
3. Add a test that its canary moves it by at least its floor.

## Develop

```bash
~/repos/third-party/KiroCrew/.venv/bin/python -m pytest -q -p no:xdist tests
```

## Portable source and local configuration

This repository contains the shared application source. Select repository paths,
service endpoints, accounts, and credentials in the installed app or its supported
local configuration. Keep private deployment settings and generated runtime data
outside the published source. Use the normal app manager to update an installation;
preserve its existing data and approved permissions. Do not copy runtime databases,
credentials, local session receipts, or the source repository's Git metadata into a
release snapshot.
