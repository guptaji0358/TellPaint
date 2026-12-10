"""Statuses, check registry and report rendering of the GPU validation. Standard library only (kernel and host)."""
from __future__ import annotations

PASSED, FAILED, WARNING, NOT_PERFORMED = "passed", "failed", "warning", "not_performed"
KIND = "tellpaint-gpu-validation"
REPORT_JSON, REPORT_TXT, LOG_NAME = "validation_report.json", "validation_report.txt", "validation.log"
EXIT_OK, EXIT_FAILED, EXIT_ERROR, EXIT_INCOMPLETE = 0, 1, 2, 3

# (id, section, critical). Every check is in the report from the start, so a killed session shows what never ran.
CHECKS = (
    ("python", "environment", True), ("operating_system", "environment", False), ("system_ram", "environment", False),
    ("disk_space", "environment", True),
    ("gpu_present", "gpu", True), ("cuda_available", "gpu", True), ("torch_cuda_compatibility", "gpu", True),
    ("accelerator_type", "gpu", True), ("gpu_memory", "gpu", True), ("cuda_libraries", "gpu", True),
    ("dataset_located", "dataset", True), ("directory_structure", "dataset", True), ("model_manifest", "dataset", True),
    ("file_inventory", "dataset", True), ("duplicate_files", "dataset", True), ("file_sizes", "dataset", True),
    ("file_sha256", "dataset", True),
    ("offline_install", "dependencies", True), ("wheel_lock", "dependencies", True),
    ("dependency_versions", "dependencies", True), ("imports", "dependencies", True),
    ("component_paths", "prerequisites", True), ("component_configs", "prerequisites", True),
    ("tokenizer_scheduler", "prerequisites", True), ("precision", "prerequisites", True),
    ("memory_estimate", "prerequisites", True),
)
SECTIONS = ("environment", "gpu", "dataset", "dependencies", "prerequisites")


def new_checks() -> dict[str, dict]:
    return {cid: {"id": cid, "section": sec, "critical": crit, "status": NOT_PERFORMED, "detail": "not run"}
            for cid, sec, crit in CHECKS}


def combine(checks: list[dict]) -> str:
    """Status of a group: any failure wins, then anything not run, then warnings."""
    states = [c["status"] for c in checks if c["critical"] or c["status"] != NOT_PERFORMED]
    if any(c["status"] == FAILED and c["critical"] for c in checks):
        return FAILED
    if NOT_PERFORMED in states:
        return NOT_PERFORMED
    return WARNING if {WARNING, FAILED} & set(states) else PASSED


def finalize(rep: dict, checks: dict[str, dict], completed: bool) -> dict:
    """Fill in overall status, the four separate milestones, warnings, blockers and the exit code."""
    rows = list(checks.values())

    def group(*sections: str) -> str:
        return combine([c for c in rows if c["section"] in sections])

    overall = combine(rows)
    rep.update(
        checks=rows, overall_status=overall, complete=completed,
        sections={s: group(s) for s in SECTIONS},
        milestones={
            "script_execution": PASSED if completed else NOT_PERFORMED,
            "dataset_integrity": group("dataset"),
            "environment_compatibility": group("environment", "gpu", "dependencies", "prerequisites"),
            "inference_readiness": NOT_PERFORMED,  # nothing here loads the model or generates: never claimed
        },
        warnings=[f"{c['id']}: {c['detail']}" for c in rows
                  if c["status"] == WARNING or (c["status"] == FAILED and not c["critical"])],
        blockers=[f"{c['id']}: {c['detail']}" for c in rows
                  if c["critical"] and c["status"] in (FAILED, NOT_PERFORMED)],
        exit_code=EXIT_FAILED if overall == FAILED else EXIT_INCOMPLETE if not completed or overall == NOT_PERFORMED
        else EXIT_OK,
        inference_run=False, weights_loaded=False, model_ready=False)
    return rep


def render_text(rep: dict) -> str:
    ds, env, gpu = rep.get("dataset", {}), rep.get("environment", {}), rep.get("gpu", {})
    out = ["TellPaint GPU environment and model integrity validation",
           f"started {rep.get('timestamp_utc')}  duration {rep.get('duration_s')} s  run {rep.get('run_id') or '-'}",
           f"OVERALL: {rep['overall_status']}  (exit code {rep['exit_code']})", "", "Milestones (independent of each other)"]
    out += [f"  {k:<28}{v}" for k, v in rep["milestones"].items()]
    out += ["  inference readiness is never established here: no model is loaded and nothing is generated", "",
            f"Environment: Python {env.get('python')} on {env.get('platform')}; CPUs {env.get('cpu_count')}; "
            f"RAM {env.get('ram_gib')} GiB ({env.get('ram_available_gib')} available); disk free {env.get('disk_free_gib')}",
            f"GPU: torch {gpu.get('torch')} (CUDA {gpu.get('torch_cuda')}); devices " + (", ".join(
                f"{g['name']} {g['vram_total_gib']} GiB ({g['vram_free_gib']} free)" for g in gpu.get("gpus", [])) or "none"),
            f"Dataset: {ds.get('repo_id')} @ {ds.get('revision')}",
            f"  path {ds.get('path')}; files expected {ds.get('expected_file_count')}, found "
            f"{ds.get('discovered_file_count')}, sha256 verified {ds.get('verified_file_count')}", ""]
    for section in SECTIONS:
        out.append(f"[{section}] {rep['sections'][section]}")
        out += [f"  {c['status']:<14}{c['id']}: {c['detail']}" for c in rep["checks"] if c["section"] == section]
    if rep.get("files"):
        out += ["", "Files (status, bytes, sha256, name)"]
        out += [f"  {f['status']:<14}{f.get('size')!s:>11}  {f.get('sha256') or '-':<64}  {f['name']}" for f in rep["files"]]
    for title, key in (("Warnings", "warnings"), ("Blockers", "blockers")):
        out += ["", f"{title}: {len(rep[key])}"] + [f"  {x}" for x in rep[key]]
    return "\n".join(out) + "\n"
