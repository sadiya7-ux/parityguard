"""Single-run execution, persistence, and bounded repair loop for Arms A, B, and C."""

from __future__ import annotations

import json
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from ai_layer.adapter import evaluate
from ai_layer.baselines import run_baseline_a, run_baseline_b
from ai_layer.budget import BudgetExceeded, BudgetTracker
from ai_layer.config import (
    MAX_OUTPUT_TOKENS,
    MAX_REPAIRS,
    MODEL_EXTRACT,
    MODEL_MAIN,
    PROMPT_VERSION,
    REPO_ROOT,
    RESULTS_DIR,
    TEMPERATURE,
    TOP_P,
    get_request_interval,
)
from ai_layer.extract import InputTokenLimitError, UnsupportedModuleError, extract_rules
from ai_layer.guards import HeldOutLeakError, guard_outgoing_prompt
from ai_layer.gemini_client import DailyQuotaExceeded
from ai_layer.repair import repair
from ai_layer.schemas import ArmName, DiffReport, GenResult, ModuleBundle, RunStatus
from ai_layer.translate import translate

RESULTS_DIR_DRYRUN = RESULTS_DIR.parent / "ai_layer_dryrun"


class _TrackedClientProxy:
    """Wraps a GeminiClient/FakeGeminiClient to enforce budget, hints, sleep, and step capture."""

    def __init__(
        self,
        inner: Any,
        *,
        budget_tracker: BudgetTracker | None,
        run_dir: Path,
        hint_text: str | None,
        heldout_ids: list[int | str] | None,
        allow_empty_heldout_for_tests: bool,
        sleep_fn: Callable[[float], None] | None,
        request_interval: float,
    ) -> None:
        self._inner = inner
        self._budget = budget_tracker
        self._run_dir = run_dir
        self._hint_text = hint_text
        self._heldout_ids = heldout_ids
        self._allow_empty_heldout = allow_empty_heldout_for_tests
        self._sleep_fn = sleep_fn
        self._request_interval = request_interval
        self._call_count = 0
        self._api_attempts_start = int(getattr(inner, "api_attempts", 0))
        self.tokens_in = 0
        self.tokens_out = 0
        self.cost_inr = 0.0

    @property
    def api_attempts(self) -> int:
        if getattr(self._inner, "client_type", "fake") != "gemini":
            return 0
        return max(0, int(getattr(self._inner, "api_attempts", 0)) - self._api_attempts_start)

    def generate(
        self,
        prompt: str,
        model: str,
        *,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
    ) -> GenResult:
        effective_prompt = prompt
        if self._hint_text:
            effective_prompt = f"{prompt}\n\n## Additional Hints\n{self._hint_text}\n"
        guard_outgoing_prompt(
            effective_prompt,
            heldout_ids=self._heldout_ids,
            allow_empty_heldout_for_tests=self._allow_empty_heldout,
        )

        if self._call_count > 0 and self._sleep_fn is not None and self._request_interval > 0:
            self._sleep_fn(self._request_interval)
        self._call_count += 1

        self._run_dir.mkdir(parents=True, exist_ok=True)
        (self._run_dir / f"prompt_{step}.txt").write_text(effective_prompt, encoding="utf-8")

        generation_kwargs = {
            "arm": arm,
            "module": module,
            "run_idx": run_idx,
            "step": step,
        }
        if getattr(self._inner, "client_type", "fake") == "gemini":
            res: GenResult = self._inner.generate(
                effective_prompt,
                model,
                **generation_kwargs,
                budget_tracker=self._budget,
            )
        else:
            res = self._inner.generate(effective_prompt, model, **generation_kwargs)
        self.tokens_in += res.prompt_tokens
        self.tokens_out += res.output_tokens
        self.cost_inr = round(self.cost_inr + res.cost_inr, 6)

        resp_payload = {
            "model": res.model,
            "prompt_version": res.prompt_version,
            "prompt_tokens": res.prompt_tokens,
            "output_tokens": res.output_tokens,
            "latency_s": res.latency_s,
            "cost_inr": res.cost_inr,
            "error": res.error,
            "text": res.text,
        }
        (self._run_dir / f"response_{step}.json").write_text(
            json.dumps(resp_payload, indent=2) + "\n", encoding="utf-8"
        )
        return res


def _default_verifier(py_file: Path, module: str) -> DiffReport:
    return evaluate(py_file, module)


