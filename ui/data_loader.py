from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import streamlit as st

from ui.config import (
    AI_RESULTS_DIR,
    BUDGET_FILE,
    COBOL_DIR,
    EVIDENCE_DIR,
    INPUTS_DIR,
    MUTANT_STUDY_FILE,
    ORACLE_RISK_FILE,
    RESULTS_DIR,
    SAMPLES_DIR,
    SUPPORTED_MODULES,
)

LOGGER = logging.getLogger("parityguard.data_loader")


def _safe_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (json.JSONDecodeError, OSError) as exc:
        LOGGER.warning("Skipping invalid JSON file %s: %s", path, exc)
        return None


def _load_json_objects(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            for key in ("runs", "records", "diffs", "results"):
                items = value.get(key)
                if isinstance(items, list):
                    return [item for item in items if isinstance(item, dict)]
            return [value]
    except (json.JSONDecodeError, OSError) as exc:
        LOGGER.warning("Could not load %s: %s", path, exc)
    return []


@st.cache_data(ttl="5m")
def load_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    real_files = sorted(RESULTS_DIR.glob("*.json"))
    real = []
    for path in real_files:
        obj = _safe_json(path)
        if obj:
            obj["_source_file"] = str(path)
            obj["_source"] = "real"
            real.append(obj)
    if real:
        runs.extend(real)
        return runs

    for path in sorted(SAMPLES_DIR.glob("*_run*.json")):
        obj = _safe_json(path)
        if obj:
            obj["_source_file"] = str(path)
            obj["_source"] = "sample"
            runs.append(obj)
    return runs


@st.cache_data(ttl="5m")
def load_diffs() -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    candidates = sorted(RESULTS_DIR.glob("*diff*.json")) + sorted(RESULTS_DIR.glob("*report*.json"))
    for path in candidates:
        items = _load_json_objects(path)
        for item in items:
            item["_source"] = "real"
            item["_source_file"] = str(path)
            diffs.append(item)
    if diffs:
        return diffs

    sample = SAMPLES_DIR / "sample_diffs.json"
    for item in _load_json_objects(sample):
        item["_source"] = "sample"
        item["_source_file"] = str(sample)
        diffs.append(item)
    return diffs


@st.cache_data(ttl="5m")
def load_inputs(module: str) -> list[dict[str, Any]]:
    path = INPUTS_DIR / f"{module}.jsonl"
    records: list[dict[str, Any]] = []
    if not path.exists():
        return records
    try:
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    records.append(obj)
            except json.JSONDecodeError:
                LOGGER.warning("Malformed JSONL in %s at line %s", path, line_no)
    except OSError as exc:
        LOGGER.warning("Could not read %s: %s", path, exc)
    return records


@st.cache_data(ttl="5m")
def load_real_diffs(
    module: str,
    *,
    include_initial: bool = True,
    max_runs_per_arm: int | None = None,
) -> list[dict[str, Any]]:
    """Load real field-level diff rows saved under results/ai_layer or docs/evidence."""
    inputs_by_id = {str(rec.get("id")): rec for rec in load_inputs(module)}
    rows: list[dict[str, Any]] = []
    mod_dir = AI_RESULTS_DIR / module

    if mod_dir.exists():
        for arm in ("A", "B", "C"):
            arm_dir = mod_dir / arm
            if not arm_dir.exists():
                continue
            run_dirs = sorted(
                [p for p in arm_dir.iterdir() if p.is_dir() and p.name.startswith("run_")],
                key=lambda p: int(p.name.split("_")[1]) if p.name.split("_")[1].isdigit() else 999,
            )
            if max_runs_per_arm is not None:
                run_dirs = run_dirs[:max_runs_per_arm]
            for run_dir in run_dirs:
                run_num = int(run_dir.name.split("_")[1]) if run_dir.name.split("_")[1].isdigit() else run_dir.name
                v2_dir = run_dir / "v2"
                if not v2_dir.exists():
                    continue
                files_to_read: list[tuple[str, Path]] = []
                if include_initial and arm == "C" and (v2_dir / "diff_v1.json").exists():
                    files_to_read.append(("Initial (pre-repair)", v2_dir / "diff_v1.json"))
                if (v2_dir / "diff_final.json").exists():
                    files_to_read.append(("Final", v2_dir / "diff_final.json"))
                for stage, diff_path in files_to_read:
                    payload = _safe_json(diff_path)
                    if not payload:
                        continue
                    for item in payload.get("diffs", []):
                        if not isinstance(item, dict):
                            continue
                        rec_id = str(item.get("id", item.get("record_id", "")))
                        inp_rec = inputs_by_id.get(rec_id, {})
                        row = dict(item)
                        row["arm"] = arm
                        row["run"] = run_num
                        row["stage"] = stage
                        row["split"] = inp_rec.get("split", "repair" if stage.startswith("Initial") else "unknown")
                        row["category"] = inp_rec.get("category", "")
                        if not row.get("input_snapshot") and inp_rec.get("fields"):
                            row["input_snapshot"] = inp_rec.get("fields")
                        row["_source"] = "real"
                        row["_source_file"] = str(diff_path)
                        rows.append(row)

    if not rows:
        ev_diff = EVIDENCE_DIR / f"{module}_C_v2_run1" / "diff_final.json"
        payload = _safe_json(ev_diff)
        if payload:
            for item in payload.get("diffs", []):
                if not isinstance(item, dict):
                    continue
                rec_id = str(item.get("id", ""))
                inp_rec = inputs_by_id.get(rec_id, {})
                row = dict(item)
                row["arm"] = "C"
                row["run"] = 1
                row["stage"] = "Final"
                row["split"] = inp_rec.get("split", "unknown")
                row["category"] = inp_rec.get("category", "")
                if not row.get("input_snapshot") and inp_rec.get("fields"):
                    row["input_snapshot"] = inp_rec.get("fields")
                row["_source"] = "real"
                row["_source_file"] = str(ev_diff)
                rows.append(row)
    return rows


@st.cache_data(ttl="5m")
def load_repair_trajectories(module: str) -> list[dict[str, Any]]:
    """Return Arm C per-attempt repair-split mismatch counts across runs."""
    mod_dir = AI_RESULTS_DIR / module / "C"
    if not mod_dir.exists():
        return []
    entries: list[dict[str, Any]] = []
    run_dirs = sorted(
        [p for p in mod_dir.iterdir() if p.is_dir() and p.name.startswith("run_")],
        key=lambda p: int(p.name.split("_")[1]) if p.name.split("_")[1].isdigit() else 999,
    )
    for run_dir in run_dirs:
        run_num = int(run_dir.name.split("_")[1]) if run_dir.name.split("_")[1].isdigit() else 0
        v2_dir = run_dir / "v2"
        if not v2_dir.exists():
            continue
        snaps = sorted(
            v2_dir.glob("snapshot_attempt_*.json"),
            key=lambda p: int(p.stem.split("_")[-1]) if p.stem.split("_")[-1].isdigit() else 99,
        )
        for snap_path in snaps:
            snap = _safe_json(snap_path)
            if not snap:
                continue
            entries.append({
                "module": module,
                "run": run_num,
                "run_label": f"Run {run_num}",
                "attempt": int(snap.get("attempt", 0)),
                "step_label": "Initial Translation" if int(snap.get("attempt", 0)) == 0 else f"Repair {int(snap.get('attempt', 0))}",
                "repair_split_mismatches": int(snap.get("repair_split_mismatches", 0)),
                "candidate": snap.get("candidate", ""),
            })
    return entries


@st.cache_data(ttl="5m")
def load_rules(module: str) -> list[dict[str, Any]]:
    """Load extracted business rules (rules.json) for a module if available."""
    candidates = [
        AI_RESULTS_DIR / module / "C" / "run_1" / "v2" / "rules.json",
        EVIDENCE_DIR / f"{module}_C_v2_run1" / "rules.json",
    ]
    for path in candidates:
        obj = _safe_json(path)
        if obj and isinstance(obj.get("rules"), list):
            return obj["rules"]
    return []


@st.cache_data(ttl="5m")
def load_code_artifacts(module: str) -> dict[str, dict[str, str]]:
    """Return COBOL source, deterministic reference, and latest real Arm A/B/C Python code."""
    artifacts: dict[str, dict[str, str]] = {}
    cbl = COBOL_DIR / f"{module}.cbl"
    if cbl.exists():
        artifacts["COBOL Source"] = {
            "label": f"COBOL Original ({cbl.name})",
            "language": "cobol",
            "path": str(cbl.relative_to(COBOL_DIR.parent)),
            "code": cbl.read_text(encoding="utf-8", errors="replace"),
        }
    ref = COBOL_DIR / "reference" / f"{module.lower()}_ref.py"
    if ref.exists():
        artifacts["Reference Oracle"] = {
            "label": f"Reference Baseline ({ref.name})",
            "language": "python",
            "path": str(ref.relative_to(COBOL_DIR.parent)),
            "code": ref.read_text(encoding="utf-8", errors="replace"),
        }
    for arm, desc in (("A", "Arm A (Zero-shot)"), ("B", "Arm B (Expert Prompt)"), ("C", "Arm C (ParityGuard Repaired)")):
        arm_base = AI_RESULTS_DIR / module / arm / "run_1" / "v2"
        code_path = arm_base / ("code_final.py" if (arm_base / "code_final.py").exists() else "code_v1.py")
        if code_path.exists():
            artifacts[desc] = {
                "label": desc,
                "language": "python",
                "path": str(code_path.relative_to(COBOL_DIR.parent)),
                "code": code_path.read_text(encoding="utf-8", errors="replace"),
            }
    return artifacts


@st.cache_data(ttl="5m")
def load_mutant_study() -> dict[str, Any] | None:
    return _safe_json(MUTANT_STUDY_FILE)


@st.cache_data(ttl="5m")
def load_oracle_risk() -> dict[str, Any] | None:
    return _safe_json(ORACLE_RISK_FILE)


@st.cache_data(ttl="5m")
def load_budget_and_failures() -> dict[str, Any]:
    budget = _safe_json(BUDGET_FILE) or {}
    failures: list[dict[str, Any]] = []
    for mod in SUPPORTED_MODULES:
        mod_dir = AI_RESULTS_DIR / mod
        if not mod_dir.exists():
            continue
        for meta_path in sorted(mod_dir.rglob("run_meta.json")):
            rel = str(meta_path.relative_to(AI_RESULTS_DIR))
            if "_failed" in rel or "_old_" in rel:
                meta = _safe_json(meta_path)
                if meta:
                    failures.append({
                        "module": meta.get("module", mod),
                        "arm": meta.get("arm", "?"),
                        "folder": meta_path.parent.parent.name,
                        "prompt_version": meta.get("prompt_version", ""),
                        "status": meta.get("status", "UNKNOWN"),
                        "error_type": (meta.get("failure_details") or {}).get("error_type", "Re-run / Archived"),
                        "message": str((meta.get("failure_details") or {}).get("message", ""))[:180],
                    })
    return {"budget": budget, "failures": failures}


def runs_for_module(runs: Iterable[dict[str, Any]], module: str) -> list[dict[str, Any]]:
    return [r for r in runs if str(r.get("module", "")).upper() == module]


def diffs_for_module(diffs: Iterable[dict[str, Any]], module: str) -> list[dict[str, Any]]:
    return [d for d in diffs if str(d.get("module", module)).upper() == module]


def data_source_label(runs: list[dict[str, Any]], diffs: list[dict[str, Any]]) -> str:
    sources = {str(r.get("_source", "unknown")) for r in runs}
    sources.update(str(d.get("_source", "unknown")) for d in diffs)
    if "real" in sources:
        return "REAL EVALUATION DATA"
    if "sample" in sources:
        return "SAMPLE — NOT REAL EVALUATION RESULTS"
    return "NO EVALUATION DATA"


def to_diff_dataframe(diffs: Iterable[dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for d in diffs:
        c = d.get("cobol", d.get("expected"))
        p = d.get("python", d.get("actual"))
        match = d.get("match")
        if isinstance(match, str):
            match = match.lower() == "true"
        rows.append(
            {
                "Module": d.get("module", "UNKNOWN"),
                "Arm": d.get("arm", "NOT PROVIDED"),
                "Run": d.get("run", "-"),
                "Stage": d.get("stage", "-"),
                "Split": d.get("split", "-"),
                "Record ID": d.get("id", d.get("record_id", "UNKNOWN")),
                "Field name": d.get("field", d.get("field_name", "UNKNOWN")),
                "COBOL expected value": c,
                "Python actual value": p,
                "Difference": "" if match else f"{c} -> {p}",
                "Risk category": d.get("risk_category", "Unknown"),
                "Review status": d.get("review_status", "Pending"),
                "_match": bool(match),
            }
        )
    return pd.DataFrame(rows)


def source_line(module: str, needle: str) -> list[tuple[int, str]]:
    path = COBOL_DIR / f"{module}.cbl"
    if not path.exists():
        return []
    matches = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if needle.lower() in line.lower():
            matches.append((line_no, line.strip()))
    return matches


def cobol_snippet(module: str, line_start: int, line_end: int, context: int = 2) -> list[tuple[int, str]]:
    path = COBOL_DIR / f"{module}.cbl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo = max(1, line_start - context)
    hi = min(len(lines), line_end + context)
    return [(idx, lines[idx - 1]) for idx in range(lo, hi + 1)]


def cobol_paragraph_snippet(module: str, paragraph: str | None, field: str | None, fallback_start: int = 1, fallback_end: int = 1) -> list[tuple[int, str]]:
    """Locate the matching paragraph (accounting for copybook line shifts in cobc -E)."""
    path = COBOL_DIR / f"{module}.cbl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if paragraph and paragraph != "PROCEDURE DIVISION":
        needle = paragraph.strip().upper()
        for idx, text in enumerate(lines, 1):
            if needle in text.upper() and "PERFORM" not in text.upper():
                hi = min(len(lines), idx + 9)
                return [(i, lines[i - 1]) for i in range(idx, hi + 1)]
    if field:
        for idx, text in enumerate(lines, 1):
            if field.upper() in text.upper() and ("COMPUTE" in text.upper() or "MOVE" in text.upper() or "ADD" in text.upper()):
                lo = max(1, idx - 2)
                hi = min(len(lines), idx + 5)
                return [(i, lines[i - 1]) for i in range(lo, hi + 1)]
    return cobol_snippet(module, fallback_start, fallback_end)


def classify_input_boundary(fields: dict[str, Any]) -> str:
    """Derive a human-readable boundary classification from actual generated input fields."""
    from decimal import Decimal, InvalidOperation

    nums: list[Decimal] = []
    for v in fields.values():
        try:
            nums.append(Decimal(str(v)))
        except (InvalidOperation, ValueError):
            continue
    if any(abs(n) >= Decimal("99999999") for n in nums):
        return "Max / Overflow Boundary"
    if any(n < 0 for n in nums):
        return "Negative Sign Case"
    if any(n == 0 for n in nums) and len(nums) >= 1 and all(abs(n) <= Decimal("15") for n in nums):
        return "Zero / Identity Boundary"
    if any((n % 1) != 0 for n in nums):
        return "Decimal / Half-Cent Mix"
    return "Standard / String Range"
