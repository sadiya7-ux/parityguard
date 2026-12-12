"""Generic COBOL-to-Python translation for Arm C."""

from __future__ import annotations

import json
from typing import Any

from ai_layer.adapter import append_cli_adapter
from ai_layer.config import MAX_INPUT_TOKENS, MODEL_MAIN
from ai_layer.extract import InputTokenLimitError, UnsupportedModuleError, estimate_input_tokens
from ai_layer.gemini_client import GeminiClient
from ai_layer.guards import guard_outgoing_prompt, strip_python_fences
from ai_layer.prompt_renderer import render_prompt, result_pic_facts
from ai_layer.schemas import AnalysisJson, GenResult, IOContract, ModuleBundle, RulesFile


def _prepend_ambiguity_comments(code: str, module_bundle: ModuleBundle, rules: RulesFile) -> str:
    """Flag bundle warnings, unverified citations, or missing entrypoint as explicit comments."""
    notes: list[str] = []
    for warn in module_bundle.warnings:
        notes.append(f"# AMBIGUITY/WARNING: {warn}")
    unverified = [r.rule_id for r in rules.rules if r.unverified_citation]
    if unverified:
        notes.append(f"# AMBIGUITY/UNVERIFIED_CITATIONS: {', '.join(unverified)}")
    if "def run(" not in code:
        notes.append("# AMBIGUITY/CONTRACT_FLAG: Missing required `def run(inputs: dict[str, str]) -> dict[str, str]:`")
    if not notes:
        return code
    return "\n".join(notes) + "\n\n" + code


def translate(
    module_bundle: ModuleBundle,
    rules: RulesFile,
    analysis: AnalysisJson | None = None,
    io_contract: IOContract | None = None,
    *,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
    heldout_ids: list[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> tuple[str, GenResult]:
    """Translate a supported, complete COBOL module bundle into Python using extracted rules."""
    if module_bundle.status in ("unsupported", "incomplete"):
        reasons = ", ".join(module_bundle.unsupported_reasons or module_bundle.warnings) or module_bundle.status
        raise UnsupportedModuleError(
            f"Cannot translate {module_bundle.status} module '{module_bundle.module_name}': {reasons}"
        )

    effective_analysis = analysis or module_bundle.analysis_json
    effective_contract = io_contract or module_bundle.io_contract

    prompt = render_prompt(
        "translate",
        {
            "module_name": module_bundle.module_name,
            "numbered_source": module_bundle.numbered_source,
            "analysis_json": json.dumps(effective_analysis.model_dump(), indent=2),
            "result_pic_facts": result_pic_facts(effective_analysis, effective_contract),
            "io_contract": json.dumps(effective_contract.model_dump(), indent=2),
            "rules_json": json.dumps(rules.model_dump(), indent=2),
        },
    )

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
        arm="C",
        module=module_bundle.module_name,
        run_idx=run_idx,
        step="translate",
    )

    cleaned = strip_python_fences(gen_result.text)
    flagged = _prepend_ambiguity_comments(cleaned, module_bundle, rules)
    final_code = append_cli_adapter(flagged)
    return final_code, gen_result
