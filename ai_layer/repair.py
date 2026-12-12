"""Bounded, held-out-guarded repair step for Arm C."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Iterable

from pydantic import BaseModel

from ai_layer.adapter import append_cli_adapter
from ai_layer.config import MAX_INPUT_TOKENS, MAX_REPAIRS, MODEL_MAIN
from ai_layer.extract import InputTokenLimitError, UnsupportedModuleError, estimate_input_tokens
from ai_layer.gemini_client import GeminiClient
from ai_layer.guards import HeldOutLeakError, HeldOutSourceError, guard_outgoing_prompt, strip_python_fences
from ai_layer.prompt_renderer import render_prompt, result_pic_facts
from ai_layer.schemas import GenResult, IOContract, ModuleBundle, RulesFile

MAX_REPRESENTATIVE_DIFFS = 10


class RepairOutcome(BaseModel):
    """Explicit outcome returned by repair(), including exhaustion status."""

    code: str
    gen_result: GenResult | None = None
    status: str  # "REPAIRED" | "MISMATCH"
    attempt: int
    exhausted: bool
    grouped_diffs_count: int = 0


def select_representative_diffs(
    diffs: list[dict[str, Any]],
    *,
    heldout_ids: Iterable[int | str] | None = None,
    max_diffs: int = MAX_REPRESENTATIVE_DIFFS,
    allow_empty_heldout_for_tests: bool = False,
) -> list[dict[str, Any]]:
    """Validate no held-out diffs are present, group mismatches by field, and cap at max_diffs."""
    heldout_set = {str(h).strip() for h in (heldout_ids or []) if str(h).strip()}
    if not heldout_set and not allow_empty_heldout_for_tests:
        raise HeldOutSourceError(
            "Fail-closed held-out guard: heldout_ids is empty/missing in select_representative_diffs()."
        )
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in diffs:
        split_val = str(row.get("split", "")).strip().lower()
        if split_val == "heldout":
            raise HeldOutLeakError("Held-out diff row passed to repair().")
        rec_id = row.get("id")
        if rec_id is not None and str(rec_id) in heldout_set:
            raise HeldOutLeakError(f"Held-out record id {rec_id!r} passed to repair().")
        if row.get("match") is True:
            continue

        field = str(row.get("field", "UNKNOWN"))
        grouped[field].append(
            {
                "field": field,
                "cobol_value": row.get("cobol", row.get("cobol_value")),
                "python_value": row.get("python", row.get("python_value")),
                "input_snapshot": row.get("input_snapshot"),
            }
        )

    # Round-robin across fields so every mismatched field gets representation up to max_diffs.
    selected: list[dict[str, Any]] = []
    field_names = list(grouped.keys())
    idx = 0
    while len(selected) < max_diffs and field_names:
        progressed = False
        for fname in field_names:
            bucket = grouped[fname]
            if idx < len(bucket):
                selected.append(bucket[idx])
                progressed = True
                if len(selected) >= max_diffs:
                    break
        if not progressed:
            break
        idx += 1

    return selected


def repair(
    module_bundle: ModuleBundle,
    rules: RulesFile,
    io_contract: IOContract,
    prev_code: str,
    diffs: list[dict[str, Any]],
    *,
    attempt: int = 1,
    heldout_ids: Iterable[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
) -> RepairOutcome:
    """Repair Python translation using up to 10 grouped repair-set diffs (max 3 attempts)."""
    if module_bundle.status in ("unsupported", "incomplete"):
        reasons = ", ".join(module_bundle.unsupported_reasons or module_bundle.warnings) or module_bundle.status
        raise UnsupportedModuleError(
            f"Cannot repair {module_bundle.status} module '{module_bundle.module_name}': {reasons}"
        )

    if attempt > MAX_REPAIRS:
        return RepairOutcome(
            code=prev_code,
            gen_result=None,
            status="MISMATCH",
            attempt=attempt,
            exhausted=True,
            grouped_diffs_count=0,
        )

    heldout_list = list(heldout_ids) if heldout_ids is not None else []
    rep_diffs = select_representative_diffs(
        diffs,
        heldout_ids=heldout_list,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )

    prompt = render_prompt(
        "repair",
        {
            "module_name": module_bundle.module_name,
            "numbered_source": module_bundle.numbered_source,
            "analysis_json": json.dumps(module_bundle.analysis_json.model_dump(), indent=2),
            "result_pic_facts": result_pic_facts(
                module_bundle.analysis_json, io_contract
            ),
            "io_contract": json.dumps(io_contract.model_dump(), indent=2),
            "rules_json": json.dumps(rules.model_dump(), indent=2),
            "prev_code": prev_code,
            "diffs": json.dumps(rep_diffs, indent=2),
        },
    )

    guard_outgoing_prompt(
        prompt,
        heldout_ids=heldout_list,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )

    est_tokens = estimate_input_tokens(prompt)
    if est_tokens > MAX_INPUT_TOKENS:
        raise InputTokenLimitError(est_tokens, MAX_INPUT_TOKENS)

    active_client = client or GeminiClient()
    active_model = model or MODEL_MAIN
    gen_result = active_client.generate(
        prompt,
        active_model,
        arm="C",
        module=module_bundle.module_name,
        run_idx=run_idx,
        step=f"repair_{attempt}",
    )

    cleaned = strip_python_fences(gen_result.text)
    final_code = append_cli_adapter(cleaned)
    return RepairOutcome(
        code=final_code,
        gen_result=gen_result,
        status="REPAIRED",
        attempt=attempt,
        exhausted=False,
        grouped_diffs_count=len(rep_diffs),
    )
