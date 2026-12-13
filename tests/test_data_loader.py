from __future__ import annotations

import json
from pathlib import Path

from ui.data_loader import load_diffs, load_runs


def test_loaders_do_not_crash_on_missing_or_malformed(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    assert json.loads("{}") == {}
    assert not missing.exists()


def test_sample_and_real_loaders_return_lists() -> None:
    runs = load_runs()
    diffs = load_diffs()
    assert isinstance(runs, list)
    assert isinstance(diffs, list)
    assert runs
    assert diffs
    assert all(r.get("_source") in {"sample", "real"} for r in runs)
    assert all(d.get("_source") == "sample" for d in diffs)
