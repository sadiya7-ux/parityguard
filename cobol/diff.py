"""Typed field-level diff engine between GnuCOBOL oracle and Python outputs."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from cobol.schemas import (
    MODULE_SPECS,
    SUPPORTED_MODULES,
    infer_module_from_fields,
)


def _load_jsonl_by_id(path: Path) -> tuple[list[dict], dict[int, dict]]:
    """Load JSONL output records into order list and id map, flagging parse errors."""
    records: list[dict] = []
    by_id: dict[int, dict] = {}
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_no} of {path}: {exc}") from exc
            if "id" not in obj:
                raise ValueError(f"Missing 'id' on line {line_no} of {path}")
            rec_id = int(obj["id"])
            records.append(obj)
            by_id[rec_id] = obj
    return records, by_id


def _infer_module(cobol_path: Path, cobol_records: list[dict]) -> str:
    """Infer module name from filename prefix or field names."""
    stem = cobol_path.stem.upper()
    for mod in SUPPORTED_MODULES:
        if stem.startswith(mod):
            return mod
    for rec in cobol_records:
        if rec.get("module") in MODULE_SPECS:
            return str(rec["module"])
        fields = rec.get("fields") or {}
        inferred = infer_module_from_fields(set(fields.keys()))
        if inferred:
            return inferred
    return "UNKNOWN"


def _to_display_str(value: Any) -> str:
    """Convert any JSON value to a clean string representation for diff rows."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _compare_typed_value(cobol_val: Any, python_val: Any, kind: str) -> tuple[bool, str, str]:
    """Compare a single COBOL and Python output value using its declared COBOL PIC type.

    Returns (match, cobol_str, python_str).
    Note: Per CONTRACT.md, numeric values in Python output must be JSON strings, not floats.
    """
    c_str = _to_display_str(cobol_val)
    p_str = _to_display_str(python_val)

    if cobol_val is None or python_val is None:
        return (cobol_val == python_val), c_str, p_str

    if kind == "decimal":
        # Enforce strict string contract (never accept unquoted floats silently if precision differs,
        # and flag JSON float/bool types if someone violates CONTRACT.md).
        if isinstance(python_val, (float, bool)):
            return False, c_str, f"{p_str} (non-string {type(python_val).__name__})"
        try:
            c_dec = Decimal(str(cobol_val).strip())
            p_dec = Decimal(str(python_val).strip())
        except InvalidOperation:
            return False, c_str, p_str
        if c_dec.is_nan() or p_dec.is_nan() or p_dec.is_infinite():
            return False, c_str, p_str
        # Exact Decimal mathematical equality, plus check scale/sign consistency for -0 vs +0
        if c_dec != p_dec:
            return False, c_str, p_str
        # Ensure fractional cent precision isn't lost or left unquantized (e.g. "0.075" != "0.07",
        # already caught above; also ensure "-0.00" vs "0.00" is treated carefully if sign differs).
        if c_dec == 0 and (str(python_val).strip().startswith("-") != str(cobol_val).strip().startswith("-")):
            return False, c_str, p_str
        return True, c_str, p_str

    if kind == "int":
        if isinstance(python_val, (float, bool)):
            return False, c_str, f"{p_str} (non-string {type(python_val).__name__})"
        try:
            c_int = Decimal(str(cobol_val).strip())
            p_int = Decimal(str(python_val).strip())
            return (c_int == p_int and c_int == int(c_int) and p_int == int(p_int)), c_str, p_str
        except (InvalidOperation, ValueError):
            return False, c_str, p_str

    # "string" or "flag": exact string match (preserving PIC edited spacing/signs)
    return (c_str == p_str), c_str, p_str


