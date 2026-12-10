"""Backend eligibility: why a backend can or cannot be selected, in one explicit status.

Pure function over the registry's ``describe()`` entry (plus optional measured resources). Loads nothing, runs
nothing. ``ready`` is the ONLY status that makes an AI backend selectable in the GUI; the worker-level
``allow_unvalidated`` gate in ``registry.select`` is independent and unchanged.

Statuses, in precedence order for AI backends:
  not_installed          the inference runtime (torch) is absent
  dependencies_missing   runtime present but required packages are missing
  weights_missing        no complete local model snapshot
  hardware_unavailable   no usable accelerator (e.g. no CUDA GPU)
  insufficient_resources a MEASURED resource is below the backend's declared requirement
  not_validated          everything is present but never validated on real hardware
  ready                  all of the above pass
Unmeasured resources are never treated as insufficient: unknown stays unknown.
"""
from __future__ import annotations

STATUSES = ("not_installed", "dependencies_missing", "weights_missing", "hardware_unavailable",
            "insufficient_resources", "not_validated", "ready")


def _check(checks: dict, key: str) -> tuple[bool | None, str]:
    c = checks.get(key)
    if not isinstance(c, dict):
        return None, ""
    return c.get("ok"), str(c.get("detail") or "")


def _insufficient(requirements: dict, resources: dict | None) -> str:
    if not requirements or not resources:
        return ""
    problems = []
    need_vram = requirements.get("min_vram_gib")
    gpus = resources.get("gpus")
    if need_vram and gpus:  # None/[] = not measured or no GPU; hardware check covers the latter
        best = max(g.get("vram_total_gib") or 0 for g in gpus)
        if best < need_vram:
            problems.append(f"GPU memory {best:g} GiB is below the {need_vram:g} GiB required")
    need_ram = requirements.get("min_ram_gib")
    ram = resources.get("system_ram_gib")
    if need_ram and ram is not None and ram < need_ram:
        problems.append(f"system RAM {ram:g} GiB is below the {need_ram:g} GiB required")
    return "; ".join(problems)


def evaluate(b: dict, resources: dict | None = None) -> dict:
    """Return ``{"status": str, "reason": str}`` for one ``describe()`` entry."""
    kind = b.get("kind")
    if kind == "dev":
        return {"status": "restricted", "reason": "Licence-uncleared dev model: never offered in the UI."}
    if kind == "remote":
        return {"status": "restricted",
                "reason": "Remote GPU needs explicit per-run authorization: not offered here."}
    if kind in ("classical", "test"):
        if b.get("available"):
            return {"status": "ready", "reason": ""}
        return {"status": "dependencies_missing", "reason": b.get("reason") or "Not available on this machine."}

    checks = b.get("checks") or {}
    ok, detail = _check(checks, "installed")
    if ok is False:
        return {"status": "not_installed", "reason": detail or "The inference runtime is not installed."}
    ok, detail = _check(checks, "dependencies")
    if ok is False:
        return {"status": "dependencies_missing", "reason": detail or "Required Python packages are missing."}
    ok, detail = _check(checks, "weights")
    if ok is False:
        return {"status": "weights_missing", "reason": detail or "Model weights are not present locally."}
    ok, detail = _check(checks, "hardware")
    if ok is False:
        return {"status": "hardware_unavailable", "reason": detail or "No compatible hardware."}
    why = _insufficient(b.get("requirements") or {}, resources)
    if why:
        return {"status": "insufficient_resources", "reason": why.capitalize() + "."}
    if not b.get("validated"):
        return {"status": "not_validated",
                "reason": "Not validated on real hardware: cannot be selected."}
    if not b.get("available"):
        # Worker says unavailable but reported no failing check (older worker or unknown cause).
        return {"status": "dependencies_missing", "reason": b.get("reason") or "Not available on this machine."}
    return {"status": "ready", "reason": ""}
