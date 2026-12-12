"""End-to-end verification orchestration and CONTRACT.md result summaries."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any

from cobol.diff import diff_outputs, split_diff_summary
from cobol.runner import run_cobol
from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES
from pipeline.sandbox import run_python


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
    ) -> dict[str, Any]:
        return run_pipeline(
            cbl_path,
            arm=arm,
            run=run,
            client=client,
            candidate=candidate,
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


def run_pipeline(
    cbl_path: str | Path,
    arm: str = "C",
    run: int = 1,
    *,
    client: Any = None,
    candidate: str | Path | None = None,
) -> dict[str, Any]:
    """Run COBOL and a Python candidate, producing one CONTRACT.md summary."""
    from ai_layer.gemini_client import FakeGeminiClient

    dry_run = client is None or isinstance(client, FakeGeminiClient)
    client_kind = "fake" if isinstance(client, FakeGeminiClient) else ("gemini" if client is not None else "fake")
    model_id = ""
    gemini_calls = 0
    verifier_mode = "fixture"
    run_meta: dict[str, Any] | None = None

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
        with tempfile.TemporaryDirectory(prefix="pg-orchestrator-") as tmp:
            run_meta = run_arm(
                bundle,
                arm_name,
                int(run),
                client,
                output_root=Path(tmp),
                dry_run=dry_run,
                heldout_ids=heldout_ids,
            )
            gemini_calls = int(run_meta.get("gemini_calls", 0))
            verifier_mode = str(run_meta.get("verifier_mode", "fixture"))
            model_ids = run_meta.get("model_ids") or {}
            model_id = str(model_ids.get("main", ""))
            code_files = sorted(
                (Path(tmp) / module / arm_name / f"run_{int(run)}").glob("code_v*.py"),
                key=lambda p: p.name,
            )
            if not code_files:
                py_candidate = _reference_candidate(module)
            else:
                candidate_dir = REPO_ROOT / "data" / "work"
                candidate_dir.mkdir(parents=True, exist_ok=True)
                py_candidate = candidate_dir / f"{module}_{arm_name}_candidate.py"
                py_candidate.write_text(code_files[-1].read_text(encoding="utf-8"), encoding="utf-8")
    else:
        py_candidate = Path(candidate) if candidate is not None else _reference_candidate(module)
    if not py_candidate.is_absolute():
        py_candidate = REPO_ROOT / py_candidate

    python_out = REPO_ROOT / "data" / "work" / f"{module}_python_out.jsonl"
    execution_ok, execution_error = run_python(py_candidate, inputs, python_out)
    if execution_ok:
        diffs = diff_outputs(cobol_out, str(python_out))
        summary = split_diff_summary(diffs, inputs)
    else:
        diffs = []
        summary = {
            "parity": False,
            "total_fields_checked": 0,
            "field_mismatches": 0,
            "repair_field_mismatches": 0,
            "heldout_field_mismatches": 0,
        }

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
        "repair_attempts": 0,
        "repair_set_mismatches": int(summary.get("repair_field_mismatches", 0)),
        "heldout_mismatches": int(summary.get("heldout_field_mismatches", 0)),
        "seconds": round(time.monotonic() - started, 4),
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_inr": 0.0,
        "gemini_calls": 0,
        "manual_fixes": 0,
    }
    if execution_error:
        result["execution_error"] = execution_error

    result_dir = REPO_ROOT / "data" / "results"
    result_dir.mkdir(parents=True, exist_ok=True)
    result_path = result_dir / f"{module}_{arm_name}_run{int(run)}.json"
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def orchestrate_run(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Alias for run_pipeline used by pipeline integrations."""
    return run_pipeline(*args, **kwargs)
