"""Verify a candidate Python file against the GnuCOBOL oracle inside a locked-down container."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ai_layer.schemas import DiffReport, DiffRow

REPO = Path(__file__).resolve().parent.parent
IMAGE = "pg-all"


def docker_verify(py_file, module: str, timeout: int = 900) -> DiffReport:
    py_file = Path(py_file).resolve()
    cmd = [
        "docker", "run", "--rm",
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--pids-limit", "256",
        "--memory", "1g",
        "--cpus", "2",
        "--user", "1000:1000",
        "--tmpfs", "/tmp:rw,exec,nosuid,size=256m",
        "--tmpfs", "/app/data/work:rw,exec,nosuid,size=512m,mode=1777",
        "-v", f"{REPO / 'cobol'}:/app/cobol:ro",
        "-v", f"{REPO / 'generator'}:/app/generator:ro",
        "-v", f"{REPO / 'data' / 'inputs'}:/app/data/inputs:ro",
        "-v", f"{py_file}:/candidate/code.py:ro",
        "-w", "/app",
        IMAGE,
        "python3", "-m", "cobol.verify", module.upper(), "/candidate/code.py", "--json",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    try:
        raw = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(
            f"verifier container failed (rc={r.returncode}):\n{r.stderr[-2000:]}\n{r.stdout[-500:]}"
        )
    s = raw["summary"]
    return DiffReport(
        module=module.upper(),
        parity=bool(s.get("parity", False)),
        total_fields_checked=int(s.get("total_fields_checked", 0)),
        field_mismatches=int(s.get("field_mismatches", 0)),
        repair_field_mismatches=int(s.get("repair_field_mismatches", 0)),
        heldout_field_mismatches=int(s.get("heldout_field_mismatches", 0)),
        execution_ok=bool(s.get("execution_ok", True)),
        execution_error=s.get("execution_error"),
        verifier_mode="real",
        diffs=[DiffRow(**d) for d in raw.get("diffs", [])],
    )