def _status_from_diff(report: DiffReport) -> tuple[RunStatus, dict[str, Any] | None]:
    if not report.execution_ok:
        return "EXEC_ERROR", {
            "error_type": "ExecutionError",
            "message": report.execution_error or "Candidate execution failed",
            "verifier_mode": report.verifier_mode,
        }
    if report.parity:
        if report.verifier_mode == "real":
            return "PARITY", None
        return "UNVERIFIED", {
            "error_type": "UnverifiedFallback",
            "message": f"verifier_mode={report.verifier_mode!r}; independent real COBOL parity not confirmed",
            "verifier_mode": report.verifier_mode,
        }
    return "MISMATCH", {
        "error_type": "ParityMismatch",
        "message": f"{report.field_mismatches} field mismatches",
        "verifier_mode": report.verifier_mode,
    }


def _repair_set_diffs_from_report(
    report: DiffReport,
    heldout_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Extract only repair-eligible mismatch rows (exclude held-out IDs from cobol/diff.py)."""
    held = heldout_ids or set()
    rows: list[dict[str, Any]] = []
    for d in report.diffs:
        if d.id in held:
            continue
        if not d.match:
            rows.append(
                {
                    "module": d.module,
                    "id": d.id,
                    "split": "repair",
                    "field": d.field,
                    "cobol": d.cobol,
                    "python": d.python,
                    "match": d.match,
                    "input_snapshot": d.input_snapshot,
                }
            )
    return rows


def run_arm(
    bundle: ModuleBundle,
    arm: ArmName,
    run_idx: int,
    client: Any,
    verifier: Callable[[Path, str], DiffReport] | None = None,
    *,
    output_root: Path | None = None,
    budget_tracker: BudgetTracker | None = None,
    dry_run: bool = False,
    use_hints: bool = False,
    hint_text: str | None = None,
    hint_file: str | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    heldout_ids: list[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> dict[str, Any]:
    """Execute one run of Arm A, B, or C, persist all artifacts, and return run_meta."""
    t0 = time.monotonic()
    if heldout_ids is None:
        from ai_layer.guards import load_heldout_ids_from_jsonl

        real_inputs = REPO_ROOT / "data" / "inputs" / f"{bundle.module_name}.jsonl"
        if real_inputs.is_file():
            heldout_ids = load_heldout_ids_from_jsonl(
                real_inputs,
                allow_empty_for_tests=allow_empty_heldout_for_tests,
            )
        elif bundle.status in ("unsupported", "incomplete"):
            heldout_ids = []
        else:
            heldout_ids = load_heldout_ids_from_jsonl(
                real_inputs,
                allow_empty_for_tests=allow_empty_heldout_for_tests,
            )
    base_dir = output_root or (RESULTS_DIR_DRYRUN if dry_run else RESULTS_DIR)
    run_dir = base_dir / bundle.module_name / arm / f"run_{run_idx}"
    run_dir.mkdir(parents=True, exist_ok=True)

    active_verifier = verifier or _default_verifier
    req_interval = 0.0 if dry_run else get_request_interval(MODEL_MAIN)
    proxy = _TrackedClientProxy(
        client,
        budget_tracker=budget_tracker,
        run_dir=run_dir,
        hint_text=hint_text if use_hints else None,
        heldout_ids=heldout_ids,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
        sleep_fn=sleep_fn,
        request_interval=req_interval,
    )

    repair_attempts = 0
    invalid_citations = 0
    verifier_mode = "none"
    status: RunStatus = "UNVERIFIED"
    failure_details: dict[str, Any] | None = None

    try:
        if bundle.status in ("unsupported", "incomplete"):
            status = "UNSUPPORTED"
            failure_details = {
                "error_type": "UnsupportedModule",
                "message": ", ".join(bundle.unsupported_reasons or bundle.warnings) or bundle.status,
            }
        elif arm == "A":
            code_v1, _ = run_baseline_a(
                bundle,
                client=proxy,
                run_idx=run_idx,
                heldout_ids=heldout_ids,
                allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
            )
            py_path = run_dir / "code_v1.py"
            py_path.write_text(code_v1, encoding="utf-8")
            report = active_verifier(py_path, bundle.module_name)
            verifier_mode = report.verifier_mode
            (run_dir / "diff_v1.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
            status, failure_details = _status_from_diff(report)
        elif arm == "B":
            code_v1, _ = run_baseline_b(
                bundle,
                client=proxy,
                run_idx=run_idx,
                heldout_ids=heldout_ids,
                allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
            )
            py_path = run_dir / "code_v1.py"
            py_path.write_text(code_v1, encoding="utf-8")
            report = active_verifier(py_path, bundle.module_name)
            verifier_mode = report.verifier_mode
            (run_dir / "diff_v1.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
            status, failure_details = _status_from_diff(report)
        elif arm == "C":
            rules_file, _ = extract_rules(
                bundle,
                client=proxy,
                run_idx=run_idx,
                heldout_ids=heldout_ids,
                allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
            )
            invalid_citations = sum(1 for r in rules_file.rules if r.unverified_citation)
            (run_dir / "rules.json").write_text(rules_file.model_dump_json(indent=2) + "\n", encoding="utf-8")

            current_code, _ = translate(
                bundle,
                rules_file,
                client=proxy,
                run_idx=run_idx,
                heldout_ids=heldout_ids,
                allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
            )
            py_v1 = run_dir / "code_v1.py"
            py_v1.write_text(current_code, encoding="utf-8")

            report = active_verifier(py_v1, bundle.module_name)
            verifier_mode = report.verifier_mode
            (run_dir / "diff_v1.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
            status, failure_details = _status_from_diff(report)

            # Bounded repair loop (max MAX_REPAIRS=3)
            for attempt in range(1, MAX_REPAIRS + 1):
                if status in ("PARITY", "UNVERIFIED"):
                    break
                rep_diffs = _repair_set_diffs_from_report(
                    report, heldout_ids={int(x) for x in (heldout_ids or []) if str(x).isdigit()}
                )
                if not rep_diffs and report.execution_ok:
                    break
                repair_attempts = attempt
                outcome = repair(
                    bundle,
                    rules_file,
                    bundle.io_contract,
                    current_code,
                    rep_diffs,
                    attempt=attempt,
                    heldout_ids=heldout_ids,
                    allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
                    client=proxy,
                    run_idx=run_idx,
                )
                current_code = outcome.code
                ver_idx = attempt + 1
                py_vk = run_dir / f"code_v{ver_idx}.py"
                py_vk.write_text(current_code, encoding="utf-8")
                report = active_verifier(py_vk, bundle.module_name)
                verifier_mode = report.verifier_mode
                (run_dir / f"diff_v{ver_idx}.json").write_text(
                    report.model_dump_json(indent=2) + "\n", encoding="utf-8"
                )
                status, failure_details = _status_from_diff(report)
        else:
            raise ValueError(f"Unknown arm: {arm!r}")

    except (BudgetExceeded, InputTokenLimitError, DailyQuotaExceeded) as exc:
        status = "BUDGET_STOP"
        failure_details = {
            "error_type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    except UnsupportedModuleError as exc:
        status = "UNSUPPORTED"
        failure_details = {
            "error_type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    except HeldOutLeakError as exc:
        status = "EXEC_ERROR"
        failure_details = {
            "error_type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    except Exception as exc:
        status = "API_ERROR"
        failure_details = {
            "error_type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }

    wall_time_s = round(time.monotonic() - t0, 4)
    model_ids = {"main": MODEL_MAIN}
    if arm == "C":
        model_ids["extract"] = MODEL_EXTRACT

    run_meta: dict[str, Any] = {
        "DRY_RUN": dry_run,
        "module": bundle.module_name,
        "arm": arm,
        "run_idx": run_idx,
        "model_ids": model_ids,
        "temperature": TEMPERATURE,
        "top_p": TOP_P,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "prompt_version": PROMPT_VERSION,
        "tokens_in": proxy.tokens_in,
        "tokens_out": proxy.tokens_out,
        "tokens_total": proxy.tokens_in + proxy.tokens_out,
        "gemini_calls": proxy.api_attempts,
        "cost_inr": proxy.cost_inr,
        "wall_time_s": wall_time_s,
        "repair_attempts": repair_attempts,
        "invalid_citations": invalid_citations,
        "hint_usage": {
            "enabled": use_hints,
            "hint_file": hint_file,
            "applied": bool(use_hints and hint_text),
        },
        "verifier_mode": verifier_mode,
        "status": status,
        "failure_details": failure_details,
        "warnings": list(bundle.warnings),
        "unsupported_reasons": list(bundle.unsupported_reasons),
    }
    (run_dir / "run_meta.json").write_text(json.dumps(run_meta, indent=2) + "\n", encoding="utf-8")
    return run_meta
