"""LIAS CLI (minimal): `automation run git-commit-push`.

Commits ONLY the named paths and optionally pushes the current branch to origin.
Standard library only. Git is invoked with argument arrays (no shell).

Usage:
  python .claude/lias/cli.py automation run git-commit-push --allow-risk 2 --args '{"paths":"a,b","message":"..."}'

Input:  paths (comma-separated, root-relative, required), message (required), push (bool, default true).
Output: one JSON object on stdout. Success means status == "success" and result.ok is true.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import PurePosixPath

AUTOMATION_ID = "git-commit-push"
REQUIRED_RISK = 2
ATTRIBUTION = "Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
GIT_TIMEOUT = 60


class CliError(Exception):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def git(root: str, *args: str) -> str:
    try:
        p = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                           timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CliError("git_failed", f"git {args[0]} could not run: {type(e).__name__}")
    if p.returncode != 0:
        raise CliError("git_failed", f"git {args[0]} failed",
                       (p.stderr or p.stdout).strip()[:400])
    return p.stdout


def repo_root() -> str:
    try:
        p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        raise CliError("not_a_repo", "git is not available")
    if p.returncode != 0:
        raise CliError("not_a_repo", "Not inside a git repository.")
    return p.stdout.strip()


def parse_paths(raw) -> list[str]:
    if not isinstance(raw, str) or not raw.strip():
        raise CliError("validation", "paths is required and must not be empty.",
                       "Name the files or folders to commit.")
    out = []
    for part in raw.split(","):
        p = part.strip().replace("\\", "/")
        if not p:
            continue
        if p in (".", "./", "*") or p.lower() in ("-a", "-a."):
            raise CliError("validation", f"path '{p}' is not allowed.", "Name explicit paths.")
        pp = PurePosixPath(p)
        if pp.is_absolute() or ".." in pp.parts or p.startswith("-"):
            raise CliError("validation", f"path '{p}' must be relative and inside the repository.")
        out.append(str(pp))
    if not out:
        raise CliError("validation", "paths contained no usable entries.")
    return out


def under(path: str, named: list[str]) -> bool:
    for n in named:
        if path == n or path.startswith(n.rstrip("/") + "/"):
            return True
    return False


def run_commit_push(args: dict, root: str) -> dict:
    named = parse_paths(args.get("paths"))
    message = args.get("message")
    if not isinstance(message, str) or not message.strip():
        raise CliError("validation", "message is required.")
    push = args.get("push", True)
    if not isinstance(push, bool):
        raise CliError("validation", "push must be true or false.")

    # Refuse if anything outside the named paths is already staged: this commit would sweep it in.
    staged = [l for l in git(root, "diff", "--cached", "--name-only").splitlines() if l.strip()]
    foreign = [f for f in staged if not under(f, named)]
    if foreign:
        raise CliError("foreign_staged", "Files outside the named paths are already staged.",
                       "Unstage them (git restore --staged) and retry: " + ", ".join(foreign[:10]))

    git(root, "add", "--", *named)
    staged_now = [l for l in git(root, "diff", "--cached", "--name-only").splitlines() if l.strip()]
    if not staged_now:
        raise CliError("nothing_to_commit", "The named paths have no changes to commit.")

    full_message = message.rstrip() + "\n\n" + ATTRIBUTION
    git(root, "commit", "-m", full_message)
    commit = git(root, "rev-parse", "HEAD").strip()
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()

    pushed = False
    if push:
        git(root, "push", "origin", f"HEAD:refs/heads/{branch}")
        pushed = True
    return {"ok": True, "commit": commit, "pushed": pushed, "branch": branch, "files": staged_now}


def main(argv: list[str]) -> int:
    t0 = time.monotonic()
    ap = argparse.ArgumentParser(prog="lias")
    sub = ap.add_subparsers(dest="group", required=True)
    auto = sub.add_parser("automation")
    asub = auto.add_subparsers(dest="action", required=True)
    run = asub.add_parser("run")
    run.add_argument("name")
    run.add_argument("--allow-risk", type=int, default=0)
    run.add_argument("--args", default="{}")
    ns = ap.parse_args(argv)

    def out(status, result, error):
        print(json.dumps({"automation_id": AUTOMATION_ID, "status": status,
                          "duration_ms": int((time.monotonic() - t0) * 1000),
                          "result": result, "error": error}))
        return 0 if status == "success" else 1

    try:
        if ns.name != AUTOMATION_ID:
            raise CliError("unknown_automation", f"Unknown automation '{ns.name}'.")
        if ns.allow_risk < REQUIRED_RISK:
            raise CliError("risk_not_allowed", f"This automation needs --allow-risk {REQUIRED_RISK}.")
        try:
            args = json.loads(ns.args)
        except json.JSONDecodeError as e:
            raise CliError("validation", f"--args is not valid JSON: {e.msg}")
        if not isinstance(args, dict):
            raise CliError("validation", "--args must be a JSON object.")
        root = repo_root()
        result = run_commit_push(args, root)
        return out("success", result, None)
    except CliError as e:
        return out("error", {"ok": False, "commit": None, "pushed": False, "branch": None},
                   {"code": e.code, "message": e.message, "hint": e.hint})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
