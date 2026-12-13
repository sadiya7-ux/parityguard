from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import streamlit as st

from ui.config import COBOL_DIR, INPUTS_DIR, RESULTS_DIR, SAMPLES_DIR, SUPPORTED_MODULES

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
    real_files = list(RESULTS_DIR.glob("*.json"))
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
