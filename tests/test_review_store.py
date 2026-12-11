from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from ui.review_store import load_decisions, save_decision


@pytest.mark.parametrize("decision", ["ACCEPT", "EDIT", "REJECT"])
def test_accept_edit_reject_persist(tmp_path: Path, decision: str) -> None:
    path = tmp_path / "decisions.json"
    corrected = "0.07" if decision == "EDIT" else None
    explanation = "Reviewed against field evidence" if decision != "ACCEPT" else ""
    entry = save_decision(
        record_id=17,
        module="CBACT04C",
        field="WS-MONTHLY-INT",
        previous_value="0.08",
        corrected_value=corrected,
        decision=decision,
        explanation=explanation,
        path=path,
    )
    assert entry["decision"] == decision
    assert json.loads(path.read_text(encoding="utf-8"))[0]["timestamp"]
    assert len(load_decisions(path)) == 1


def test_duplicate_decision_updates_not_appends(tmp_path: Path) -> None:
    path = tmp_path / "decisions.json"
    save_decision(record_id=17, module="CBACT04C", field="WS-MONTHLY-INT",
                  previous_value="0.08", decision="ACCEPT", explanation="", path=path)
    save_decision(record_id=17, module="CBACT04C", field="WS-MONTHLY-INT",
                  previous_value="0.08", decision="REJECT", explanation="Incorrect result",
                  path=path)
    decisions = load_decisions(path)
    assert len(decisions) == 1
    assert decisions[0]["decision"] == "REJECT"


def test_edit_and_reject_require_explanation(tmp_path: Path) -> None:
    path = tmp_path / "decisions.json"
    with pytest.raises(ValueError):
        save_decision(record_id=17, module="CBACT04C", field="WS-MONTHLY-INT",
                      previous_value="0.08", decision="EDIT", corrected_value="0.07",
                      explanation="", path=path)


def test_malformed_json_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "decisions.json"
    path.write_text("{malformed", encoding="utf-8")
    assert load_decisions(path) == []
    with pytest.raises(json.JSONDecodeError):
        save_decision(record_id=17, module="CBACT04C", field="WS-MONTHLY-INT",
                      previous_value="0.08", decision="ACCEPT", explanation="", path=path)
    assert path.read_text(encoding="utf-8") == "{malformed"


def test_concurrent_decisions_are_not_corrupted(tmp_path: Path) -> None:
    path = tmp_path / "decisions.json"
    errors = []

    def worker(index: int) -> None:
        try:
            save_decision(record_id=index, module="CBACT04C",
                          field=f"FIELD-{index}", previous_value="old",
                          decision="ACCEPT", explanation="", path=path)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    decisions = load_decisions(path)
    assert len(decisions) == 12
