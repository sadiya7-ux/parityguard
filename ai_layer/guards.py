"""Outgoing-prompt guards against held-out data leakage and code-fence cleanup."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

_PY_FENCE_RE = re.compile(r"^```(?:python|py)?\s*\n(.*?)\n```$", re.DOTALL | re.IGNORECASE)


class HeldOutLeakError(RuntimeError):
    """Raised when any held-out record identifier or split marker appears in an outgoing prompt."""


class HeldOutSourceError(HeldOutLeakError):
    """Raised when held-out IDs cannot be loaded (missing, unreadable, malformed, or empty)."""


@dataclass(frozen=True)
class HeldOutPromptData:
    """Held-out inputs and oracle outputs that must not enter a model prompt."""

    ids: tuple[int, ...]
    input_records: tuple[dict[str, Any], ...]
    cobol_outputs: tuple[dict[str, Any], ...]
    repair_input_records: tuple[dict[str, Any], ...] = ()
    repair_cobol_outputs: tuple[dict[str, Any], ...] = ()

    @staticmethod
    def _values(records: Iterable[dict[str, Any]]) -> set[str]:
        return {
            str(value)
            for record in records
            for field, value in (record.get("fields") or {}).items()
            if value is not None
        }

    @property
    def repair_input_values(self) -> set[str]:
        return self._values(self.repair_input_records)

    @property
    def repair_cobol_output_values(self) -> set[str]:
        return self._values(self.repair_cobol_outputs)


def strip_python_fences(raw_text: str) -> str:
    """Remove optional markdown Python code fences from model output."""
    stripped = raw_text.strip()
    m = _PY_FENCE_RE.match(stripped)
    if m:
        return m.group(1).strip()
    return stripped


def load_heldout_ids_from_jsonl(
    inputs_path: str | Path,
    *,
    allow_empty_for_tests: bool = False,
) -> list[int]:
    """Read held-out record IDs from generator/test_generator.py JSONL format (fail-closed)."""
    path = Path(inputs_path)
    if not path.exists():
        if allow_empty_for_tests:
            return []
        raise HeldOutSourceError(f"Held-out source file not found: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HeldOutSourceError(f"Cannot read held-out source file {path}: {exc}") from exc

    if not raw_text.strip():
        if allow_empty_for_tests:
            return []
        raise HeldOutSourceError(f"Held-out source file is empty: {path}")

    heldout: list[int] = []
    for line_no, raw in enumerate(raw_text.splitlines(), start=1):
        s = raw.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError as exc:
            raise HeldOutSourceError(
                f"Malformed JSON on line {line_no} of {path}: {exc}"
            ) from exc
        if not isinstance(obj, dict) or "id" not in obj:
            raise HeldOutSourceError(
                f"Malformed record on line {line_no} of {path}: missing 'id'"
            )
        if str(obj.get("split", "")).strip().lower() == "heldout":
            try:
                heldout.append(int(obj["id"]))
            except (TypeError, ValueError) as exc:
                raise HeldOutSourceError(
                    f"Invalid non-integer held-out id on line {line_no} of {path}: {obj['id']!r}"
                ) from exc

    if not heldout and not allow_empty_for_tests:
        raise HeldOutSourceError(f"No held-out records (split='heldout') found in {path}")
    return heldout


def load_heldout_prompt_data(
    inputs_path: str | Path,
    cobol_outputs_path: str | Path,
) -> HeldOutPromptData:
    """Load held-out input records and their corresponding COBOL output records."""
    inputs_file = Path(inputs_path)
    outputs_file = Path(cobol_outputs_path)
    if not inputs_file.is_file():
        raise HeldOutSourceError(f"Held-out input file not found: {inputs_file}")
    if not outputs_file.is_file():
        raise HeldOutSourceError(f"Held-out COBOL output file not found: {outputs_file}")

    try:
        input_records = [
            json.loads(line)
            for line in inputs_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        output_records = [
            json.loads(line)
            for line in outputs_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (OSError, json.JSONDecodeError) as exc:
        raise HeldOutSourceError(f"Cannot load held-out prompt data: {exc}") from exc

    heldout_inputs = [
        row for row in input_records
        if str(row.get("split", "")).strip().lower() == "heldout"
    ]
    repair_inputs = [
        row for row in input_records
        if str(row.get("split", "")).strip().lower() == "repair"
    ]
    if not heldout_inputs:
        raise HeldOutSourceError(f"No held-out records found in {inputs_file}")

    output_by_id = {str(row.get("id")): row for row in output_records}
    heldout_ids = tuple(int(row["id"]) for row in heldout_inputs)
    missing = [rec_id for rec_id in heldout_ids if str(rec_id) not in output_by_id]
    if missing:
        raise HeldOutSourceError(
            f"Missing COBOL outputs for held-out record IDs: {missing[:5]}"
        )

    return HeldOutPromptData(
        ids=heldout_ids,
        input_records=tuple(heldout_inputs),
        cobol_outputs=tuple(output_by_id[str(rec_id)] for rec_id in heldout_ids),
        repair_input_records=tuple(repair_inputs),
        repair_cobol_outputs=tuple(
            row for row in output_records if str(row.get("id")) in {str(r["id"]) for r in repair_inputs}
        ),
    )


def _value_pattern(value: Any) -> re.Pattern[str] | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value).strip()
    if not text:
        return None
    escaped = re.escape(text)
    if len(text) >= 4:
        return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])")
    return None


def _check_record_values(
    prompt: str,
    records: Iterable[dict[str, Any]],
    *,
    label: str,
    allowed_values: set[str],
) -> None:
    for record in records:
        fields = record.get("fields")
        if not isinstance(fields, dict):
            continue
        for field, value in fields.items():
            if value is not None and str(value) in allowed_values:
                continue
            pattern = _value_pattern(value)
            if pattern is not None and pattern.search(prompt):
                raise HeldOutLeakError(
                    f"Outgoing prompt contains held-out {label} value for field {field!r}."
                )
            # Also catch short values when they are serialized with their field name.
            if value is None:
                continue
            quoted_field = re.escape(json.dumps(str(field), ensure_ascii=False))
            quoted_value = re.escape(json.dumps(str(value), ensure_ascii=False))
            if re.search(rf"{quoted_field}\s*:\s*{quoted_value}", prompt):
                raise HeldOutLeakError(
                    f"Outgoing prompt contains held-out {label} value for field {field!r}."
                )


def guard_outgoing_prompt(
    prompt: str,
    *,
    heldout_ids: Iterable[int | str] | None = None,
    heldout_input_records: Iterable[dict[str, Any]] | None = None,
    heldout_cobol_outputs: Iterable[dict[str, Any]] | None = None,
    allowed_input_values: set[str] | None = None,
    allowed_cobol_output_values: set[str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> None:
    """Block outgoing prompts containing held-out identifiers, inputs, or COBOL outputs."""
    lowered = prompt.lower()
    if '"split": "heldout"' in lowered or '"split":"heldout"' in lowered:
        raise HeldOutLeakError("Outgoing prompt contains held-out split marker.")

    ids_list = [str(h).strip() for h in (heldout_ids or []) if str(h).strip()]
    if not ids_list:
        if allow_empty_heldout_for_tests:
            return
        raise HeldOutSourceError(
            "Fail-closed held-out guard: heldout_ids is empty/missing. "
            "Provide held-out IDs or pass allow_empty_heldout_for_tests=True in tests."
        )

    for token in ids_list:
        patterns = (
            rf'"id"\s*:\s*{re.escape(token)}\b',
            rf'"id"\s*:\s*"{re.escape(token)}"',
            rf"\bid\s*[=:]\s*{re.escape(token)}\b",
            rf"\b{re.escape(token)}\b" if not token.isdigit() else rf"\brecord[_\s#-]*{re.escape(token)}\b",
        )
        for pat in patterns:
            if re.search(pat, prompt, flags=re.IGNORECASE):
                raise HeldOutLeakError(
                    f"Outgoing prompt blocked: references held-out record identifier {token!r}."
                )

    _check_record_values(
        prompt,
        heldout_input_records or (),
        label="input",
        allowed_values=allowed_input_values or set(),
    )
    _check_record_values(
        prompt,
        heldout_cobol_outputs or (),
        label="COBOL output",
        allowed_values=allowed_cobol_output_values or set(),
    )
