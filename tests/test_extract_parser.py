import json
from pathlib import Path

from ai_layer.extract import _first_json_value
from ai_layer.schemas import RulesFile


def test_stray_closing_fence_is_ignored():
    text = '{"module_name": "X", "rules": []}\n```'
    assert _first_json_value(text) == {"module_name": "X", "rules": []}


def test_fenced_json_with_trailing_prose():
    text = '```json\n{"a": 1}\n```\nSome note.'
    assert _first_json_value(text) == {"a": 1}


def test_real_failed_response_now_parses():
    folder = Path("docs/evidence/failed_attempts/CBACT04C_C_run3_attempt1/v2/calls")
    path = next(folder.glob("extract_attempt_1_*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    rules = RulesFile.model_validate_json(json.dumps(_first_json_value(record["response_text"])))
    assert rules.module_name == "CBACT04C"
    assert len(rules.rules) == 26
