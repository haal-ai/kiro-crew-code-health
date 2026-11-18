"""Git operations, always as argument lists and never through a shell.

A run works in its OWN worktree on its own branch ``code-health/<run_id>``, created
from the repo's current HEAD. The user's checkout is never modified: kept changes
are commits on the run branch, which the user reviews and merges. A rejected change
is reset inside the run worktree, which only this app uses.

Repo-controlled hooks and fsmonitor programs are disabled on every call: these
commands run on the host as the gateway user, inside a tree an AI just edited.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_SAFE = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "commit.gpgsign=false"]
BRANCH_PREFIX = "code-health/"


class GitError(RuntimeError):
    pass


def git(*args: str, cwd: Path, timeout: float = 120.0, check: bool = True) -> str:
    r = subprocess.run(
        ["git", *_SAFE, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and r.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()[:500]}")
    return r.stdout


def is_repo(path: Path) -> bool:
    try:
        return git("rev-parse", "--is-inside-work-tree", cwd=path, check=True).strip() == "true"
    except (GitError, OSError):
        return False


def toplevel(path: Path) -> Path:
    return Path(git("rev-parse", "--show-toplevel", cwd=path).strip())


def head_sha(path: Path) -> str:
    return git("rev-parse", "HEAD", cwd=path).strip()


def current_branch(path: Path) -> str:
    return git("rev-parse", "--abbrev-ref", "HEAD", cwd=path).strip()


def status(path: Path) -> list[tuple[str, str]]:
    """``[(code, path)]`` for every changed or untracked file (``-uall``: each file)."""
    out = git("status", "--porcelain=v1", "-uall", "-z", cwd=path)
    entries: list[tuple[str, str]] = []
    parts = out.split("\0")
    i = 0
    while i < len(parts):
        item = parts[i]
        if not item:
            i += 1
            continue
        code, name = item[:2], item[3:]
        if code[0] in ("R", "C"):  # rename/copy: the next field is the source path
            i += 1
        entries.append((code, name))
        i += 1
    return entries


def is_clean(path: Path) -> bool:
    return not status(path)


def create_run_worktree(repo: Path, worktree: Path, branch: str, base: str) -> None:
    if not branch.startswith(BRANCH_PREFIX):
        raise GitError(f"refusing to create a branch outside {BRANCH_PREFIX}: {branch}")
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git("worktree", "add", "-q", "-b", branch, str(worktree), base, cwd=repo)


def remove_run_worktree(repo: Path, worktree: Path) -> None:
    git("worktree", "remove", "--force", str(worktree), cwd=repo, check=False)
    git("worktree", "prune", cwd=repo, check=False)


def delete_run_branch(repo: Path, branch: str) -> None:
    """Delete one of THIS app's run branches (never any other branch)."""
    if not branch.startswith(BRANCH_PREFIX):
        raise GitError(f"refusing to delete a branch outside {BRANCH_PREFIX}: {branch}")
    git("branch", "-q", "-D", branch, cwd=repo, check=False)


def discard_changes(worktree: Path) -> None:
    """Throw away every change in the run worktree (tracked edits and new files)."""
    git("reset", "-q", "--hard", "HEAD", cwd=worktree)
    git("clean", "-q", "-f", "-d", cwd=worktree)


def diff_for(worktree: Path, paths: list[str]) -> str:
    """Unified diff of ``paths`` (new files included) against HEAD."""
    if not paths:
        return ""
    git("add", "-N", "--", *paths, cwd=worktree, check=False)  # make new files visible to diff
    return git("diff", "HEAD", "--", *paths, cwd=worktree)


def show_head(worktree: Path, path: str) -> str | None:
    """``path`` as committed at HEAD, or None when it is a new file."""
    r = subprocess.run(
        ["git", *_SAFE, "show", f"HEAD:{path}"],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return r.stdout if r.returncode == 0 else None


def commit(worktree: Path, paths: list[str], message: str) -> str:
    """Commit exactly ``paths`` and return the new sha. Uses the repo's own identity,
    or a clearly-labelled app identity when none is configured."""
    git("add", "--", *paths, cwd=worktree)
    ident: list[str] = []
    if not git("config", "user.email", cwd=worktree, check=False).strip():
        ident = ["-c", "user.name=Code Health", "-c", "user.email=code-health@localhost.invalid"]
    git(*ident, "commit", "-q", "-m", message, "--", *paths, cwd=worktree)
    return head_sha(worktree)


def count_commits(repo: Path, base: str, branch: str) -> int:
    return int(git("rev-list", "--count", f"{base}..{branch}", cwd=repo).strip() or 0)
