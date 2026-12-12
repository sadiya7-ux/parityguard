"""Verifier CLI & API: runs any Python translation against GnuCOBOL oracle and outputs field diffs."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from cobol.diff import diff_outputs, split_diff_summary
from cobol.runner import run_cobol
from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES, WORK_DIR
from generator.test_generator import generate_inputs


def run_python_candidate(
    py_file: str | Path,
    inputs_path: str | Path,
    out_path: str | Path,
    timeout_s: int = 30,
) -> tuple[bool, str | None]:
    """Execute a candidate Python file `python <py_file> <inputs_path>` and write JSONL output."""
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    py_p = Path(py_file)
    if not py_p.exists():
        return False, f"Python file not found: {py_file}"

    try:
        env = os.environ.copy()
        repo_root = str(REPO_ROOT)
        existing_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = (
            repo_root if not existing_pythonpath
            else repo_root + os.pathsep + existing_pythonpath
        )
        proc = subprocess.run(
            [sys.executable, str(py_p), str(inputs_path)],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return False, f"timeout after {timeout_s}s"

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        return False, f"runtime_error: {err_msg}"

    valid_lines: list[str] = []
    for line_no, raw in enumerate(proc.stdout.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
            if "id" not in obj:
                return False, f"invalid_output_line_{line_no}: missing 'id'"
            valid_lines.append(json.dumps(obj, separators=(",", ":")))
        except json.JSONDecodeError as exc:
            return False, f"invalid_json_line_{line_no}: {exc}"

    if not valid_lines:
        return False, "empty_output"

    out_p.write_text("\n".join(valid_lines) + "\n", encoding="utf-8")
    return True, None


def verify_python_file(
    module: str,
    py_file: str | Path,
    inputs_path: str | Path | None = None,
    cobol_out_path: str | Path | None = None,
    python_out_path: str | Path | None = None,
    regenerate: bool = False,
    record_split: str | None = None,
) -> dict[str, Any]:
    """Verify any Python translation file against the GnuCOBOL oracle and return full diff report."""
    mod = module.strip().upper()
    if mod not in SUPPORTED_MODULES:
        raise ValueError(f"Unsupported module '{module}'. Supported: {SUPPORTED_MODULES}")

    if inputs_path is None:
        default_in = REPO_ROOT / "data" / "inputs" / f"{mod}.jsonl"
        if regenerate or not default_in.exists():
            in_path_str = generate_inputs(mod)
        else:
            in_path_str = default_in.relative_to(REPO_ROOT).as_posix()
    else:
        in_path_str = str(inputs_path)

    if record_split is not None:
        source_inputs = Path(in_path_str)
        selected = []
        for line in source_inputs.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if str(row.get("split", "")).strip().lower() == record_split.lower():
                selected.append(row)
        if not selected:
            raise ValueError(f"No records found for split {record_split!r} in {source_inputs}")
        with tempfile.TemporaryDirectory(prefix=f"pg_{mod}_{record_split}_") as tmp_dir:
            filtered_inputs = Path(tmp_dir) / f"{mod}_{record_split}_inputs.jsonl"
            filtered_cobol = Path(tmp_dir) / f"{mod}_{record_split}_cobol.jsonl"
            filtered_inputs.write_text(
                "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in selected),
                encoding="utf-8",
            )
            run_cobol(mod, str(filtered_inputs), output_path=filtered_cobol)
            return verify_python_file(
                mod,
                py_file,
                inputs_path=filtered_inputs,
                cobol_out_path=filtered_cobol,
                python_out_path=python_out_path,
            )

    if cobol_out_path is None:
        cobol_out_str = run_cobol(mod, in_path_str)
    else:
        cobol_out_str = str(cobol_out_path)

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    py_out_p = Path(python_out_path) if python_out_path else (WORK_DIR / f"{mod}_python_out.jsonl")

    ok, run_err = run_python_candidate(py_file, in_path_str, py_out_p)
    if not ok:
        # Synthesize runtime_error rows for every COBOL record so caller still gets field-level diffs
        cobol_records = [
            json.loads(l) for l in Path(cobol_out_str).read_text(encoding="utf-8").splitlines() if l.strip()
        ]
        error_text = (run_err or "runtime_error")[:2000]
        synth = [
            json.dumps({"id": rec["id"], "fields": {}, "error": error_text}, separators=(",", ":"))
            for rec in cobol_records
        ]
        py_out_p.write_text("\n".join(synth) + "\n", encoding="utf-8")

    diffs = diff_outputs(cobol_out_str, str(py_out_p))
    summary = split_diff_summary(diffs, in_path_str)
    summary["module"] = mod
    summary["python_file"] = str(py_file)
    summary["inputs_path"] = in_path_str
    summary["cobol_out"] = cobol_out_str
    summary["python_out"] = str(py_out_p)
    summary["execution_ok"] = ok
    summary["execution_error"] = (run_err or "runtime_error")[:2000] if not ok else None
    return {"summary": summary, "diffs": diffs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify any Python translation against GnuCOBOL oracle.")
    parser.add_argument("module", choices=SUPPORTED_MODULES, help="COBOL module name")
    parser.add_argument("python_file", help="Path to translated Python file")
    parser.add_argument("--inputs", default=None, help="Optional JSONL inputs path")
    parser.add_argument("--max-diffs", type=int, default=20, help="Max mismatch rows to print")
    parser.add_argument("--json", action="store_true", help="Print full JSON report")
    parser.add_argument("--diff-out", default=None, help="Optional file path to save diff JSON")
    args = parser.parse_args(argv)

    report = verify_python_file(args.module, args.python_file, inputs_path=args.inputs)
    summary = report["summary"]
    diffs = report["diffs"]
    mismatches = [d for d in diffs if not d["match"]]

    if args.diff_out:
        Path(args.diff_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.diff_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "VERIFIED" if summary["parity"] else "UNVERIFIED"
        print(
            f"[{status}] module={summary['module']} file={summary['python_file']} "
            f"fields={summary['total_fields_checked']} mismatches={summary['field_mismatches']} "
            f"(repair={summary.get('repair_field_mismatches', 'n/a')}, "
            f"heldout={summary.get('heldout_field_mismatches', 'n/a')})"
        )
        if summary["execution_error"]:
            print(f"  Execution error: {summary['execution_error']}")
        for d in mismatches[: args.max_diffs]:
            print(f"  DIFF id={d['id']} field={d['field']}: cobol={d['cobol']!r} python={d['python']!r}")
        if len(mismatches) > args.max_diffs:
            print(f"  ... and {len(mismatches) - args.max_diffs} more mismatches")

    return 0 if summary["parity"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
