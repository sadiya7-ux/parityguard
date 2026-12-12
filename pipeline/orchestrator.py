"""End-to-end verification orchestration and CONTRACT.md result summaries."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ai_layer.config import PROMPT_VERSION, RESULTS_DIR
from ai_layer.guards import load_heldout_prompt_data
from cobol.diff import diff_outputs, split_diff_summary
from cobol.runner import run_cobol
from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES
from pipeline.sandbox import run_python

if TYPE_CHECKING:
    from ai_layer.budget import BudgetTracker


class Orchestrator:
    """Reusable pipeline entry point for CLI and tests."""

    def run(
        self,
        cbl_path: str | Path,
        arm: str = "C",
        run: int = 1,
        *,
        client: Any = None,
        candidate: str | Path | None = None,
        ai_layer_results_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        return run_pipeline(
            cbl_path,
            arm=arm,
            run=run,
            client=client,
            candidate=candidate,
            ai_layer_results_dir=ai_layer_results_dir,
        )


def _reason_from_diffs(summary: dict[str, Any], execution_ok: bool) -> tuple[str, str]:
    if not execution_ok:
        return "UNVERIFIED", "compile_error"
    if summary.get("parity"):
        if int(summary.get("heldout_field_mismatches", 0)) == 0:
            return "VERIFIED", "heldout_pass"
        return "UNVERIFIED", "heldout_fail"
    if int(summary.get("heldout_field_mismatches", 0)) > 0:
        return "UNVERIFIED", "heldout_fail"
    return "UNVERIFIED", "repair_exhausted"


def status_for_result(
    *,
    dry_run: bool,
    client: str,
    gemini_calls: int,
    verifier_mode: str,
    execution_ok: bool,
    summary: dict[str, Any],
) -> tuple[str, str]:
    """Map verification outcome to the public CONTRACT.md status."""
    if dry_run or client != "gemini" or gemini_calls <= 0 or verifier_mode != "real":
        if execution_ok and summary.get("parity") and int(summary.get("heldout_field_mismatches", 0)) == 0:
            return "DRY_RUN_PARITY", "heldout_pass"
        if not execution_ok:
            return "DRY_RUN_UNVERIFIED", "compile_error"
        if int(summary.get("heldout_field_mismatches", 0)) > 0:
            return "DRY_RUN_UNVERIFIED", "heldout_fail"
        return "DRY_RUN_UNVERIFIED", "repair_exhausted"

    status, reason = _reason_from_diffs(summary, execution_ok)
    return ("VERIFIED" if status == "VERIFIED" else "UNVERIFIED"), reason


def _reference_candidate(module: str) -> Path:
    candidates = {
        "CBACT04C": REPO_ROOT / "cobol" / "reference" / "cbact04c_ref.py",
        "CBTRN02C": REPO_ROOT / "cobol" / "reference" / "cbtrn02c_ref.py",
        "CBTRN03C": REPO_ROOT / "cobol" / "reference" / "cbtrn03c_ref.py",
    }
    path = candidates.get(module)
    if path is None or not path.is_file():
        raise RuntimeError(f"No reference candidate for module {module}")
    return path


def _read_final_diff(run_dir: Path) -> dict[str, Any] | None:
    diff_path = run_dir / "diff_final.json"
    if not diff_path.is_file():
        return None
    return json.loads(diff_path.read_text(encoding="utf-8"))


def _copy_candidate(
    run_dir: Path,
    module: str,
    arm: str,
    work_dir: str | Path | None,
) -> Path | None:
    source = run_dir / "code_final.py"
    if not source.is_file():
        source = run_dir / "code_v1.py"
    if not source.is_file():
        return None
    candidate_dir = Path(work_dir) if work_dir is not None else REPO_ROOT / "data" / "work"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    candidate_path = candidate_dir / f"{module}_{arm}_candidate.py"
    candidate_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return candidate_path


def run_pipeline(
    cbl_path: str | Path,
    arm: str = "C",
    run: int = 1,
    *,
    client: Any = None,
    candidate: str | Path | None = None,
    budget_tracker: BudgetTracker | None = None,
    results_dir: str | Path | None = None,
    work_dir: str | Path | None = None,
    ai_layer_results_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run COBOL and a Python candidate, producing one CONTRACT.md summary."""
    from ai_layer.gemini_client import FakeGeminiClient

    dry_run = client is None or isinstance(client, FakeGeminiClient)
    client_kind = "fake" if isinstance(client, FakeGeminiClient) else ("gemini" if client is not None else "fake")
    model_id = ""
    gemini_calls = 0
    verifier_mode = "fixture"
    run_meta: dict[str, Any] | None = None
    field_diffs: dict[str, int] | None = None
    budget_used_before = budget_tracker.used_calls if budget_tracker is not None else 0

    path = Path(cbl_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    module = path.stem.upper()
    if module not in SUPPORTED_MODULES:
        raise ValueError(f"Unsupported module '{module}'. Supported: {SUPPORTED_MODULES}")

    arm_name = arm.strip().upper()
    if arm_name not in {"A", "B", "C"}:
        raise ValueError("arm must be A, B, or C")

    inputs = REPO_ROOT / "data" / "inputs" / f"{module}.jsonl"
    if not inputs.is_file():
        raise FileNotFoundError(f"Test inputs not found: {inputs}")

    started = time.monotonic()
    cobol_out = run_cobol(module, str(inputs.relative_to(REPO_ROOT)))

    if client is not None:
        from ai_layer.guards import load_heldout_ids_from_jsonl
        from ai_layer.ingest import build_real_module_bundle
        from ai_layer.run_arm import run_arm

        bundle = build_real_module_bundle(path)
        heldout_ids = load_heldout_ids_from_jsonl(inputs)
        heldout_prompt_data = load_heldout_prompt_data(
            inputs,
            (REPO_ROOT / cobol_out) if not Path(cobol_out).is_absolute() else cobol_out,
        )
        artifact_root = (
            Path(ai_layer_results_dir)
            if ai_layer_results_dir is not None
            else (RESULTS_DIR if client_kind == "gemini" else None)
        )

        def execute_arm(output_root: Path) -> dict[str, Any]:
            return run_arm(
                bundle,
                arm_name,
                int(run),
                client,
                output_root=output_root,
                budget_tracker=budget_tracker,
                dry_run=dry_run,
                heldout_ids=heldout_ids,
                heldout_prompt_data=heldout_prompt_data,
                heldout_cobol_output_path=cobol_out,
            )

        if artifact_root is None:
            with tempfile.TemporaryDirectory(prefix="pg-orchestrator-") as tmp:
                run_meta = execute_arm(Path(tmp))
                run_dir = Path(tmp) / module / arm_name / f"run_{int(run)}" / PROMPT_VERSION
                diff_data = _read_final_diff(run_dir)
                py_candidate = _copy_candidate(run_dir, module, arm_name, work_dir)
                candidate_persisted = py_candidate is not None
        else:
            run_meta = execute_arm(artifact_root)
            run_dir = artifact_root / module / arm_name / f"run_{int(run)}" / PROMPT_VERSION
            diff_data = _read_final_diff(run_dir)
            py_candidate = _copy_candidate(run_dir, module, arm_name, work_dir)
            candidate_persisted = py_candidate is not None
        gemini_calls = int(run_meta.get("gemini_calls", 0))
        verifier_mode = str(run_meta.get("verifier_mode", "fixture"))
        model_ids = run_meta.get("model_ids") or {}
        model_id = str(model_ids.get("main", ""))
        if not candidate_persisted:
            py_candidate = _reference_candidate(module)
        if diff_data is not None:
            field_diffs = {
                key: int(diff_data.get(key, 0))
                for key in (
                    "total_fields_checked",
                    "field_mismatches",
                    "repair_field_mismatches",
                    "heldout_field_mismatches",
                )
            }
    else:
        py_candidate = Path(candidate) if candidate is not None else _reference_candidate(module)
    if not py_candidate.is_absolute():
        py_candidate = REPO_ROOT / py_candidate

    run_failure = run_meta and run_meta.get("status") in {
        "API_ERROR",
        "BUDGET_STOP",
        "EXEC_ERROR",
        "UNSUPPORTED",
    }
    if run_failure:
        execution_ok = False
        failure_details = run_meta.get("failure_details") or {}
        execution_error = str(failure_details.get("message") or run_meta["status"])
        summary = {
            "parity": False,
            "total_fields_checked": 0,
            "field_mismatches": 0,
            "repair_field_mismatches": 0,
            "heldout_field_mismatches": 0,
        }
    elif run_meta is not None:
        if diff_data is None:
            execution_ok = False
            execution_error = f"Missing final verifier report for prompt version {PROMPT_VERSION}"
            summary = {
                "parity": False,
                "total_fields_checked": 0,
                "field_mismatches": 0,
                "repair_field_mismatches": 0,
                "heldout_field_mismatches": 0,
            }
        else:
            execution_ok = bool(diff_data.get("execution_ok", True))
            execution_error = diff_data.get("execution_error")
            summary = {
                key: int(diff_data.get(key, 0))
                for key in (
                    "total_fields_checked",
                    "field_mismatches",
                    "repair_field_mismatches",
                    "heldout_field_mismatches",
                )
            }
            summary["parity"] = bool(diff_data.get("parity", False))
    else:
        work_root = Path(work_dir) if work_dir is not None else REPO_ROOT / "data" / "work"
        work_root.mkdir(parents=True, exist_ok=True)
        python_out = work_root / f"{module}_python_out.jsonl"
        execution_ok, execution_error = run_python(py_candidate, inputs, python_out)
        if execution_ok:
            diffs = diff_outputs(cobol_out, str(python_out))
            summary = split_diff_summary(diffs, inputs)
        else:
            summary = {
                "parity": False,
                "total_fields_checked": 0,
                "field_mismatches": 0,
                "repair_field_mismatches": 0,
                "heldout_field_mismatches": 0,
            }

    if run_failure:
        status = str(run_meta["status"])
        reason = "daily_quota_exceeded" if (run_meta.get("failure_details") or {}).get("error_type") == "DailyQuotaExceeded" else status.lower()
    else:
        status, reason = status_for_result(
            dry_run=dry_run,
            client=client_kind,
            gemini_calls=gemini_calls,
            verifier_mode=("fixture" if dry_run else verifier_mode),
            execution_ok=execution_ok,
            summary=summary,
        )
    if dry_run:
        verifier_mode = "fixture"
        model_id = ""
    result = {
        "module": module,
        "arm": arm_name,
        "run": int(run),
        "status": status,
        "reason": reason,
        "dry_run": dry_run,
        "client": client_kind,
        "model_id": model_id,
        "verifier_mode": verifier_mode,
        "prompt_version": str((run_meta or {}).get("prompt_version", "none")),
        "repair_attempts": int((run_meta or {}).get("repair_attempts", 0)),
        "repair_set_mismatches": int(summary.get("repair_field_mismatches", 0)),
        "heldout_mismatches": int(summary.get("heldout_field_mismatches", 0)),
        "field_diffs": field_diffs or {
            "total_fields_checked": int(summary.get("total_fields_checked", 0)),
            "field_mismatches": int(summary.get("field_mismatches", 0)),
            "repair_field_mismatches": int(summary.get("repair_field_mismatches", 0)),
            "heldout_field_mismatches": int(summary.get("heldout_field_mismatches", 0)),
        },
        "seconds": round(time.monotonic() - started, 4),
        "model_time_s": float((run_meta or {}).get("wall_time_s", 0.0)),
        "tokens_in": int((run_meta or {}).get("tokens_in", 0)),
        "tokens_out": int((run_meta or {}).get("tokens_out", 0)),
        "cost_inr": float((run_meta or {}).get("cost_inr", 0.0)),
        "gemini_calls": max(0, budget_tracker.used_calls - budget_used_before) if budget_tracker else gemini_calls,
        "manual_fixes": 0,
    }
    if execution_error:
        result["execution_error"] = execution_error

    result_dir = Path(results_dir) if results_dir is not None else REPO_ROOT / "data" / "results"
    result_dir.mkdir(parents=True, exist_ok=True)
    result_prompt_version = str(result["prompt_version"])
    result_path = result_dir / f"{module}_{arm_name}_{result_prompt_version}_run{int(run)}.json"
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def orchestrate_run(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Alias for run_pipeline used by pipeline integrations."""
    return run_pipeline(*args, **kwargs)