def diff_outputs(cobol_out: str, python_out: str) -> list[dict]:
    """Compare GnuCOBOL oracle output JSONL against translated Python output JSONL.

    Returns a list of diff dicts strictly following CONTRACT.md:
      {"module": ..., "id": ..., "field": ..., "cobol": ..., "python": ..., "match": bool}
    """
    cobol_path = Path(cobol_out)
    python_path = Path(python_out)

    cobol_records, cobol_by_id = _load_jsonl_by_id(cobol_path)
    _, python_by_id = _load_jsonl_by_id(python_path)

    module = _infer_module(cobol_path, cobol_records)
    spec = MODULE_SPECS.get(module)
    field_kinds: dict[str, str] = {}
    ordered_fields: list[str] = []
    if spec:
        for fs in spec["outputs"]:
            field_kinds[fs.name] = fs.kind
            ordered_fields.append(fs.name)

    diffs: list[dict] = []

    for c_rec in cobol_records:
        rec_id = int(c_rec["id"])
        p_rec = python_by_id.get(rec_id)
        c_fields: dict[str, Any] = c_rec.get("fields") or {}
        c_err = c_rec.get("error")

        if p_rec is None:
            fields_to_emit = ordered_fields or sorted(c_fields.keys()) or ["__record__"]
            for fname in fields_to_emit:
                diffs.append(
                    {
                        "module": module,
                        "id": rec_id,
                        "field": fname,
                        "cobol": _to_display_str(c_fields.get(fname)),
                        "python": "<MISSING_RECORD>",
                        "match": False,
                    }
                )
            continue

        p_fields: dict[str, Any] = p_rec.get("fields") or {}
        p_err = p_rec.get("error")

        if c_err != p_err:
            diffs.append(
                {
                    "module": module,
                    "id": rec_id,
                    "field": "__error__",
                    "cobol": _to_display_str(c_err),
                    "python": _to_display_str(p_err),
                    "match": False,
                }
            )
            if p_err is not None:
                # Also mark declared output fields as failed when Python errored where COBOL succeeded
                fields_to_emit = ordered_fields or sorted(c_fields.keys())
                for fname in fields_to_emit:
                    diffs.append(
                        {
                            "module": module,
                            "id": rec_id,
                            "field": fname,
                            "cobol": _to_display_str(c_fields.get(fname)),
                            "python": f"<ERROR:{p_err}>",
                            "match": False,
                        }
                    )
                continue

        # Determine field comparison list preserving module spec order + any extra fields
        seen = set()
        fields_to_check: list[str] = []
        for fname in ordered_fields:
            if fname in c_fields or fname in p_fields:
                fields_to_check.append(fname)
                seen.add(fname)
        for fname in sorted(set(c_fields.keys()) | set(p_fields.keys())):
            if fname not in seen:
                fields_to_check.append(fname)

        for fname in fields_to_check:
            if fname not in c_fields:
                diffs.append(
                    {
                        "module": module,
                        "id": rec_id,
                        "field": fname,
                        "cobol": "<MISSING_FIELD>",
                        "python": _to_display_str(p_fields.get(fname)),
                        "match": False,
                    }
                )
                continue
            if fname not in p_fields:
                diffs.append(
                    {
                        "module": module,
                        "id": rec_id,
                        "field": fname,
                        "cobol": _to_display_str(c_fields.get(fname)),
                        "python": "<MISSING_FIELD>",
                        "match": False,
                    }
                )
                continue

            kind = field_kinds.get(fname)
            if kind is None:
                # Fallback heuristic if unknown module
                c_txt = str(c_fields[fname]).strip()
                kind = "decimal" if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", c_txt) else "string"

            matched, c_disp, p_disp = _compare_typed_value(c_fields[fname], p_fields[fname], kind)
            diffs.append(
                {
                    "module": module,
                    "id": rec_id,
                    "field": fname,
                    "cobol": c_disp,
                    "python": p_disp,
                    "match": matched,
                }
            )

    # Flag any unexpected extra IDs produced by Python that weren't in COBOL output
    for rec_id in sorted(python_by_id.keys()):
        if rec_id not in cobol_by_id:
            diffs.append(
                {
                    "module": module,
                    "id": rec_id,
                    "field": "__record__",
                    "cobol": "<MISSING_RECORD>",
                    "python": "<EXTRA_RECORD>",
                    "match": False,
                }
            )

    return diffs


def split_diff_summary(diffs: list[dict], inputs_path: str | Path | None = None) -> dict:
    """Compute overall and repair/heldout mismatch counts for a diff list."""
    splits: dict[int, str] = {}
    if inputs_path is not None:
        with Path(inputs_path).open("r", encoding="utf-8") as fh:
            for raw in fh:
                s = raw.strip()
                if s:
                    obj = json.loads(s)
                    splits[int(obj["id"])] = obj.get("split", "unknown")

    mismatches = [d for d in diffs if not d["match"]]
    mismatch_ids = {d["id"] for d in mismatches}
    total_ids = {d["id"] for d in diffs}

    summary: dict[str, Any] = {
        "total_fields_checked": len(diffs),
        "total_records": len(total_ids),
        "field_mismatches": len(mismatches),
        "record_mismatches": len(mismatch_ids),
        "parity": len(mismatches) == 0,
    }
    if splits:
        repair_mismatches = [d for d in mismatches if splits.get(d["id"]) == "repair"]
        heldout_mismatches = [d for d in mismatches if splits.get(d["id"]) == "heldout"]
        summary["repair_field_mismatches"] = len(repair_mismatches)
        summary["heldout_field_mismatches"] = len(heldout_mismatches)
        summary["repair_record_mismatches"] = len({d["id"] for d in repair_mismatches})
        summary["heldout_record_mismatches"] = len({d["id"] for d in heldout_mismatches})
    return summary
