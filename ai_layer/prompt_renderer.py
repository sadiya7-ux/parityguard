"""Strict Markdown prompt template renderer for the ParityGuard AI layer."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ai_layer.config import PROMPTS_DIR
from ai_layer.schemas import AnalysisJson, IOContract

ALLOWED_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "module_name",
        "numbered_source",
        "analysis_json",
        "result_pic_facts",
        "io_contract",
        "rules_json",
        "prev_code",
        "diffs",
    }
)

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def result_pic_facts(analysis: AnalysisJson, io_contract: IOContract) -> str:
    """Serialize output PIC capacity facts sourced from static analysis."""
    pics_by_name = {pic.name.upper(): pic for pic in analysis.pics}
    facts = []
    for output in io_contract.outputs:
        pic = pics_by_name.get(output.name.upper())
        if pic is None:
            continue
        facts.append(
            {
                "field": pic.name,
                "pic": pic.pic,
                "integer_digits": pic.int_digits,
                "scale": pic.dec_digits,
                "signed": pic.signed,
            }
        )
    return json.dumps(facts, indent=2)


def load_prompt_template(name: str, prompts_dir: Path | None = None) -> str:
    """Load a Markdown prompt template by name (e.g. 'extract' -> 'extract.md')."""
    base = prompts_dir or PROMPTS_DIR
    filename = name if name.endswith(".md") else f"{name}.md"
    path = base / filename
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def extract_placeholders(template: str) -> set[str]:
    """Return all `{name}` placeholder tokens found in a template."""
    return set(_PLACEHOLDER_RE.findall(template))


def render_prompt(
    template_name: str,
    variables: dict[str, str],
    *,
    prompts_dir: Path | None = None,
) -> str:
    """Render a prompt template strictly, failing on missing or unresolved placeholders."""
    template = load_prompt_template(template_name, prompts_dir=prompts_dir)
    found = extract_placeholders(template)

    disallowed = found - ALLOWED_PLACEHOLDERS
    if disallowed:
        raise ValueError(
            f"Template '{template_name}' contains disallowed placeholders: {sorted(disallowed)}"
        )

    missing = found - set(variables.keys())
    if missing:
        raise ValueError(
            f"Missing required placeholders for template '{template_name}': {sorted(missing)}"
        )

    # Substitute only known placeholders sequentially to avoid str.format() choking on
    # braces inside COBOL, JSON, or Python code payloads.
    rendered = template
    for key in sorted(found):
        val = variables[key]
        if not isinstance(val, str):
            raise TypeError(f"Placeholder '{key}' must be a str, got {type(val).__name__}")
        rendered = rendered.replace(f"{{{key}}}", val)

    # Verify no allowed placeholder token remains unresolved (unless injected inside code,
    # so only check tokens that were in `found`? Wait: if a variable value itself doesn't
    # contain `{module_name}` etc., check for any remaining ALLOWED_PLACEHOLDERS).
    remaining = extract_placeholders(rendered) & ALLOWED_PLACEHOLDERS
    if remaining:
        raise ValueError(
            f"Unresolved placeholders remain after rendering '{template_name}': {sorted(remaining)}"
        )

    return rendered
