"""Thin compatibility shim exposing CONTRACT.md §5 signatures over ai_layer/."""

from __future__ import annotations

import re
from typing import Any

from ai_layer.baselines import run_baseline_a, run_baseline_b
from ai_layer.extract import extract_rules as _ai_extract_rules
from ai_layer.repair import repair as _ai_repair
from ai_layer.schemas import AnalysisJson, IOContract, ModuleBundle, RulesFile, SourceLineMapEntry
from ai_layer.translate import translate as _ai_translate

_PID_RE = re.compile(r"PROGRAM-ID\.\s+([A-Z0-9-]+)", re.IGNORECASE)


def _bundle_from_source(cobol_src: str) -> ModuleBundle:
    m = _PID_RE.search(cobol_src)
    mod_name = m.group(1).upper() if m else "UNKNOWN"
    lines = cobol_src.splitlines()
    numbered = "\n".join(f"{idx:04d}: {line}" for idx, line in enumerate(lines, start=1))
    line_map = {
        idx: SourceLineMapEntry(expanded_line=idx, cobol_file=f"{mod_name}.cbl", orig_line=idx)
        for idx in range(1, len(lines) + 1)
    }
    return ModuleBundle(
        module_name=mod_name,
        numbered_source=numbered,
        analysis_json=AnalysisJson(program_id=mod_name),
        io_contract=IOContract(module_name=mod_name),
        source_line_map=line_map,
        status="supported",
    )


def extract_rules(
    cobol_src: str,
    *,
    client: Any = None,
    allow_empty_heldout_for_tests: bool = False,
) -> dict[str, Any]:
    """CONTRACT.md shim: extract_rules(cobol_src: str) -> dict."""
    bundle = _bundle_from_source(cobol_src)
    rules_file, _ = _ai_extract_rules(
        bundle,
        client=client,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )
    return rules_file.model_dump()


def translate(
    cobol_src: str,
    rules: dict[str, Any],
    arm: str,
    *,
    client: Any = None,
    allow_empty_heldout_for_tests: bool = False,
) -> str:
    """CONTRACT.md shim: translate(cobol_src: str, rules: dict, arm: str) -> str."""
    bundle = _bundle_from_source(cobol_src)
    arm_upper = arm.strip().upper()
    if arm_upper == "A":
        code, _ = run_baseline_a(
            bundle, client=client, allow_empty_heldout_for_tests=allow_empty_heldout_for_tests
        )
        return code
    if arm_upper == "B":
        code, _ = run_baseline_b(
            bundle, client=client, allow_empty_heldout_for_tests=allow_empty_heldout_for_tests
        )
        return code
    rules_obj = RulesFile.model_validate(rules)
    code, _ = _ai_translate(
        bundle,
        rules_obj,
        client=client,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )
    return code


def repair(
    cobol_src: str,
    python_src: str,
    diffs: list[dict[str, Any]],
    *,
    client: Any = None,
    allow_empty_heldout_for_tests: bool = False,
) -> str:
    """CONTRACT.md shim: repair(cobol_src: str, python_src: str, diffs: list) -> str."""
    bundle = _bundle_from_source(cobol_src)
    rules_obj = RulesFile(module_name=bundle.module_name, rules=[])
    outcome = _ai_repair(
        bundle,
        rules_obj,
        bundle.io_contract,
        python_src,
        diffs,
        client=client,
        allow_empty_heldout_for_tests=allow_empty_heldout_for_tests,
    )
    return outcome.code
