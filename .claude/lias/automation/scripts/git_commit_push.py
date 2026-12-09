"""git-commit-push: commit only the named paths with the user's message, then push the current branch.

Called through ``.claude/lias/cli.py automation run git-commit-push``. Uses argument arrays only (no shell).
Returns a dict: {"status": "success"|"error", "result": {...}}; success needs ok == True.
"""
from __future__ import annotations

import posixpath
import re
import subprocess
from pathlib import Path, PurePosixPath

ATTRIBUTION = "Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
RISK = 2  # must match the manifest; the caller has to pass --allow-risk >= RISK
GIT_TIMEOUT = 60


def _git(root: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, text=True,
                          timeout=GIT_TIMEOUT, check=False)


def _fail(code: str, detail: str, **extra) -> dict:
    result = {"ok": False, "error": code, "detail": detail, **extra}
    return {"status": "error", "error": code, "detail": detail, "result": result}


def normalize_paths(root: Path, raw: object) -> tuple[list[str], str | None]:
    """Validate the comma-separated paths. Returns (normalized root-relative paths, error_detail)."""
    if not isinstance(raw, str) or not raw.strip():
        return [], "paths is required (comma-separated root-relative files or folders)"
    out: list[str] = []
    root_resolved = root.resolve()
    for part in raw.split(","):
        p = part.strip().replace("\\", "/")
        if not p:
            return [], "paths contains an empty entry"
        if p in (".", "./") or PurePosixPath(p).is_absolute() or re.match(r"^[A-Za-z]:", p):
            return [], f"path must be a root-relative file or folder, not '{part.strip()}'"
        if ".." in PurePosixPath(p).parts:
            return [], f"path may not contain '..': {p}"
        norm = posixpath.normpath(p)
        if norm in (".", ""):
            return [], f"path resolves to the project root, which is not allowed: {p}"
        target = (root / norm).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError:
            return [], f"path escapes the project root: {p}"
        if not target.exists():
            return [], f"path not found on disk (deletions are not supported): {norm}"
        out.append(norm)
    return out, None


def _covered(file: str, paths: list[str]) -> bool:
    return any(file == p or file.startswith(p + "/") for p in paths)


def run(root: Path, args: dict, allow_risk: int) -> dict:
    if allow_risk < RISK:
        return _fail("risk_not_allowed", f"this automation is risk {RISK}; pass --allow-risk {RISK}")
    if not isinstance(args, dict):
        return _fail("invalid_args", "args must be a JSON object")
    message = args.get("message")
    if not isinstance(message, str) or not message.strip() or "\x00" in message:
        return _fail("invalid_message", "message is required: the user's own commit message")
    push = args.get("push", True)
    if not isinstance(push, bool):
        return _fail("invalid_args", "push must be true or false")

    paths, err = normalize_paths(root, args.get("paths"))
    if err:
        return _fail("invalid_paths", err)

    # Refuse before touching the index if anything unrelated is already staged.
    staged_before = _git(root, "diff", "--cached", "--name-only")
    if staged_before.returncode != 0:
        return _fail("git_error", "could not read the staging area", stderr=staged_before.stderr.strip())
    unrelated = [f for f in staged_before.stdout.splitlines() if f and not _covered(f, paths)]
    if unrelated:
        return _fail("unrelated_staged_files",
                     "files outside the named paths are already staged; unstage them or add them to paths",
                     unrelated_staged=unrelated)

    add = _git(root, "add", "--", *paths)
    if add.returncode != 0:
        return _fail("git_error", "git add failed", stderr=add.stderr.strip())
    staged = [f for f in _git(root, "diff", "--cached", "--name-only").stdout.splitlines() if f]
    if not staged:
        return _fail("nothing_to_commit", "the named paths have no changes to commit", paths=paths)

    body = f"{message.strip()}\n\n{ATTRIBUTION}\n"
    commit = _git(root, "commit", "-q", "-F", "-", stdin=body)
    if commit.returncode != 0:
        return _fail("commit_failed", "git commit failed", stderr=commit.stderr.strip(), staged=staged)
    sha = _git(root, "rev-parse", "HEAD").stdout.strip()

    result = {"ok": True, "commit": sha, "pushed": False, "branch": None, "staged": staged}
    if not push:
        return {"status": "success", "result": result}

    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    result["branch"] = branch
    if not branch or branch == "HEAD":
        return {"status": "error", "error": "detached_head", "detail": "not on a branch; commit kept, nothing pushed",
                "result": {**result, "ok": False, "error": "detached_head",
                           "detail": "not on a branch; commit kept, nothing pushed"}}
    push_run = _git(root, "push", "origin", branch)
    if push_run.returncode != 0:
        detail = push_run.stderr.strip() or "git push failed"
        return {"status": "error", "error": "push_failed", "detail": detail,
                "result": {**result, "ok": False, "error": "push_failed", "detail": detail}}
    result["pushed"] = True
    return {"status": "success", "result": result}
