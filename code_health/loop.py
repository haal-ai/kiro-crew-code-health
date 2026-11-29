"""The engine: measure a repo, then improve one metric with a keep-or-revert loop.

A RUN, step by step:

1. Create a worktree on a new branch ``code-health/<run>`` from the repo's HEAD.
   The user's own checkout is never touched.
2. Run the tests once. If they already fail, stop: no change could be judged.
3. Measure every enabled metric (the baseline).
4. Calibrate the target metric: add its canary file, measure, remove it. If the
   metric does not move by at least its floor, it cannot see a real change: stop.
5. For each cycle: take the file that contributes most to the target metric, ask
   the AI for one change, then check, in order:
     allowed paths -> compiles -> public API kept -> size guard -> tests pass ->
     target improved by at least its floor -> no other enabled metric got worse by
     more than max(its floor, guard_tolerance_pct of its start value).
   A refused try is retried (``attempts``) with the reason in the prompt.
   Pass: commit on the run branch. Fail: reset the worktree. Either way the result,
   the reason and the diff are recorded. After ``max_rejected_in_a_row`` rejected
   cycles in a row the run stops early.
6. Remove the worktree. Keep the branch if anything was committed.

Only one job runs at a time.
"""

from __future__ import annotations

import copy
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import gates, gitops, store
from .editor import build_prompt, run_editor
from .metrics import REGISTRY, MeasureContext, Measurement

MAX_DIFF = 100_000
MAX_ACTIVITY = 300


