"""git-commit-push automation: runs against throwaway repos only (never the real project)."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "automation" / "scripts" / "git_commit_push.py"
spec = importlib.util.spec_from_file_location("git_commit_push", SCRIPT)
gcp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gcp)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "remote", "add", "origin", str(origin))
    (root / "a.txt").write_text("one\n")
    (root / "docs").mkdir()
    (root / "docs" / "b.md").write_text("doc\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    git(root, "push", "-q", "-u", "origin", "main")
    return root, origin


def args(paths, message="Update a", **extra):
    return {"paths": paths, "message": message, **extra}


def test_commits_only_named_paths_with_message_and_attribution(repo):
    root, _ = repo
    (root / "a.txt").write_text("two\n")
    (root / "docs" / "b.md").write_text("changed\n")
    out = gcp.run(root, args("a.txt", "Update a", push=False), gcp.RISK)
    assert out["status"] == "success" and out["result"]["ok"], out
    assert out["result"]["pushed"] is False
    assert git(root, "show", "--name-only", "--format=", "HEAD") == "a.txt"
    msg = git(root, "log", "-1", "--format=%B")
    assert msg.splitlines()[0] == "Update a"
    assert gcp.ATTRIBUTION in msg
    assert "docs/b.md" in git(root, "status", "--porcelain")  # unrelated change left alone


def test_folder_path_covers_its_files(repo):
    root, _ = repo
    (root / "docs" / "b.md").write_text("changed\n")
    out = gcp.run(root, args("docs", "Update docs", push=False), gcp.RISK)
    assert out["result"]["ok"], out
    assert git(root, "show", "--name-only", "--format=", "HEAD") == "docs/b.md"


def test_refuses_when_unrelated_files_are_staged(repo):
    root, _ = repo
    (root / "a.txt").write_text("two\n")
    (root / "docs" / "b.md").write_text("changed\n")
    git(root, "add", "docs/b.md")
    head = git(root, "rev-parse", "HEAD")
    out = gcp.run(root, args("a.txt", push=False), gcp.RISK)
    assert out["status"] == "error" and out["error"] == "unrelated_staged_files"
    assert out["result"]["unrelated_staged"] == ["docs/b.md"]
    assert git(root, "rev-parse", "HEAD") == head  # nothing committed


@pytest.mark.parametrize("bad", ["", "   ", ".", "./", "../x", "/etc/passwd", "C:/x", "a.txt,,docs",
                                 "missing.txt"])
def test_rejects_unsafe_or_empty_paths(repo, bad):
    root, _ = repo
    (root / "a.txt").write_text("two\n")
    out = gcp.run(root, args(bad, push=False), gcp.RISK)
    assert out["status"] == "error" and out["error"] == "invalid_paths", (bad, out)
    assert git(root, "diff", "--cached", "--name-only") == ""


def test_rejects_missing_message_and_low_risk_allowance(repo):
    root, _ = repo
    (root / "a.txt").write_text("two\n")
    assert gcp.run(root, args("a.txt", "  "), gcp.RISK)["error"] == "invalid_message"
    out = gcp.run(root, args("a.txt"), gcp.RISK - 1)
    assert out["error"] == "risk_not_allowed"
    assert git(root, "diff", "--cached", "--name-only") == ""


def test_nothing_to_commit_when_named_paths_unchanged(repo):
    root, _ = repo
    out = gcp.run(root, args("a.txt", push=False), gcp.RISK)
    assert out["error"] == "nothing_to_commit"


def test_pushes_current_branch_to_origin(repo):
    root, origin = repo
    (root / "a.txt").write_text("two\n")
    out = gcp.run(root, args("a.txt"), gcp.RISK)
    assert out["status"] == "success" and out["result"]["pushed"] is True, out
    remote_head = subprocess.run(["git", "--git-dir", str(origin), "rev-parse", "main"],
                                 capture_output=True, text=True, check=True).stdout.strip()
    assert remote_head == out["result"]["commit"]


def test_failed_push_keeps_commit_and_reports_push_failed(repo):
    root, _ = repo
    git(root, "remote", "set-url", "origin", str(root / "does-not-exist.git"))
    (root / "a.txt").write_text("two\n")
    out = gcp.run(root, args("a.txt"), gcp.RISK)
    assert out["status"] == "error" and out["error"] == "push_failed"
    assert out["result"]["ok"] is False and out["result"]["detail"]
    assert out["result"]["commit"] == git(root, "rev-parse", "HEAD")  # commit remains
