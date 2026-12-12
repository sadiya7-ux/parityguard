"""Experiment runner, CLI, resume, budget gate, and median/range aggregation."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from ai_layer.budget import BudgetExceeded, BudgetTracker, estimate_calls
from ai_layer.config import (
    CALL_BUDGET,
    LIMITS,
    MODEL_EXTRACT,
    MODEL_MAIN,
    PROMPT_VERSION,
    REPO_ROOT,
    REQUEST_INTERVAL,
    RESULTS_DIR,
    RUNS_PER_ARM,
    get_api_key,
    get_request_interval,
    validate_model_id,
)
from ai_layer.gemini_client import FakeGeminiClient, GeminiClient, estimate_cost_inr
from ai_layer.guards import (
    HeldOutPromptData,
    load_heldout_ids_from_jsonl,
    load_heldout_prompt_data,
)
from ai_layer.run_arm import RESULTS_DIR_DRYRUN, run_arm
from ai_layer.schemas import ArmName, DiffReport, ModuleBundle

COMPLETE_STATUSES: frozenset[str] = frozenset(
    {"PARITY", "MISMATCH", "EXEC_ERROR", "UNVERIFIED", "UNSUPPORTED"}
)
INCOMPLETE_STATUSES: frozenset[str] = frozenset({"API_ERROR", "BUDGET_STOP"})


def median_min_max(values: list[float | int]) -> dict[str, float]:
    """Compute median, min, and max (never averages alone)."""
    if not values:
        return {"median": 0.0, "min": 0.0, "max": 0.0}
    nums = [float(v) for v in values]
    return {
        "median": round(float(statistics.median(nums)), 4),
        "min": round(min(nums), 4),
        "max": round(max(nums), 4),
    }


def _collect_cbl_files(root: Path, *, recursive: bool) -> list[Path]:
    """Collect unique .cbl files under `root`, deduplicated by normalized case-insensitive path."""
    candidates = root.rglob("*") if recursive else root.iterdir()
    by_key: dict[str, Path] = {}
    for path in candidates:
        if path.is_file() and path.suffix.lower() == ".cbl":
            key = os.path.normpath(str(path.resolve())).casefold()
            by_key.setdefault(key, path)
    return sorted(by_key.values(), key=lambda p: (str(p).casefold(), str(p)))


def _discover_bundles_from_input(
    input_path: Path,
    module_filter: str | None = None,
) -> list[ModuleBundle]:
    """Discover real ModuleBundles using cobc preprocessing and MODULE_SPECS."""
    from ai_layer.ingest import build_real_module_bundle
    from cobol.schemas import COPYBOOK_DIR

    cbl_files: list[Path] = []
    extra_copybook_dirs: list[Path] = [COPYBOOK_DIR]
    zip_temp: tempfile.TemporaryDirectory[str] | None = None
    if input_path.is_file() and input_path.suffix.lower() == ".zip":
        zip_temp = tempfile.TemporaryDirectory(prefix="pg_zip_")
        tmp_dir = Path(zip_temp.name)
        with zipfile.ZipFile(input_path, "r") as zf:
            zf.extractall(tmp_dir)
        cbl_files = _collect_cbl_files(tmp_dir, recursive=True)
        extra_copybook_dirs.insert(0, tmp_dir)
    elif input_path.is_file():
        cbl_files = [input_path]
        extra_copybook_dirs.insert(0, input_path.parent)
    elif input_path.is_dir():
        cbl_files = _collect_cbl_files(input_path, recursive=False)
        extra_copybook_dirs.insert(0, input_path)
    else:
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    bundles: list[ModuleBundle] = []
    try:
        for cbl in cbl_files:
            b = build_real_module_bundle(cbl, copybook_dirs=extra_copybook_dirs)
            if module_filter and b.module_name.upper() != module_filter.strip().upper():
                continue
            bundles.append(b)
    finally:
        if zip_temp is not None:
            zip_temp.cleanup()
    return bundles


def _dryrun_offline_verifier(py_file: Path, module: str) -> DiffReport:
    """Offline dry-run verifier stub returning fixture mode (never claims real PARITY)."""
    return DiffReport(
        module=module,
        parity=True,
        total_fields_checked=1,
        field_mismatches=0,
        execution_ok=py_file.exists(),
        verifier_mode="fixture",
        diffs=[],
    )


def _load_hint(module_name: str, hints_dir: Path | None = None) -> tuple[str | None, str | None]:
    base = hints_dir or (REPO_ROOT / "hints")
    hint_path = base / f"{module_name}.md"
    if hint_path.exists():
        return hint_path.read_text(encoding="utf-8"), str(hint_path)
    return None, None


def _should_skip_resume(run_dir: Path, *, resume: bool, force: bool) -> dict[str, Any] | None:
    if force or not resume:
        return None
    meta_path = run_dir / "run_meta.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("status") in COMPLETE_STATUSES:
        return meta
    return None


def aggregate_runs(
    runs_meta: list[dict[str, Any]],
    *,
    base_dir: Path,
    dry_run: bool,
) -> dict[str, Any]:
    """Aggregate run_meta records by arm with median/(min,max) and failed run paths."""
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for m in runs_meta:
        by_arm.setdefault(m["arm"], []).append(m)

    arm_summaries: dict[str, Any] = {}
    for arm_name, items in sorted(by_arm.items()):
        total = len(items)
        status_counts: dict[str, int] = {}
        failed_run_paths: list[str] = []
        unsupported_modules: set[str] = set()
        verified_modules: set[str] = set()
        invalid_citations_count = 0

        for m in items:
            st = str(m["status"])
            status_counts[st] = status_counts.get(st, 0) + 1
            invalid_citations_count += int(m.get("invalid_citations", 0))
            if st == "PARITY":
                verified_modules.add(m["module"])
            else:
                failed_run_paths.append(str(base_dir / m["module"] / m["arm"] / f"run_{m['run_idx']}"))
            if st == "UNSUPPORTED":
                unsupported_modules.add(m["module"])

        parity_count = status_counts.get("PARITY", 0)
        arm_summaries[arm_name] = {
            "total_runs": total,
            "parity_rate": round(parity_count / total, 4) if total else 0.0,
            "modules_fully_verified": len(verified_modules),
            "time_s": median_min_max([m["wall_time_s"] for m in items]),
            "tokens_total": median_min_max([m["tokens_total"] for m in items]),
            "cost_inr": median_min_max([m["cost_inr"] for m in items]),
            "repair_attempts": median_min_max([m["repair_attempts"] for m in items]),
            "status_counts": status_counts,
            "unsupported_modules": sorted(unsupported_modules),
            "invalid_citations_count": invalid_citations_count,
            "failed_run_paths": failed_run_paths,
        }

    return {
        "DRY_RUN": dry_run,
        "arms": arm_summaries,
    }


def _render_summary_md(title: str, summary: dict[str, Any]) -> str:
    lines = [f"# {title}", ""]
    if summary.get("DRY_RUN"):
        lines.extend(["**DRY_RUN: true** (synthetic offline results; not real Gemini/COBOL parity)", ""])
    lines.append("| Arm | Runs | Parity Rate | Verified Modules | Time s (med / min / max) | Tokens (med / min / max) | Cost INR (med / min / max) | Invalid Citations |")
    lines.append("| :--- | ---: | ---: | ---: | :--- | :--- | :--- | ---: |")
    for arm_name, stats in summary.get("arms", {}).items():
        t = stats["time_s"]
        tok = stats["tokens_total"]
        c = stats["cost_inr"]
        lines.append(
            f"| {arm_name} | {stats['total_runs']} | {stats['parity_rate']:.2%} | "
            f"{stats['modules_fully_verified']} | "
            f"{t['median']} ({t['min']}..{t['max']}) | "
            f"{tok['median']} ({tok['min']}..{tok['max']}) | "
            f"{c['median']} ({c['min']}..{c['max']}) | "
            f"{stats['invalid_citations_count']} |"
        )
    lines.append("")
    for arm_name, stats in summary.get("arms", {}).items():
        lines.append(f"## Arm {arm_name} Statuses & Failures")
        lines.append(f"- Status counts: `{json.dumps(stats['status_counts'])}`")
        if stats["unsupported_modules"]:
            lines.append(f"- Unsupported modules: {', '.join(stats['unsupported_modules'])}")
        if stats["failed_run_paths"]:
            lines.append("- Failed runs:")
            for p in stats["failed_run_paths"]:
                lines.append(f"  - `{p}`")
        lines.append("")
    return "\n".join(lines)


def run_experiments(
    input_path: str | Path,
    module: str | None = None,
    arm: str = "C",
    runs: int = RUNS_PER_ARM,
    *,
    dry_run: bool = False,
    live: bool = False,
    smoke: bool = False,
    resume: bool = False,
    use_hints: bool = False,
    yes: bool = False,
    force: bool = False,
    client: Any = None,
    verifier: Callable[[Path, str], DiffReport] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    output_root: Path | None = None,
    call_budget: int = CALL_BUDGET,
    max_calls_per_run: int | None = None,
    hints_dir: Path | None = None,
    confirm_fn: Callable[[str], str] = input,
    allow_empty_heldout_for_tests: bool = False,
) -> dict[str, Any]:
    """Run experiments across discovered modules, arms, and runs with budget & resume."""
    if dry_run and smoke:
        raise ValueError("Cannot combine --dry-run and --smoke.")
    if dry_run and live:
        raise ValueError("Cannot combine --dry-run and --live.")
    if max_calls_per_run is not None and max_calls_per_run < 0:
        raise ValueError("max_calls_per_run must be non-negative.")

    arms: list[ArmName] = ["A", "B", "C"] if arm.strip().upper() == "ALL" else [arm.strip().upper()]  # type: ignore[list-item]
    bundles = _discover_bundles_from_input(Path(input_path), module_filter=module)
    if not bundles:
        raise ValueError(f"No matching COBOL modules found in {input_path} (module={module!r}).")

    base_dir = output_root or (RESULTS_DIR_DRYRUN if dry_run else RESULTS_DIR)
    base_dir.mkdir(parents=True, exist_ok=True)
    budget_tracker = BudgetTracker(
        base_dir / "budget.json",
        call_budget=call_budget,
        dry_run=dry_run,
        run_call_cap=max_calls_per_run,
    )

    if smoke:
        if not module or len(bundles) != 1 or arms != ["A"] or runs != 1:
            raise ValueError("--smoke requires exactly 1 --module, --arm A, and --runs 1.")
        validated_model = validate_model_id(MODEL_MAIN)
        _ = get_api_key()
        if budget_tracker.remaining_calls < 1:
            raise BudgetExceeded(
                f"Insufficient budget for --smoke: remaining_calls={budget_tracker.remaining_calls}"
            )
        if budget_tracker.remaining_daily_calls(validated_model) == 0:
            raise BudgetExceeded(
                f"Daily RPD exhausted for model={validated_model!r}; smoke call blocked."
            )
        est_tokens = max(1, len(bundles[0].numbered_source) // 4) + 500
        est_cost = estimate_cost_inr(validated_model, est_tokens, 1000)
        print(
            f"[ParityGuard SMOKE] module={bundles[0].module_name} arm=A runs=1 "
            f"model={validated_model} est_cost_inr={est_cost} "
            f"remaining_budget={budget_tracker.remaining_calls}"
        )
        reply = confirm_fn("Type SMOKE to execute 1 real Gemini call: ").strip()
        if reply != "SMOKE":
            raise RuntimeError("Smoke run aborted: explicit confirmation 'SMOKE' was not entered.")

    est = estimate_calls(bundles, arms, runs)
    print(f"[ParityGuard] Estimated max Gemini calls: {est} (budget={call_budget}, dry_run={dry_run})")
    if est > call_budget and not yes:
        raise BudgetExceeded(
            f"Estimated calls ({est}) exceed CALL_BUDGET ({call_budget}). Re-run with --yes to proceed."
        )

    active_client = client
    if active_client is None:
        active_client = (
            FakeGeminiClient(log_path=base_dir / "call_log.jsonl")
            if dry_run
            else GeminiClient(
                log_path=base_dir / "call_log.jsonl",
                **({"max_retries": 0} if smoke else {}),
            )
        )
    active_verifier = verifier or (_dryrun_offline_verifier if dry_run else None)
    active_sleep = sleep_fn if sleep_fn is not None else (None if dry_run else time.sleep)

    all_metas: list[dict[str, Any]] = []
    stop_reason: str | None = None
    for bundle in bundles:
        hint_text, hint_file = _load_hint(bundle.module_name, hints_dir=hints_dir) if use_hints else (None, None)
        heldout_ids = load_heldout_ids_from_jsonl(
            REPO_ROOT / "data" / "inputs" / f"{bundle.module_name}.jsonl",
            allow_empty_for_tests=allow_empty_heldout_for_tests,
        ) if (REPO_ROOT / "data" / "inputs" / f"{bundle.module_name}.jsonl").is_file() else []
        heldout_prompt_data: HeldOutPromptData | None = None
        heldout_output_path: str | None = None
        inputs_path = REPO_ROOT / "data" / "inputs" / f"{bundle.module_name}.jsonl"
        if inputs_path.is_file():
            from cobol.runner import run_cobol
            from cobol.schemas import SUPPORTED_MODULES

            if bundle.module_name in SUPPORTED_MODULES:
                heldout_output_path = run_cobol(
                    bundle.module_name, str(inputs_path.relative_to(REPO_ROOT))
                )
                heldout_prompt_data = load_heldout_prompt_data(
                    inputs_path, REPO_ROOT / heldout_output_path
                )
                heldout_ids = list(heldout_prompt_data.ids)
            elif not allow_empty_heldout_for_tests:
                raise ValueError(
                    f"No COBOL output source available for held-out prompt guard: {bundle.module_name}"
                )
        module_metas: list[dict[str, Any]] = []
        for arm_name in arms:
            if stop_reason is not None:
                break
            for run_idx in range(1, runs + 1):
                run_dir = base_dir / bundle.module_name / arm_name / f"run_{run_idx}" / PROMPT_VERSION
                skipped = _should_skip_resume(run_dir, resume=resume, force=force)
                if skipped is not None:
                    module_metas.append(skipped)
                    continue
                budget_tracker.begin_run()
                meta = run_arm(
                    bundle,
                    arm_name,
                    run_idx,
                    active_client,
                    active_verifier,
                    output_root=base_dir,
                    budget_tracker=budget_tracker,
                    dry_run=dry_run,
                    use_hints=use_hints,
                    hint_text=hint_text,
                    hint_file=hint_file,
                    sleep_fn=active_sleep,
                    heldout_ids=heldout_ids,
                    heldout_prompt_data=heldout_prompt_data,
                    heldout_cobol_output_path=heldout_output_path,
                    allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
                )
                module_metas.append(meta)
                details = meta.get("failure_details") or {}
                error_type = details.get("error_type")
                error_message = str(details.get("message", ""))
                if error_type == "DailyQuotaExceeded" or "Daily RPD exhausted" in error_message:
                    stop_reason = "daily_quota_exceeded"
                    break
                if meta.get("status") in {"API_ERROR", "EXEC_ERROR"}:
                    stop_reason = f"{str(meta['status']).lower()}:{error_type or 'unexpected_error'}"
                    break
                if budget_tracker.remaining_calls == 0:
                    stop_reason = "global_call_budget_exhausted"
                    break

        mod_summary = aggregate_runs(module_metas, base_dir=base_dir, dry_run=dry_run)
        mod_dir = base_dir / bundle.module_name
        mod_dir.mkdir(parents=True, exist_ok=True)
        (mod_dir / "summary.json").write_text(json.dumps(mod_summary, indent=2) + "\n", encoding="utf-8")
        (mod_dir / "summary.md").write_text(
            _render_summary_md(f"Summary: {bundle.module_name}", mod_summary), encoding="utf-8"
        )
        all_metas.extend(module_metas)
        if stop_reason is not None:
            break

    overall_summary = aggregate_runs(all_metas, base_dir=base_dir, dry_run=dry_run)
    if stop_reason is not None:
        overall_summary["stop_reason"] = stop_reason
    (base_dir / "summary.json").write_text(json.dumps(overall_summary, indent=2) + "\n", encoding="utf-8")
    (base_dir / "summary.md").write_text(
        _render_summary_md("ParityGuard Experiment Summary", overall_summary), encoding="utf-8"
    )
    return overall_summary


def run_preflight(
    *,
    budget_path: Path | None = None,
    inputs_dir: Path | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Run offline pre-flight diagnostics without making any Gemini API calls."""
    from cobol.schemas import SUPPORTED_MODULES

    extract_ok = not (not MODEL_EXTRACT or MODEL_EXTRACT.upper().startswith("TODO"))
    main_ok = not (not MODEL_MAIN or MODEL_MAIN.upper().startswith("TODO"))

    limits_status: dict[str, str] = {}
    for m_id in (MODEL_EXTRACT, MODEL_MAIN):
        is_placeholder = m_id.upper().startswith("TODO") or m_id not in LIMITS
        limits_status[m_id] = "placeholder" if is_placeholder else "filled"
    limits_ok = all(v == "filled" for v in limits_status.values())

    bpath = budget_path or (RESULTS_DIR / "budget.json")
    if bpath.exists():
        bdata = json.loads(bpath.read_text(encoding="utf-8"))
        remaining_budget = max(0, int(bdata.get("call_budget", CALL_BUDGET)) - int(bdata.get("used_calls", 0)))
    else:
        remaining_budget = CALL_BUDGET

    cobc_path = shutil.which("cobc")
    in_dir = inputs_dir or (REPO_ROOT / "data" / "inputs")
    inputs_present = {mod: (in_dir / f"{mod}.jsonl").exists() for mod in SUPPORTED_MODULES}

    passed = extract_ok and main_ok and limits_ok and remaining_budget > 0 and bool(cobc_path) and all(inputs_present.values())
    report = {
        "model_extract": {"id": MODEL_EXTRACT, "status": "configured" if extract_ok else "TODO"},
        "model_main": {"id": MODEL_MAIN, "status": "configured" if main_ok else "TODO"},
        "limits": limits_status,
        "request_interval_s": get_request_interval(MODEL_MAIN) if main_ok else REQUEST_INTERVAL,
        "remaining_budget": remaining_budget,
        "cobc_available": bool(cobc_path),
        "cobc_path": cobc_path,
        "data_inputs": inputs_present,
        "status": "PASS" if passed else "FAIL",
    }

    print(f"MODEL_EXTRACT: {MODEL_EXTRACT} ({report['model_extract']['status']})")
    print(f"MODEL_MAIN:    {MODEL_MAIN} ({report['model_main']['status']})")
    print(f"LIMITS:        {json.dumps(limits_status)}")
    print(f"REQUEST_INTERVAL: {report['request_interval_s']}s")
    print(f"REMAINING_BUDGET: {remaining_budget}")
    print(f"COBC:          {cobc_path or 'MISSING'}")
    print(f"DATA_INPUTS:   {json.dumps(inputs_present)}")
    print(f"PREFLIGHT:     {report['status']}")
    return passed, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ParityGuard AI layer experiment runner.")
    parser.add_argument("--preflight", action="store_true", help="Print offline pre-flight check and exit")
    parser.add_argument("--input", required=False, help="Path to .cbl file, directory, or .zip archive")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--module", default=None, help="Specific PROGRAM-ID to run")
    group.add_argument("--all", action="store_true", help="Run all discovered modules")
    parser.add_argument("--arm", choices=["A", "B", "C", "ALL"], default="C", help="Experiment arm")
    parser.add_argument("--runs", type=int, default=RUNS_PER_ARM, help="Independent runs per arm")
    parser.add_argument("--dry-run", action="store_true", help="Run offline with FakeGeminiClient into dry-run dir")
    parser.add_argument("--live", action="store_true", help="Use Gemini for real model calls")
    parser.add_argument(
        "--max-calls-per-run",
        type=int,
        help="Maximum real Gemini API attempts reserved by any one run",
    )
    parser.add_argument("--smoke", action="store_true", help="Execute 1 real Gemini call (arm A, 1 module, 1 run)")
    parser.add_argument("--resume", action="store_true", help="Skip completed runs; rerun API_ERROR/BUDGET_STOP")
    parser.add_argument("--use-hints", action="store_true", help="Apply hints/<PROGRAM-ID>.md equally to all arms")
    parser.add_argument("--yes", action="store_true", help="Confirm if estimated calls exceed CALL_BUDGET")
    parser.add_argument("--force", action="store_true", help="Rerun even completed runs")
    args = parser.parse_args(argv)

    if args.preflight:
        passed, _ = run_preflight()
        return 0 if passed else 1

    if not args.input:
        parser.error("--input is required unless --preflight is specified.")

    summary = run_experiments(
        args.input,
        module=None if args.all else args.module,
        arm=args.arm,
        runs=args.runs,
        dry_run=args.dry_run,
        live=args.live,
        smoke=args.smoke,
        resume=args.resume,
        use_hints=args.use_hints,
        yes=args.yes,
        force=args.force,
        max_calls_per_run=args.max_calls_per_run,
    )
    return 1 if summary.get("stop_reason") else 0


if __name__ == "__main__":
    raise SystemExit(main())
