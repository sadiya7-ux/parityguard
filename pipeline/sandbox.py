"""Sandbox-style execution of translated Python modules."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def run_python(
    py_file: str | Path,
    inputs_path: str | Path,
    out_path: str | Path,
    timeout_s: int = 30,
) -> tuple[bool, str | None]:
    """Run a candidate with no shell and a bounded timeout, writing strict JSONL output."""
    py_path = Path(py_file).resolve()
    in_path = Path(inputs_path).resolve()
    out = Path(out_path).resolve()
    if not py_path.is_file():
        return False, f"Python file not found: {py_path}"
    if not in_path.is_file():
        return False, f"Inputs file not found: {in_path}"

    out.parent.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": str(Path(sys.executable).parent),
        "PYTHONHASHSEED": "0",
        "LANG": "C.UTF-8",
    }
    with tempfile.TemporaryDirectory(prefix="parityguard-") as work:
        try:
            proc = subprocess.run(
                [sys.executable, str(py_path), str(in_path)],
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return False, f"timeout after {timeout_s}s"

    if proc.returncode != 0:
        error = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        return False, f"runtime_error: {error}"

    lines: list[str] = []
    for line_no, raw in enumerate(proc.stdout.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            return False, f"invalid_json_line_{line_no}: {exc}"
        if "id" not in obj:
            return False, f"invalid_output_line_{line_no}: missing 'id'"
        if not isinstance(obj.get("fields"), dict) or "error" not in obj:
            return False, f"invalid_output_line_{line_no}: CONTRACT.md fields/error required"
        lines.append(json.dumps(obj, separators=(",", ":")))
    if not lines:
        return False, "empty_output"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True, None
