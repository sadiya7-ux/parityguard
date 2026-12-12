"""Rule extraction and source-citation validation for Arm C."""

from __future__ import annotations

import json
import re
from typing import Any

from ai_layer.config import MAX_INPUT_TOKENS, MODEL_EXTRACT
from ai_layer.gemini_client import GeminiClient
from ai_layer.guards import guard_outgoing_prompt
from ai_layer.prompt_renderer import render_prompt
from ai_layer.schemas import (
    AnalysisJson,
    GenResult,
    IOContract,
    ModuleBundle,
    RulesFile,
    SourceLineMapEntry,
)

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*\n(.*?)\n```$", re.DOTALL | re.IGNORECASE)


class UnsupportedModuleError(ValueError):
    """Raised when attempting to process an unsupported or incomplete module."""


class InputTokenLimitError(ValueError):
    """Raised when input prompt exceeds MAX_INPUT_TOKENS (returns BUDGET_STOP, never truncates)."""

    def __init__(self, estimated_tokens: int, limit: int) -> None:
        self.estimated_tokens = estimated_tokens
        self.limit = limit
        super().__init__(
            f"BUDGET_STOP: estimated input tokens ({estimated_tokens}) exceed MAX_INPUT_TOKENS ({limit})"
        )


def estimate_input_tokens(text: str) -> int:
    """Conservatively estimate token count from character length (~4 chars/token)."""
    return max(1, (len(text) + 3) // 4)


def _strip_json_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    m = _JSON_FENCE_RE.match(stripped)
    if m:
        return m.group(1).strip()
    return stripped


def _first_json_value(raw_text: str) -> Any:
    """Return the first JSON value in a model reply, ignoring code fences and trailing text."""
    text = _strip_json_fences(raw_text)
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        raise ValueError("no JSON object found in model response")
    value, _end = json.JSONDecoder().raw_decode(text[min(starts):])
    return value


def validate_citations(
    rules_file: RulesFile,
    line_map: dict[int, SourceLineMapEntry],
) -> RulesFile:
    """Validate every rule's cobol_file and line range against source_line_map.

    Invalid citations are flagged with unverified_citation=True and never silently fixed or dropped.
    """
    validated_rules = []
    for rule in rules_file.rules:
        errors: list[str] = []
        if rule.line_start < 1 or rule.line_end < rule.line_start:
            errors.append(f"Invalid line range {rule.line_start}-{rule.line_end}")
        else:
            missing_lines = [ln for ln in range(rule.line_start, rule.line_end + 1) if ln not in line_map]
            if missing_lines:
                errors.append(f"Lines not in source_line_map: {missing_lines[:5]}")
            else:
                mapped_files = {line_map[ln].cobol_file for ln in range(rule.line_start, rule.line_end + 1)}
                if rule.cobol_file not in mapped_files:
                    errors.append(
                        f"cobol_file {rule.cobol_file!r} does not match mapped files {sorted(mapped_files)}"
                    )

        if errors:
            validated_rules.append(
                rule.model_copy(
                    update={
                        "unverified_citation": True,
                        "citation_error": "; ".join(errors),
                    }
                )
            )
        else:
            validated_rules.append(
                rule.model_copy(update={"unverified_citation": False, "citation_error": None})
            )

    return rules_file.model_copy(update={"rules": validated_rules})


def extract_rules(
    module_bundle: ModuleBundle,
    analysis: AnalysisJson | None = None,
    io_contract: IOContract | None = None,
    *,
    client: Any = None,
    run_idx: int = 1,
    model: str | None = None,
    heldout_ids: list[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> tuple[RulesFile, GenResult]:
    """Extract structured business rules from a supported COBOL module bundle."""
    if module_bundle.status == "unsupported":
        reasons = ", ".join(module_bundle.unsupported_reasons) or "unspecified"
        raise UnsupportedModuleError(
            f"Cannot extract rules for unsupported module '{module_bundle.module_name}': {reasons}"
        )

    effective_analysis = analysis or module_bundle.analysis_json
    _ = io_contract or module_bundle.io_contract

    prompt = render_prompt(
        "extract",
        {
            "module_name": module_bundle.module_name,
            "numbered_source": module_bundle.numbered_source,
            "analysis_json": json.dumps(effective_analysis.model_dump(), indent=2),
        },
    )

    est_tokens = estimate_input_tokens(prompt)
    if est_tokens > MAX_INPUT_TOKENS:
        raise InputTokenLimitError(est_tokens, MAX_INPUT_TOKENS)

    guard_outgoing_prompt(
        prompt,
        heldout_ids=heldout_ids,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )

    active_client = client or GeminiClient()
    active_model = model or MODEL_EXTRACT
    gen_result = active_client.generate(
        prompt,
        active_model,
        arm="C",
        module=module_bundle.module_name,
        run_idx=run_idx,
        step="extract",
    )

    parsed = RulesFile.model_validate_json(json.dumps(_first_json_value(gen_result.text)))
    validated = validate_citations(parsed, module_bundle.source_line_map)
    return validated, gen_result
