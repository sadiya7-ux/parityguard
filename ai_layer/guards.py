"""Outgoing-prompt guards against held-out data leakage and code-fence cleanup."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

_PY_FENCE_RE = re.compile(r"^```(?:python|py)?\s*\n(.*?)\n```$", re.DOTALL | re.IGNORECASE)


class HeldOutLeakError(RuntimeError):
    """Raised when any held-out record identifier or split marker appears in an outgoing prompt."""


class HeldOutSourceError(HeldOutLeakError):
    """Raised when held-out IDs cannot be loaded (missing, unreadable, malformed, or empty)."""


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


def guard_outgoing_prompt(
    prompt: str,
    *,
    heldout_ids: Iterable[int | str] | None = None,
    allow_empty_heldout_for_tests: bool = False,
) -> None:
    """Block any outgoing prompt that lacks held-out IDs or references held-out records."""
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
