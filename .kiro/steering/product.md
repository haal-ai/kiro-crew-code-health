---
inclusion: always
---

# Product — kiro-crew-code-health (Code Health app)

> Orientation summary. Authoritative detail lives in `README.md` and `app.json`.
> Written 2026-10-05 from commit `d95005c`.

## What it is

A Kiro Crew app. It measures a local **Python** repository with code-health metrics.
Then it tries to improve one metric with an AI "keep-or-revert" loop. Each AI change
is kept only if it passes the repo's own tests, improves the chosen metric by a real
margin, and does not make the other metrics worse.

## Who uses it

- **Developers** who want to reduce code debt in a Python repo, one verified commit at a
  time, and then review the result on a branch.

## Major capability areas

- **Measure:** pluggable metrics, all minimized and summed per file:
  `ai-maintainability` (radon MI debt-lines), `docstrings`, `srp` (too large / too
  complex units), `coverage` (statements no test runs).
- **Calibrate:** before any AI change, the target metric must move on a known-bad
  canary file. If not, the run stops.
- **Improve:** each cycle picks the worst file and asks the AI editor for one change.
  Gates, in order: allowed files only, compiles, public names kept, source growth
  ≤ 10%, tests pass, target improves by its floor, guard metrics not worse.
- **Isolate:** works in its own git worktree on branch `code-health/<run>`. Your
  checkout is never changed. Nothing is pushed or merged.
- **History:** run records with the reason and diff for each kept or rejected try.

## Status

- **v0.1.0 proof of concept** (from `app.json`): needs more work before it can be
  deployed and maintained.
- `defaultEnabled: false`; platforms `macos`, `linux`.
- Editor write confinement was checked on kiro-cli 2.27.1 (per README); other versions
  are not verified.