class Engine:
    def __init__(self, editor: Callable[..., Any] = run_editor) -> None:
        self._editor = editor
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._job: dict[str, Any] | None = None

    # ── public API ───────────────────────────────────────────────────────────
    def status(self) -> dict[str, Any]:
        with self._lock:
            job = copy.deepcopy(self._job) if self._job else None
        if job:
            for r in job.get("results", []):
                r.pop("diff", None)  # diffs are fetched per job, not polled
        return {"busy": self.busy(), "job": job}

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start_measure(self, config: dict[str, Any]) -> dict[str, Any]:
        return self._start("measure", config, None, 0)

    def start_run(self, config: dict[str, Any], metric_id: str, cycles: int) -> dict[str, Any]:
        if metric_id not in REGISTRY:
            raise ValueError(f"unknown metric: {metric_id}")
        if not 1 <= cycles <= 50:
            raise ValueError("cycles must be between 1 and 50")
        return self._start("run", config, metric_id, cycles)

    def stop(self) -> None:
        self._stop.set()
        self._note("stop requested")

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    # ── job plumbing ─────────────────────────────────────────────────────────
    def _start(self, kind: str, config: dict[str, Any], metric_id: str | None, cycles: int) -> dict[str, Any]:
        problems = check_config(config)
        if problems:
            raise ValueError("; ".join(problems))
        with self._lock:
            if self.busy():
                raise RuntimeError("a job is already running")
            job_id = time.strftime("%Y%m%d-%H%M%S") + f"-{kind}"
            self._job = {
                "id": job_id,
                "kind": kind,
                "metric": metric_id,
                "cycles": cycles,
                "status": "running",
                "step": "starting",
                "started": time.time(),
                "finished": None,
                "repo": config["repo"],
                "branch": None,
                "base": None,
                "baseline": {},
                "current": {},
                "calibration": None,
                "results": [],
                "kept": 0,
                "rejected": 0,
                "activity": [],
                "error": "",
            }
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._main,
                args=(kind, dict(config), metric_id, cycles),
                daemon=True,
                name=f"code-health-{job_id}",
            )
            self._thread.start()
            return copy.deepcopy(self._job)

    def _main(self, kind: str, config: dict[str, Any], metric_id: str | None, cycles: int) -> None:
        try:
            if kind == "measure":
                self._measure_job(config)
            else:
                self._run_job(config, metric_id or "", cycles)
            self._set(status="stopped" if self._stop.is_set() else "done", step="")
        except Exception as exc:  # noqa: BLE001 — a job must always end in a state
            self._set(status="error", step="", error=gates.redact_tail(str(exc), 2000))
            self._note(f"error: {exc}")
        finally:
            self._set(finished=time.time())
            self._save()

    def _set(self, **fields: Any) -> None:
        with self._lock:
            if self._job is not None:
                self._job.update(fields)

    def _note(self, msg: str) -> None:
        with self._lock:
            if self._job is not None:
                self._job["activity"].append({"t": time.time(), "msg": msg})
                del self._job["activity"][:-MAX_ACTIVITY]

    def _save(self) -> None:
        with self._lock:
            job = copy.deepcopy(self._job)
        if job:
            store.save_job(job)

    def _step(self, step: str) -> None:
        self._set(step=step)
        self._note(step)
        self._save()

    # ── measuring ────────────────────────────────────────────────────────────
    def _measure_all(
        self, root: Path, config: dict[str, Any], ids: list[str], coverage_report: dict | None = None
    ) -> dict[str, Measurement]:
        cache: dict[str, Any] = {"report": coverage_report}

        def run_cov(r: Path) -> tuple[bool, dict | None, str]:
            if cache["report"] is not None:
                return True, cache["report"], ""
            res = gates.run_tests(r, config, with_coverage=True)
            cache["report"] = res.coverage if res.passed else None
            return res.passed, res.coverage, res.tail

        ctx = MeasureContext(
            root, config.get("source_dirs") or ["."], config.get("test_dirs") or [], config, run_cov
        )
        return {mid: REGISTRY[mid].measure(ctx) for mid in ids}

    def _usable_metrics(self, config: dict[str, Any], must: str | None = None) -> list[str]:
        ids = [m for m in (config.get("metrics") or []) if m in REGISTRY]
        if must and must not in ids:
            ids.insert(0, must)
        usable = []
        for mid in ids:
            ok, why = REGISTRY[mid].available(config)
            if ok:
                usable.append(mid)
            elif mid == must:
                raise RuntimeError(f"{REGISTRY[mid].label} cannot run here: {why}")
            else:
                self._note(f"skipping {REGISTRY[mid].label}: {why}")
        return usable

    def _measure_job(self, config: dict[str, Any]) -> None:
        top = gitops.toplevel(Path(config["repo"]))
        ids = self._usable_metrics(config)
        wt = store.data_dir() / "worktrees" / f"measure-{int(time.time())}"
        self._step("checking out HEAD in a temporary worktree")
        gitops.git("worktree", "add", "-q", "--detach", str(wt), "HEAD", cwd=top)
        try:
            self._set(base=gitops.head_sha(wt))
            self._step("measuring " + ", ".join(REGISTRY[m].label for m in ids))
            result = self._measure_all(wt, config, ids)
            self._set(baseline={k: v.to_dict(10) for k, v in result.items()})
        finally:
            gitops.remove_run_worktree(top, wt)

    # ── the improvement run ──────────────────────────────────────────────────
    def _run_job(self, config: dict[str, Any], metric_id: str, cycles: int) -> None:
        top = gitops.toplevel(Path(config["repo"]))
        ids = self._usable_metrics(config, must=metric_id)
        with self._lock:
            job_id = self._job["id"]  # type: ignore[index]
        branch = f"{gitops.BRANCH_PREFIX}{job_id}-{metric_id}"
        wt = store.data_dir() / "worktrees" / job_id
        base = gitops.head_sha(top)
        self._set(branch=branch, base=base)
        self._step(f"creating worktree on branch {branch}")
        gitops.create_run_worktree(top, wt, branch, base)
        want_cov = "coverage" in ids
        try:
            self._step("running the tests once before any change")
            first = gates.run_tests(wt, config, with_coverage=want_cov)
            if not first.passed:
                raise RuntimeError(
                    "the tests already fail before any change, so no change can be judged:\n"
                    + first.tail[-1500:]
                )
            self._note(f"tests pass ({first.seconds:.0f}s)")
            self._step("measuring the baseline")
            current = self._measure_all(wt, config, ids, first.coverage)
            for mid, m in current.items():
                if not m.ok:
                    raise RuntimeError(f"{REGISTRY[mid].label} could not be measured: {m.error}")
            self._set(
                baseline={k: v.to_dict(10) for k, v in current.items()},
                current={k: v.to_dict(10) for k, v in current.items()},
            )

            self._calibrate(wt, config, metric_id, current[metric_id])
            tried: set[str] = set()
            sloc_now = gates.total_sloc(wt, config.get("source_dirs") or ["."])
            give_up_after = max_rejected_in_a_row(config)
            rejected_in_a_row = 0
            for cycle in range(1, cycles + 1):
                if self._stop.is_set():
                    break
                target = next(iter(current[metric_id].top(1, exclude=tried)), None)
                if target is None:
                    self._note("no file left to improve for this metric")
                    break
                tried.add(target.path)
                outcome = self._cycle(cycle, wt, config, metric_id, ids, target, current, sloc_now)
                if outcome is not None:
                    current, sloc_now = outcome
                    rejected_in_a_row = 0
                    continue
                rejected_in_a_row += 1
                if give_up_after and rejected_in_a_row > give_up_after:
                    self._note(f"stopping early: {give_up_after} cycles in a row were rejected")
                    break
        finally:
            self._step("cleaning up the worktree")
            gitops.remove_run_worktree(top, wt)
            with self._lock:
                kept = self._job["kept"] if self._job else 0
            if kept == 0:
                gitops.delete_run_branch(top, branch)
                self._set(branch=None)
                self._note("nothing kept, run branch deleted")
            else:
                self._note(f"{kept} change(s) committed on branch {branch}")

    def _calibrate(self, wt: Path, config: dict[str, Any], metric_id: str, before: Measurement) -> None:
        metric = REGISTRY[metric_id]
        self._step(f"calibrating: adding a known-bad file and checking {metric.label} sees it")
        name, content = metric.canary()
        src = (config.get("source_dirs") or ["."])[0]
        (wt / src / name).write_text(content, encoding="utf-8")
        try:
            after = self._measure_all(wt, config, [metric_id])[metric_id]
        finally:
            gitops.discard_changes(wt)
        delta = after.value - before.value
        ok = after.ok and delta >= metric.floor
        self._set(
            calibration={"metric": metric_id, "canary_delta": delta, "floor": metric.floor, "passed": ok}
        )
        if not ok:
            raise RuntimeError(
                f"calibration failed: the canary moved {metric.label} by {delta:+.2f}, less than the floor {metric.floor}"
            )
        self._note(f"calibration passed: canary moved the score by {delta:+.2f} (floor {metric.floor})")

    def _cycle(self, cycle, wt, config, metric_id, ids, target, current, sloc_now):
        metric = REGISTRY[metric_id]
        result: dict[str, Any] = {
            "cycle": cycle,
            "file": target.path,
            "before": target.value,
            "outcome": "rejected",
            "reason": "",
            "delta": None,
            "guards": {},
            "summary": "",
            "diff": "",
            "commit": None,
        }
        self._step(
            f"cycle {cycle}: asking the AI to improve {target.path} ({target.value:.1f} {metric.unit})"
        )
        guidance = metric.guidance(target)
        if metric.edits == "tests":
            guidance += f"\nTest directory: {', '.join(config.get('test_dirs') or ['tests'])}"
        prompt = build_prompt(
            guidance, metric_label=metric.label, test_dirs=config.get("test_dirs") or [], edits=metric.edits
        )
        attempts = max(1, min(int(config.get("attempts") or 2), 5))
        new_state = None
        try:
            for attempt in range(1, attempts + 1):
                result["attempts"] = attempt
                ed = self._editor(
                    wt,
                    prompt,
                    agent=config.get("agent") or "code-health-editor",
                    model=config.get("model") or "",
                    timeout_s=float(config.get("editor_timeout_s") or 900),
                    stop_check=self._stop.is_set,
                )
                result["summary"] = gates.redact_tail("\n".join(ed.output.strip().splitlines()[-6:]), 1200)
                result["editor_seconds"] = result.get("editor_seconds", 0) + round(ed.seconds)
                changes = gitops.status(wt)
                paths = [p for _, p in changes]
                result["diff"] = gates.redact_tail(gitops.diff_for(wt, paths), MAX_DIFF) if paths else ""
                reason, new_state = self._judge(
                    ed, changes, paths, wt, config, metric_id, ids, current, sloc_now, result
                )
                if not reason:
                    msg = f"code-health({metric_id}): {target.path} {result['delta']:+.1f} {metric.unit}\n\n{result['summary']}"
                    result["commit"] = gitops.commit(wt, paths, msg)
                    result["outcome"] = "kept"
                    result["reason"] = ""
                    break
                result["reason"] = reason
                if attempt == attempts or not _retryable(reason):
                    break
                self._note(
                    f"cycle {cycle}: attempt {attempt} rejected — {reason.splitlines()[0]}; asking the AI to fix it"
                )
                prompt = retry_prompt(prompt, reason, result.get("still", []))
        finally:
            gitops.discard_changes(wt)  # rejected: drop it; kept: drop test leftovers only
        with self._lock:
            assert self._job is not None
            self._job["results"].append(result)
            self._job["kept" if result["outcome"] == "kept" else "rejected"] += 1
            if new_state is not None:
                self._job["current"] = {k: v.to_dict(10) for k, v in new_state[0].items()}
        self._note(
            f"cycle {cycle}: {result['outcome']}"
            + (f" — {result['reason']}" if result["reason"] else f" ({result['delta']:+.1f} {metric.unit})")
        )
        self._save()
        return new_state

    def _judge(self, ed, changes, paths, wt, config, metric_id, ids, current, sloc_now, result):
        """Return ``(rejection reason or "", (new measurements, new sloc) or None)``."""
        metric = REGISTRY[metric_id]
        if ed.stopped:
            return "stopped by the user", None
        if ed.timed_out:
            return "the AI step timed out", None
        if not changes:
            return "the AI made no change", None
        ok, bad = gates.allowed_changes(
            changes,
            edits=metric.edits,
            source_dirs=config.get("source_dirs") or ["."],
            test_dirs=config.get("test_dirs") or [],
        )
        if not ok:
            return "changed files it may not touch: " + ", ".join(bad[:5]), None
        errors = gates.compile_errors(wt, paths)
        if errors:
            return "does not compile: " + errors[0][:300], None
        if metric.edits == "source":
            broken = []
            for path in paths:
                before = gitops.show_head(wt, path)
                if before is not None and (wt / path).exists():
                    broken += [
                        f"{path}: {b}"
                        for b in gates.public_api_breaks(before, (wt / path).read_text(encoding="utf-8"))
                    ]
            if broken:
                return (
                    "changed the public API (keep every public name and its named parameters): "
                    + "; ".join(broken[:5]),
                    None,
                )
        sloc_after = gates.total_sloc(wt, config.get("source_dirs") or ["."])
        if metric.edits == "source" and gates.sloc_grew_too_much(sloc_now, sloc_after):
            return f"source grew too much ({sloc_now} -> {sloc_after} lines)", None
        self._step(f"cycle {result['cycle']}: running the tests")
        tests = gates.run_tests(wt, config, with_coverage="coverage" in ids)
        if not tests.passed:
            return "tests fail after the change:\n" + gates.failure_summary(tests.tail), None
        self._step(f"cycle {result['cycle']}: measuring")
        new = self._measure_all(wt, config, ids, tests.coverage)
        delta = new[metric_id].value - current[metric_id].value
        result["delta"] = delta
        after = next((f for f in new[metric_id].files if f.path == result["file"]), None)
        result["still"] = list(after.items) if after else []
        for mid in ids:
            if mid != metric_id:
                result["guards"][mid] = new[mid].value - current[mid].value
        if delta > -metric.floor:
            return (
                f"not enough improvement ({delta:+.2f} {metric.unit}, needs at least -{metric.floor})",
                None,
            )
        pct = float(config.get("guard_tolerance_pct", 1.0) or 0.0)
        baseline = self._baseline_values()
        for mid, d in result["guards"].items():
            allowed = guard_allowance(REGISTRY[mid].floor, baseline.get(mid, current[mid].value), pct)
            if d > allowed:
                return (
                    f"{REGISTRY[mid].label} got worse ({d:+.2f} {REGISTRY[mid].unit}, allowed +{allowed:.2f})",
                    None,
                )
        return "", (new, sloc_after)

    def _baseline_values(self) -> dict[str, float]:
        with self._lock:
            base = (self._job or {}).get("baseline") or {}
        return {k: float(v.get("value", 0.0)) for k, v in base.items()}


