"""Fixed, non-LLM CLI adapter and verification adapter for generated Python modules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_layer.schemas import DiffReport, DiffRow

CLI_ADAPTER_FOOTER = '''
if __name__ == "__main__":
    import json as _pg_json
    import sys as _pg_sys

    if len(_pg_sys.argv) < 2:
        raise SystemExit("Usage: python <module.py> <inputs.jsonl>")
    with open(_pg_sys.argv[1], "r", encoding="utf-8") as _pg_fh:
        for _pg_line in _pg_fh:
            _pg_stripped = _pg_line.strip()
            if not _pg_stripped:
                continue
            _pg_rec = _pg_json.loads(_pg_stripped)
            try:
                _pg_out = run(_pg_rec.get("fields", {}))
                _pg_payload = {"id": _pg_rec["id"], "fields": _pg_out, "error": None}
            except Exception as _pg_exc:
                _pg_payload = {"id": _pg_rec["id"], "fields": {}, "error": f"runtime_error: {_pg_exc}"}
            print(_pg_json.dumps(_pg_payload, separators=(",", ":")))
'''


def append_cli_adapter(code: str) -> str:
    """Append the standard JSONL CLI adapter identically for Arms A, B, and C."""
    cleaned = code.rstrip()
    if 'if __name__ == "__main__":' in cleaned or "if __name__ == '__main__':" in cleaned:
        return cleaned + "\n"
    return cleaned + "\n\n" + CLI_ADAPTER_FOOTER.lstrip()


def evaluate(
    py_file: str | Path,
    module: str,
    *,
    inputs_path: str | Path | None = None,
    fixture_report: DiffReport | None = None,
    record_split: str | None = None,
    cobol_out_path: str | Path | None = None,
) -> DiffReport:
    """Wrap cobol/verify.py:verify_python_file with fallback to fixture diff reports."""
    mod = module.strip().upper()
    try:
        from cobol.schemas import SUPPORTED_MODULES
        from cobol.verify import verify_python_file

        if mod in SUPPORTED_MODULES:
            raw: dict[str, Any] = verify_python_file(
                mod,
                py_file,
                inputs_path=inputs_path,
                cobol_out_path=cobol_out_path,
                record_split=record_split,
            )
            summary = raw["summary"]
            diffs = [DiffRow(**d) for d in raw.get("diffs", [])]
            return DiffReport(
                module=mod,
                parity=bool(summary.get("parity", False)),
                total_fields_checked=int(summary.get("total_fields_checked", 0)),
                field_mismatches=int(summary.get("field_mismatches", 0)),
                repair_field_mismatches=int(summary.get("repair_field_mismatches", 0)),
                heldout_field_mismatches=int(summary.get("heldout_field_mismatches", 0)),
                execution_ok=bool(summary.get("execution_ok", True)),
                execution_error=summary.get("execution_error"),
                verifier_mode="real",
                diffs=diffs,
            )
    except Exception:
        if fixture_report is None:
            raise

    if fixture_report is not None:
        return fixture_report.model_copy(update={"verifier_mode": "fixture"})

    raise ValueError(
        f"Real verifier does not support module '{mod}' and no fixture_report was provided."
    )
