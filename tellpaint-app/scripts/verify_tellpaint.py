#!/usr/bin/env python3
"""Worktree-aware TellPaint verification runner.

Deterministic only: discovery, test execution, JUnit parsing and baseline comparison. No AI or API calls.

Usage:
  python scripts/verify_tellpaint.py --list
  python scripts/verify_tellpaint.py --profile engine
  python scripts/verify_tellpaint.py --profile protocol
  python scripts/verify_tellpaint.py --only worker_duplicate_job,protocol_duplicate_job
  python scripts/verify_tellpaint.py --profile full

Exit: 0 when no check FAILs (NOT AVAILABLE is not a failure), 1 otherwise.
Report: .verify/last_report.json (inside tellpaint-app of this worktree).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

SCHEMA = 2  # 2: provenance (full HEAD, dirty, untracked, source fingerprint) and paired JSON/Markdown reports
# Source inputs covered by the fingerprint, relative to tellpaint-app. .verify/ output is never an input.
FINGERPRINT_DIRS = ["engine", "worker", "desktop", "contracts", "tests", "scripts"]
ENGINE_TEST_SOURCE = "engine/tests/engine_tests.cpp"
APP = Path(__file__).resolve().parents[1]  # tellpaint-app of the current worktree
REPORT_DIR = APP / ".verify"
REPORT = REPORT_DIR / "last_report.json"
REPORT_MD = REPORT_DIR / "last_report.md"
PREVIOUS = REPORT_DIR / "previous_report.json"
BASELINE = REPORT_DIR / "last_green_baseline.json"
HISTORY = REPORT_DIR / "history"
HISTORY_KEEP = 10

# Each pytest check runs with `cwd` as the working directory; paths are relative to that cwd.
CHECKS = {
    # Engine: both binaries are rebuilt (docs/BUILD.md commands) whenever any source is newer than either one.
    # Tests run only against a binary proven fresh in this run, so PASS implies fresh.
    "engine_unit": {"component": "engine", "kind": "engine",
                    "binary": "engine/build/engine_tests.exe",
                    "sources": ["engine/src", "engine/tests"],
                    "builds": [
                        {"name": "engine_tests.exe", "cwd": "engine", "out": "build/engine_tests.exe",
                         "cmd": ["g++", "-std=c++20", "-Wall", "-Wextra", "tests/engine_tests.cpp",
                                 "-o", "build/engine_tests.exe"]},
                        {"name": "tellpaint-engine.exe", "cwd": "engine", "out": "build/tellpaint-engine.exe",
                         "cmd": ["g++", "-std=c++20", "-Wall", "-Wextra", "src/main.cpp",
                                 "-o", "build/tellpaint-engine.exe"]},
                    ]},
    "protocol_duplicate_job": {"component": "protocol", "kind": "pytest", "cwd": ".",
                               "paths": ["tests/test_protocol_duplicate_job.py"]},
    "worker_duplicate_job": {"component": "worker", "kind": "pytest", "cwd": "worker",
                             "paths": ["tests/test_worker_duplicate_job.py"]},
    "worker_all": {"component": "worker", "kind": "pytest", "cwd": "worker", "paths": ["tests"]},
    "desktop_all": {"component": "desktop", "kind": "pytest", "cwd": "desktop", "paths": ["tests"]},
    "contract": {"component": "contract", "kind": "pytest", "cwd": ".",
                 "paths": ["tests/test_contract_consistency.py"]},
    "root_integration": {"component": "root", "kind": "pytest", "cwd": ".",
                         "paths": ["tests/test_packaging.py", "tests/test_e2e_engine.py",
                                   "tests/test_vertical_slice_e2e.py", "tests/test_verify_tellpaint.py"]},
}

PROFILES = {
    "engine": ["engine_unit", "protocol_duplicate_job"],
    "protocol": ["protocol_duplicate_job", "worker_duplicate_job"],
    "worker": ["worker_all"],
    "desktop": ["desktop_all"],
    "contract": ["contract"],
    "root": ["root_integration"],
    "full": list(CHECKS),
}


def config_hash() -> str:
    """Identity of the verification configuration; baselines from another config are not comparable."""
    blob = json.dumps({"schema": SCHEMA, "checks": CHECKS}, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def git(*args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=APP, capture_output=True, text=True, timeout=30)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_bytes(*args: str) -> bytes:
    try:
        out = subprocess.run(["git", *args], cwd=APP, capture_output=True, timeout=60)
        return out.stdout if out.returncode == 0 else b""
    except (OSError, subprocess.TimeoutExpired):
        return b""


# Pathspec excluding verifier output: .verify/ is written by this script and never counts as dirty state.
OUTPUT_EXCLUDE = [":(exclude).verify"]


def source_fingerprint(untracked: list[str]) -> str:
    """Hash of HEAD plus the bytes of every tracked or untracked (non-ignored) file in FINGERPRINT_DIRS."""
    h = hashlib.sha256()
    h.update(git("rev-parse", "HEAD").encode())
    listed = git_bytes("ls-files", "-co", "--exclude-standard", "-z", "--", *FINGERPRINT_DIRS).decode()
    for rel in sorted(p for p in listed.split("\0") if p):
        h.update(b"\0file\0" + rel.replace("\\", "/").encode())
        path = APP / rel
        if path.is_file():
            h.update(path.read_bytes())
    h.update(b"\0untracked\0" + "\0".join(sorted(untracked)).encode())
    return h.hexdigest()[:32]


def source_state() -> dict:
    """Dirty state and untracked count, excluding .verify/ output. Dirty means any tracked change or untracked file."""
    lines = [ln for ln in git_bytes("status", "--porcelain", "--untracked-files=normal", "--", ".", *OUTPUT_EXCLUDE)
             .decode(errors="replace").splitlines() if ln.strip()]
    untracked = [ln[3:].strip().strip('"') for ln in lines if ln.startswith("??")]
    return {"dirty": bool(lines), "untracked_count": len(untracked), "untracked": untracked,
            "changed_entries": len(lines) - len(untracked)}


def worktree_identity() -> dict:
    top = git("rev-parse", "--show-toplevel")
    state = source_state()
    return {
        "app_dir": str(APP.resolve()),
        "git_toplevel": top,
        "git_common_dir": git("rev-parse", "--git-common-dir"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "head": git("rev-parse", "--short", "HEAD"),
        "head_full": git("rev-parse", "HEAD"),
        "dirty": state["dirty"],
        "untracked_count": state["untracked_count"],
        "changed_entries": state["changed_entries"],
        "source_fingerprint": source_fingerprint(state["untracked"]),
    }


def engine_assertion_count() -> int | None:
    """Static count of CHECK(...) macro uses in the engine test source. None when the source is absent."""
    src = APP / ENGINE_TEST_SOURCE
    if not src.is_file():
        return None
    return len(re.findall(r"\bCHECK\(", src.read_text(encoding="utf-8", errors="replace")))


def discover(check: dict) -> tuple[bool, str]:
    """Return (available, reason). Checks only that configured paths exist; never runs anything."""
    if check["kind"] == "engine":
        if not stale_reasons(check) or compiler_available(check):
            return True, ""
        return False, "engine binaries stale or missing and no compiler (g++) on PATH: " + "; ".join(stale_reasons(check))
    base = APP / check["cwd"]
    missing = [p for p in check["paths"] if not (base / p).exists()]
    if missing:
        return False, "configured test path(s) missing in this worktree: " + ", ".join(missing)
    return True, ""


def parse_junit(path: Path) -> list[dict]:
    tests = []
    if not path.exists():
        return tests
    for tc in ET.parse(path).getroot().iter("testcase"):
        ident = f"{tc.get('classname', '')}::{tc.get('name', '')}"
        status = "PASS"
        if tc.find("failure") is not None or tc.find("error") is not None:
            status = "FAIL"
        elif tc.find("skipped") is not None:
            status = "SKIP"
        tests.append({"id": ident, "status": status, "time": float(tc.get("time", 0) or 0)})
    return tests


def run_pytest(check: dict) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="verify_"))
    junit = tmp / "junit.xml"
    cwd = APP / check["cwd"]
    cmd = [sys.executable, "-m", "pytest", *check["paths"], "-q", "-p", "no:cacheprovider",
           f"--junitxml={junit}"]
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=3600)
    tests = parse_junit(junit)
    shutil.rmtree(tmp, ignore_errors=True)
    if not tests:
        status, reason = "FAIL", f"no test results produced (exit {proc.returncode}): {proc.stdout[-400:]}"
    elif proc.returncode == 0 and all(t["status"] != "FAIL" for t in tests):
        status, reason = "PASS", ""
    else:
        status, reason = "FAIL", f"exit {proc.returncode}; failing: " + ", ".join(
            t["id"] for t in tests if t["status"] == "FAIL")[:500]
    return {"status": status, "reason": reason, "tests": tests, "duration": round(time.time() - t0, 2)}


def compiler_available(check: dict) -> bool:
    return all(shutil.which(b["cmd"][0]) for b in check["builds"])


def stale_reasons(check: dict) -> list[str]:
    """Empty list means every engine binary exists and is at least as new as every engine source file."""
    sources = [p for d in check["sources"] for p in (APP / d).rglob("*") if p.is_file()]
    newest = max((p.stat().st_mtime for p in sources), default=0.0)
    reasons = []
    for b in check["builds"]:
        out = APP / b["cwd"] / b["out"]
        if not out.is_file():
            reasons.append(f"{b['name']} missing")
        elif out.stat().st_mtime < newest:
            reasons.append(f"{b['name']} older than engine sources")
    return reasons


def rebuild(check: dict) -> tuple[bool, str]:
    """Run every configured compile command. Returns (ok, compiler diagnostics on failure)."""
    for b in check["builds"]:
        try:
            (APP / b["cwd"] / b["out"]).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return False, f"{b['name']}: could not create output dir: {exc}"
        try:
            proc = subprocess.run(b["cmd"], cwd=APP / b["cwd"], capture_output=True, text=True, timeout=900)
        except OSError as exc:
            return False, f"{b['name']}: could not start compiler: {exc}"
        if proc.returncode != 0:
            diag = (proc.stderr + proc.stdout).strip()[-1500:]
            return False, f"{b['name']}: compiler exit {proc.returncode}\n{diag}"
    return True, ""


def run_engine(check: dict) -> dict:
    """Freshness first, then tests. A PASS can only come from a binary proven fresh in this run."""
    t0 = time.time()
    binary = APP / check["binary"]

    def result(status: str, reason: str, freshness: str, tests: list[dict] | None = None, sha: str = "") -> dict:
        return {"status": status, "reason": reason, "freshness": freshness, "tests": tests or [],
                "duration": round(time.time() - t0, 2), "binary_sha256": sha}

    stale = stale_reasons(check)
    rebuilt = False
    if stale:
        if not compiler_available(check):
            return result("NOT AVAILABLE", "stale or missing engine binaries and no compiler (g++): "
                          + "; ".join(stale), "stale")
        ok, diag = rebuild(check)
        if not ok:
            return result("FAIL", "engine rebuild failed before unit tests: " + diag, "rebuild_failed",
                          [{"id": "engine::rebuild", "status": "FAIL", "time": 0.0}])
        rebuilt = True
        still = stale_reasons(check)
        if still:
            return result("FAIL", "engine binaries still stale after rebuild: " + "; ".join(still), "stale")

    try:
        proc = subprocess.run([str(binary)], cwd=APP, capture_output=True, text=True, timeout=600)
    except OSError as exc:
        return result("FAIL", f"engine test binary could not run: {exc}", "rebuilt" if rebuilt else "fresh",
                      [{"id": f"{check['binary']}::engine_tests", "status": "FAIL", "time": 0.0}])
    ok = proc.returncode == 0
    test = {"id": f"{check['binary']}::engine_tests", "status": "PASS" if ok else "FAIL", "time": 0.0}
    reason = "" if ok else f"exit {proc.returncode}: {proc.stdout[-300:]}"
    sha = hashlib.sha256(binary.read_bytes()).hexdigest()[:16]
    return result("PASS" if ok else "FAIL", reason, "rebuilt" if rebuilt else "fresh", [test], sha)


def run_check(cid: str, check: dict) -> dict:
    rec = {"id": cid, "component": check["component"], "kind": check["kind"]}
    if check["kind"] == "engine":
        rec.update(run_engine(check))
        return rec
    available, reason = discover(check)
    if not available:
        rec.update(status="NOT AVAILABLE", reason=reason, tests=[], duration=0.0)
        return rec
    rec.update(run_pytest(check))
    return rec


def load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def compatible(report: dict | None, ident: dict) -> tuple[bool, str]:
    if not report:
        return False, "no report"
    if report.get("schema") != SCHEMA:
        return False, f"schema {report.get('schema')} != {SCHEMA}"
    if report.get("config_hash") != config_hash():
        return False, "verification configuration changed"
    if report.get("worktree", {}).get("git_common_dir") != ident["git_common_dir"] or \
       report.get("worktree", {}).get("app_dir") != ident["app_dir"]:
        return False, "report belongs to a different worktree"
    return True, ""


def failing(report: dict) -> set[str]:
    return {f"{c['id']}::{t['id']}" for c in report.get("checks", []) for t in c.get("tests", []) if t["status"] == "FAIL"}


def compare(current: dict, ident: dict) -> dict:
    """NEW and FIXED are only reported against a compatible reference. Otherwise they are withheld."""
    cur_fail = failing({"checks": current["checks"]})
    cur_pass = {f"{c['id']}::{t['id']}" for c in current["checks"] for t in c.get("tests", []) if t["status"] == "PASS"}
    base = load(BASELINE)
    prev = load(PREVIOUS)
    ok_base, why_base = compatible(base, ident)
    ok_prev, why_prev = compatible(prev, ident)
    out = {"baseline": {"file": str(BASELINE.name), "compatible": ok_base, "reason": why_base},
           "previous": {"file": str(PREVIOUS.name), "compatible": ok_prev, "reason": why_prev}}
    if ok_base:
        base_fail = failing(base)
        out["new"] = sorted(cur_fail - base_fail)
    else:
        out["new"] = None  # withheld: no compatible baseline
    if ok_prev:
        out["fixed"] = sorted(failing(prev) & cur_pass)
        out["still_failing"] = sorted(failing(prev) & cur_fail)
    else:
        out["fixed"] = None
        out["still_failing"] = None
    out["not_run"] = sorted(set(failing(base) if ok_base else set()) - cur_fail - cur_pass)
    return out


def archive_previous() -> None:
    """Archive the previous JSON and Markdown report together, as one history pair. Never touches the baseline."""
    old_json = REPORT
    if not old_json.is_file():
        return
    HISTORY.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    shutil.copyfile(old_json, HISTORY / f"report-{stamp}.json")
    if REPORT_MD.is_file():
        shutil.copyfile(REPORT_MD, HISTORY / f"report-{stamp}.md")
    shutil.copyfile(old_json, PREVIOUS)
    pairs = sorted(HISTORY.glob("report-*.json"))
    for old_file in pairs[:-HISTORY_KEEP]:
        old_file.unlink()
        (old_file.with_suffix(".md")).unlink(missing_ok=True)


def baseline_eligibility(report: dict) -> list[str]:
    """Reasons the baseline must NOT be updated. Empty list means eligible."""
    reasons = []
    if report["profile"] != "full":
        reasons.append(f"profile is {report['profile']}, not full")
    if report["counts"]["FAIL"]:
        reasons.append(f"{report['counts']['FAIL']} check(s) FAIL")
    if report["counts"]["NOT AVAILABLE"]:
        reasons.append(f"{report['counts']['NOT AVAILABLE']} check(s) NOT AVAILABLE")
    if report["engine"]["freshness"] not in ("fresh", "rebuilt"):
        reasons.append(f"engine freshness is {report['engine']['freshness']}")
    prov = report["provenance"]
    if prov["dirty"]:
        reasons.append("working tree is dirty")
    if prov["untracked_count"]:
        reasons.append(f"{prov['untracked_count']} untracked file(s)")
    return reasons


def render_markdown(report: dict) -> str:
    """Markdown view of the same report dict that is written as JSON. Nothing here adds facts."""
    p, e, b = report["provenance"], report["engine"], report["baseline"]
    lines = [
        "# TellPaint verification report", "",
        f"- Run timestamp: {report['generated_at']}",
        f"- Profile: {report['profile']}",
        f"- Result: {report['counts']['PASS']} PASS, {report['counts']['FAIL']} FAIL, "
        f"{report['counts']['NOT AVAILABLE']} NOT AVAILABLE",
        f"- HEAD: {p['head_full']}",
        f"- Branch: {p['branch']}",
        f"- Source fingerprint: {p['source_fingerprint']}",
        f"- Dirty: {'yes' if p['dirty'] else 'no'} ({p['changed_entries']} changed entries)",
        f"- Untracked files: {p['untracked_count']}",
        f"- Engine freshness: {e['freshness']} (static CHECK count: {e['assertion_count']})",
        f"- Baseline: {b['update']}",
        f"- Baseline comparison: {b['comparison']}", "",
        "## Checks", "", "| Check | Status | Tests | Reason |", "|---|---|---|---|",
    ]
    for c in report["checks"]:
        reason = (c.get("reason") or "").replace("|", "\\|").replace("\n", " ")[:160]
        lines.append(f"| {c['id']} | {c['status']} | {len(c.get('tests', []))} | {reason} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="full")
    ap.add_argument("--only", help="comma-separated check ids (overrides --profile)")
    ap.add_argument("--list", action="store_true", help="show checks and availability, run nothing")
    args = ap.parse_args()

    if args.list:
        for cid, check in CHECKS.items():
            ok, reason = discover(check)
            print(f"{cid:24} {check['component']:10} {'AVAILABLE' if ok else 'NOT AVAILABLE'} {reason}")
        return 0

    if args.only:
        ids = [x.strip() for x in args.only.split(",") if x.strip()]
        unknown = [x for x in ids if x not in CHECKS]
        if unknown:
            print("unknown check ids: " + ", ".join(unknown), file=sys.stderr)
            return 2
        profile = "custom"
    else:
        ids, profile = PROFILES[args.profile], args.profile

    ident = worktree_identity()
    checks = [run_check(cid, CHECKS[cid]) for cid in ids]
    engine_rec = next((c for c in checks if c["kind"] == "engine"), None)
    report = {
        "schema": SCHEMA,
        "config_hash": config_hash(),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "worktree": ident,
        "provenance": {k: ident[k] for k in ("head_full", "branch", "dirty", "untracked_count",
                                             "changed_entries", "source_fingerprint")},
        "python": sys.version.split()[0],
        "profile": profile,
        "engine": {
            "freshness": engine_rec.get("freshness", "not run") if engine_rec else "not run",
            "assertion_count": engine_assertion_count() if engine_rec else None,
        },
        "checks": checks,
        "counts": {s: sum(1 for c in checks if c["status"] == s) for s in ("PASS", "FAIL", "NOT AVAILABLE")},
    }
    report["comparison"] = compare(report, ident)
    reasons = baseline_eligibility(report)
    report["baseline"] = {
        "file": BASELINE.name,
        "update": "updated" if not reasons else "withheld: " + "; ".join(reasons),
        "comparison": "compared" if report["comparison"]["baseline"]["compatible"] else
                      "withheld: " + report["comparison"]["baseline"]["reason"],
    }

    # JSON and Markdown are rendered from the same dict, before either file is written.
    json_text = json.dumps(report, indent=2)
    md_text = render_markdown(report)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    archive_previous()
    REPORT.write_text(json_text, encoding="utf-8")
    REPORT_MD.write_text(md_text, encoding="utf-8")
    if not reasons:
        BASELINE.write_text(json_text, encoding="utf-8")

    for c in checks:
        print(f"{c['status']:14} {c['id']:24} {c.get('reason', '')}")
    print(f"baseline: {report['baseline']['update']}")
    print(f"report: {REPORT}")
    print(f"report: {REPORT_MD}")
    return 1 if report["counts"]["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