_NOT_RETRYABLE = ("stopped by the user", "the AI step timed out", "the AI made no change")


def guard_allowance(floor: float, baseline_value: float, pct: float) -> float:
    """How much a guard metric may get worse in one cycle: its floor, or ``pct`` percent
    of its value at the start of the run, whichever is larger. Metrics pull against each
    other — splitting a function adds def lines, which raises debt-lines a little — so a
    fixed floor alone blocks every real refactor on a large codebase (seen on the first
    real SRP run: +7 to +10 debt-lines against a floor of 2, on a 1143 baseline)."""
    return max(floor, abs(baseline_value) * pct / 100.0)


def _retryable(reason: str) -> bool:
    return not reason.startswith(_NOT_RETRYABLE)


def retry_prompt(prompt: str, reason: str, still: list[str]) -> str:
    """The first prompt plus why the change was refused. The change stays in the
    files, so the AI fixes it instead of starting again."""
    left = ""
    if still:
        left = "Still over the limit in the target file:\n" + "\n".join(f"  - {s}" for s in still[:10]) + "\n"
    return (
        f"{prompt}\n\nPREVIOUS ATTEMPT\nYour change is still in the files. It was NOT accepted because:\n"
        f"{reason}\n{left}"
        "Fix it now: keep the goal, and change the files so the reason above no longer holds. "
        "If a test fails, read that test to see which behaviour it expects and keep that "
        "behaviour exactly. If part of your change cannot be made safe, undo that part."
    )


def max_rejected_in_a_row(config: dict[str, Any]) -> int:
    """How many rejected cycles in a row end a run early; 0 means never. Each cycle
    costs an AI step and a test run, so a run that keeps failing should stop."""
    value = config.get("max_rejected_in_a_row", 3)
    return value if isinstance(value, int) and value > 0 else 0


def check_config(config: dict[str, Any]) -> list[str]:
    problems = []
    repo = config.get("repo") or ""
    if not repo or not Path(repo).is_absolute():
        problems.append("set the repository (an absolute path)")
    elif not gitops.is_repo(Path(repo)):
        problems.append(f"not a git repository: {repo}")
    else:
        top = gitops.toplevel(Path(repo))
        for d in config.get("source_dirs") or ["."]:
            if not (top / d).is_dir():
                problems.append(f"source dir not found: {d}")
    return problems
