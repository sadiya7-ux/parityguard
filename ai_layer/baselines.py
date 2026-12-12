"""Single-call Baseline A (naive) and Baseline B (generic COBOL guidance) translators."""

from __future__ import annotations

import json
from typing import Any, Iterable

from ai_layer.adapter import append_cli_adapter
from ai_layer.config import MAX_INPUT_TOKENS, MODEL_MAIN
from ai_layer.extract import InputTokenLimitError, UnsupportedModuleError, estimate_input_tokens
from ai_layer.gemini_client import GeminiClient
from ai_layer.guards import guard_outgoing_prompt, strip_python_fences
from ai_layer.prompt_renderer import render_prompt, result_pic_facts
from ai_layer.schemas import ArmName, GenResult, ModuleBundle


def _run_baseline(
    arm: ArmName,
    template_name: str,
    module_bundle: ModuleBundle,
    *,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
    heldout_ids: Iterable[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> tuple[str, GenResult]:
    if module_bundle.status in ("unsupported", "incomplete"):
        reasons = ", ".join(module_bundle.unsupported_reasons or module_bundle.warnings) or module_bundle.status
        raise UnsupportedModuleError(
            f"Cannot translate {module_bundle.status} module '{module_bundle.module_name}': {reasons}"
        )

    variables = {
        "module_name": module_bundle.module_name,
        "numbered_source": module_bundle.numbered_source,
        "io_contract": json.dumps(module_bundle.io_contract.model_dump(), indent=2),
    }
    if arm == "B":
        variables["result_pic_facts"] = result_pic_facts(
            module_bundle.analysis_json, module_bundle.io_contract
        )
    prompt = render_prompt(template_name, variables)

    guard_outgoing_prompt(
        prompt,
        heldout_ids=heldout_ids,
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
        arm=arm,
        module=module_bundle.module_name,
        run_idx=run_idx,
        step="translate",
    )
    cleaned = strip_python_fences(gen_result.text)
    return append_cli_adapter(cleaned), gen_result


def run_baseline_a(
    module_bundle: ModuleBundle,
    *,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
    heldout_ids: Iterable[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> tuple[str, GenResult]:
    """Arm A: naive single-call translation without rules, repair, or expert COBOL guidance."""
    return _run_baseline(
        "A",
        "baseline_a",
        module_bundle,
        client=client,
        run_idx=run_idx,
        model=model,
        heldout_ids=heldout_ids,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )


def run_baseline_b(
    module_bundle: ModuleBundle,
    *,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
    heldout_ids: Iterable[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> tuple[str, GenResult]:
    """Arm B: single-call translation with generic COBOL semantics guidance only."""
    return _run_baseline(
        "B",
        "baseline_b",
        module_bundle,
        client=client,
        run_idx=run_idx,
        model=model,
        heldout_ids=heldout_ids,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )
