from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ui.config import REVIEW_STORE

_THREAD_LOCK = threading.RLock()


def _read_json_strict(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError(f"Review decision file must contain a JSON list: {path}")
    if not all(isinstance(item, dict) for item in value):
        raise ValueError(f"Review decision file contains a non-object entry: {path}")
    return value


def load_decisions(path: Path = REVIEW_STORE) -> list[dict[str, Any]]:
    try:
        return _read_json_strict(path)
    except (json.JSONDecodeError, OSError, ValueError):
        return []


def _acquire_write_lock(path: Path, timeout_s: float = 10.0) -> Path:
    lock_path = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return lock_path
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 30:
                    lock_path.unlink(missing_ok=True)
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Could not acquire review store lock: {lock_path}")
            time.sleep(0.05)


def save_decision(
    *,
    record_id: Any,
    module: str,
    field: str,
    previous_value: Any,
    corrected_value: Any = None,
    decision: str,
    explanation: str,
    path: Path = REVIEW_STORE,
) -> dict[str, Any]:
    decision = decision.strip().upper()
    if decision not in {"ACCEPT", "EDIT", "REJECT"}:
        raise ValueError("Decision must be ACCEPT, EDIT, or REJECT")
    if not str(record_id).strip():
        raise ValueError("Record ID is required")
    if not str(field).strip():
        raise ValueError("Field is required")
    if decision in {"EDIT", "REJECT"} and not explanation.strip():
        raise ValueError("EDIT and REJECT decisions require an explanation")
    if decision == "EDIT" and corrected_value is None:
        raise ValueError("EDIT decisions require a corrected value")

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "record_id": str(record_id),
        "module": str(module),
        "field": str(field),
        "previous_value": None if previous_value is None else str(previous_value),
        "corrected_value": None if corrected_value is None else str(corrected_value),
        "decision": decision,
        "explanation": explanation.strip(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path: Path | None = None
    with _THREAD_LOCK:
        lock_path = _acquire_write_lock(path)
        try:
            decisions = _read_json_strict(path)
            key = (entry["record_id"], entry["module"], entry["field"])
            decisions = [
                d for d in decisions
                if (str(d.get("record_id")), str(d.get("module")), str(d.get("field"))) != key
            ]
            decisions.append(entry)
            fd, tmp_name = tempfile.mkstemp(prefix="review_", suffix=".json", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(decisions, fh, indent=2)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_name, path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        finally:
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass
    return entry
