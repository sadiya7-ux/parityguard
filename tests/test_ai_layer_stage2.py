"""Offline Stage 2 tests for translate, repair, held-out guard, baselines, and llm shim."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_layer import config
from ai_layer.baselines import run_baseline_a, run_baseline_b
from ai_layer.extract import UnsupportedModuleError, extract_rules
from ai_layer.gemini_client import FakeGeminiClient
from ai_layer.guards import HeldOutLeakError
from ai_layer.repair import MAX_REPRESENTATIVE_DIFFS, repair, select_representative_diffs
from ai_layer.schemas import RulesFile
from ai_layer.translate import translate
from llm import gemini_client as llm_shim
from tests.fixtures.mock_bundles import FIXTURES_DIR, build_mock_bundle_from_cbl


def test_translate_uses_dynamic_contract_appends_adapter_and_flags_ambiguity(tmp_path: Path) -> None:
    """translate() injects io_contract/rules/analysis, appends CLI adapter, and flags warnings."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl").model_copy(
        update={"warnings": ["Minor formatting warning"]}
    )
    rules = RulesFile(module_name=bundle.module_name, rules=[])
    client = FakeGeminiClient(
        responses=[
            "```python\n"
            "from decimal import Decimal, ROUND_HALF_UP\n"
            "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
            "    return {'WS-FINAL-TOTAL': '10.00'}\n"
            "```"
        ],
        log_path=tmp_path / "calls.jsonl",
    )

    code, gen_res = translate(bundle, rules, client=client, run_idx=1, allow_empty_heldout_for_tests=True)
    assert gen_res.model == config.MODEL_MAIN
    assert 'if __name__ == "__main__":' in code
    assert "# AMBIGUITY/WARNING: Minor formatting warning" in code
    assert bundle.io_contract.outputs[0].name in client.calls[0]["prompt"]


def test_incomplete_module_cannot_be_translated(tmp_path: Path) -> None:
    """Incomplete modules (e.g., unresolved copybook) never call Gemini."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl").model_copy(
        update={"status": "incomplete", "warnings": ["Unresolved copybook: MISSINGCPY"]}
    )
    rules = RulesFile(module_name=bundle.module_name, rules=[])
    client = FakeGeminiClient(responses=["def run(inputs): return {}"], log_path=tmp_path / "calls.jsonl")

    with pytest.raises(UnsupportedModuleError):
        translate(bundle, rules, client=client)
    assert len(client.calls) == 0


def test_repair_gets_only_max_10_grouped_repair_set_diffs(tmp_path: Path) -> None:
    """select_representative_diffs groups by field and caps at 10 repair-set diffs."""
    diffs = []
    for i in range(1, 25):
        diffs.append(
            {
                "module": "MOD",
                "id": i,
                "split": "repair",
                "field": "FIELD-A" if i % 2 == 0 else "FIELD-B",
                "cobol": f"{i}.00",
                "python": f"{i}.01",
                "match": False,
                "input_snapshot": {"X": str(i)},
            }
        )
    selected = select_representative_diffs(diffs, allow_empty_heldout_for_tests=True)
    assert len(selected) == MAX_REPRESENTATIVE_DIFFS
    fields_seen = {d["field"] for d in selected}
    assert fields_seen == {"FIELD-A", "FIELD-B"}


def test_heldout_leak_guard_blocks_repair_and_outgoing_prompts(tmp_path: Path) -> None:
    """Held-out record IDs and split markers are blocked in repair() and all outgoing prompts."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "COMP3CALC.cbl")
    rules = RulesFile(module_name=bundle.module_name, rules=[])
    client = FakeGeminiClient(responses=["def run(inputs): return {}"], log_path=tmp_path / "calls.jsonl")

    # 1. Held-out split marker in diff row
    with pytest.raises(HeldOutLeakError):
        repair(
            bundle,
            rules,
            bundle.io_contract,
            "def run(inputs): return {}",
            [{"id": 301, "split": "heldout", "field": "WS-TOTAL-DUE", "cobol": "1.00", "python": "2.00", "match": False}],
            client=client,
        )
    assert len(client.calls) == 0

    # 2. Held-out record ID in diff row
    with pytest.raises(HeldOutLeakError):
        repair(
            bundle,
            rules,
            bundle.io_contract,
            "def run(inputs): return {}",
            [{"id": 405, "split": "repair", "field": "WS-TOTAL-DUE", "cobol": "1.00", "python": "2.00", "match": False}],
            heldout_ids=[405],
            client=client,
        )
    assert len(client.calls) == 0

    # 3. Held-out token injected into prev_code outgoing prompt
    with pytest.raises(HeldOutLeakError):
        repair(
            bundle,
            rules,
            bundle.io_contract,
            "# leaked HELDOUT_REC_999\ndef run(inputs): return {}",
            [{"id": 1, "split": "repair", "field": "WS-TOTAL-DUE", "cobol": "1.00", "python": "2.00", "match": False}],
            heldout_ids=["HELDOUT_REC_999"],
            client=client,
        )
    assert len(client.calls) == 0


def test_max_3_repairs_enforced(tmp_path: Path) -> None:
    """Attempts 1..3 call Gemini; attempt 4 returns exhausted=True without calling Gemini."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    rules = RulesFile(module_name=bundle.module_name, rules=[])
    client = FakeGeminiClient(
        responses=[
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': '2.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': '3.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': 'SHOULD_NOT_RUN'}",
        ],
        log_path=tmp_path / "calls.jsonl",
    )
    diffs = [{"id": 1, "split": "repair", "field": "WS-FINAL-TOTAL", "cobol": "10.00", "python": "0.00", "match": False}]

    prev = "def run(inputs): return {'WS-FINAL-TOTAL': '0.00'}"
    for attempt in (1, 2, 3):
        out = repair(
            bundle, rules, bundle.io_contract, prev, diffs,
            attempt=attempt, client=client, allow_empty_heldout_for_tests=True,
        )
        assert out.exhausted is False
        assert out.status == "REPAIRED"
        prev = out.code

    out4 = repair(
        bundle, rules, bundle.io_contract, prev, diffs,
        attempt=4, client=client, allow_empty_heldout_for_tests=True,
    )
    assert out4.exhausted is True
    assert out4.status == "MISMATCH"
    assert out4.gen_result is None
    assert len(client.calls) == 3


def test_baselines_and_fairness_across_arms(tmp_path: Path) -> None:
    """A has no expert guidance; B has generic guidance only; A/B/C share model & inputs."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "COMP3CALC.cbl")
    rules = RulesFile(module_name=bundle.module_name, rules=[])
    client = FakeGeminiClient(
        responses=[
            "def run(inputs): return {'WS-TOTAL-DUE': '1.00'}",
            "def run(inputs): return {'WS-TOTAL-DUE': '1.00'}",
            "def run(inputs): return {'WS-TOTAL-DUE': '1.00'}",
        ],
        log_path=tmp_path / "calls.jsonl",
    )

    _, res_a = run_baseline_a(bundle, client=client, run_idx=1, allow_empty_heldout_for_tests=True)
    _, res_b = run_baseline_b(bundle, client=client, run_idx=1, allow_empty_heldout_for_tests=True)
    _, res_c = translate(bundle, rules, client=client, run_idx=1, allow_empty_heldout_for_tests=True)

    prompt_a = client.calls[0]["prompt"]
    prompt_b = client.calls[1]["prompt"]
    prompt_c = client.calls[2]["prompt"]

    # A has no expert guidance in its template or rendered prompt (apart from COBOL source itself)
    from ai_layer.prompt_renderer import load_prompt_template, result_pic_facts

    tmpl_a = load_prompt_template("baseline_a")
    tmpl_b = load_prompt_template("baseline_b")
    for term in ("ROUND_DOWN", "ROUND_HALF_UP", "ON SIZE ERROR", "COMP-3", "rules.json", "Decimal"):
        assert term not in tmpl_a

    # B has generic COBOL guidance only
    for term in ("Decimal", "ROUND_DOWN", "ROUND_HALF_UP", "ON SIZE ERROR", "COMP-3"):
        assert term in tmpl_b
        assert term in prompt_b
    assert "rules.json" not in tmpl_b

    # Fair settings across A, B, C
    assert client.calls[0]["model"] == client.calls[1]["model"] == client.calls[2]["model"] == config.MODEL_MAIN
    assert res_a.prompt_version == res_b.prompt_version == res_c.prompt_version == config.PROMPT_VERSION
    assert bundle.numbered_source in prompt_a
    assert bundle.numbered_source in prompt_b
    assert bundle.numbered_source in prompt_c
    expected_pic_facts = result_pic_facts(bundle.analysis_json, bundle.io_contract)
    assert expected_pic_facts in prompt_b
    assert expected_pic_facts in prompt_c
    assert "high-order digits" in prompt_b
    assert "high-order digits" in prompt_c
    assert "result_pic_facts" not in prompt_a
    assert config.PROMPT_VERSION == "v2"


def test_broken_then_repaired_end_to_end(tmp_path: Path) -> None:
    """Fake broken-then-repaired scenario runs extract -> translate -> execute -> repair -> execute."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    valid_line = next(iter(bundle.source_line_map.keys()))

    rules_json = json.dumps(
        {
            "module_name": bundle.module_name,
            "rules": [
                {
                    "rule_id": "R001",
                    "description": "Compute rounded final total",
                    "cobol_file": "ROUNDTEST.cbl",
                    "line_start": valid_line,
                    "line_end": valid_line,
                    "paragraph_or_section": "1000-CALC",
                    "fields": [{"name": "WS-FINAL-TOTAL", "pic": "PIC S9(07)V99"}],
                    "risk_flags": [],
                }
            ],
        }
    )
    broken_code = (
        "from decimal import Decimal, ROUND_DOWN\n"
        "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
        "    base = Decimal(inputs['WS-BASE-PRICE'])\n"
        "    tax = Decimal(inputs['WS-TAX-RATE'])\n"
        "    val = (base * (Decimal('1') + tax)).quantize(Decimal('0.01'), rounding=ROUND_DOWN)\n"
        "    return {'WS-FINAL-TOTAL': f'{val:.2f}'}\n"
    )
    repaired_code = (
        "from decimal import Decimal, ROUND_HALF_UP\n"
        "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
        "    base = Decimal(inputs['WS-BASE-PRICE'])\n"
        "    tax = Decimal(inputs['WS-TAX-RATE'])\n"
        "    val = (base * (Decimal('1') + tax)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n"
        "    return {'WS-FINAL-TOTAL': f'{val:.2f}'}\n"
    )

    client = FakeGeminiClient.broken_then_repaired_scenario(
        rules_json=rules_json,
        broken_code=broken_code,
        repaired_code=repaired_code,
        log_path=tmp_path / "calls.jsonl",
    )

    rules, _ = extract_rules(bundle, client=client, run_idx=1, allow_empty_heldout_for_tests=True)
    code_v1, _ = translate(bundle, rules, client=client, run_idx=1, allow_empty_heldout_for_tests=True)

    in_file = tmp_path / "inputs.jsonl"
    in_file.write_text(
        json.dumps({"id": 1, "split": "repair", "fields": {"WS-BASE-PRICE": "10.00", "WS-TAX-RATE": "0.055"}}) + "\n",
        encoding="utf-8",
    )
    py_v1 = tmp_path / "v1.py"
    py_v1.write_text(code_v1, encoding="utf-8")

    out1 = json.loads(subprocess.check_output([sys.executable, str(py_v1), str(in_file)], text=True).strip())
    # 10.00 * 1.055 = 10.550 -> 10.55; try 10.01 * 1.055 = 10.56055, or 10.00 * 1.0555 = 10.555
    in_file.write_text(
        json.dumps({"id": 1, "split": "repair", "fields": {"WS-BASE-PRICE": "10.00", "WS-TAX-RATE": "0.0555"}}) + "\n",
        encoding="utf-8",
    )
    out1 = json.loads(subprocess.check_output([sys.executable, str(py_v1), str(in_file)], text=True).strip())
    assert out1["fields"]["WS-FINAL-TOTAL"] == "10.55"  # Broken: truncated instead of rounded

    diffs = [
        {
            "id": 1,
            "split": "repair",
            "field": "WS-FINAL-TOTAL",
            "cobol": "10.56",
            "python": out1["fields"]["WS-FINAL-TOTAL"],
            "match": False,
        }
    ]
    repair_out = repair(
        bundle, rules, bundle.io_contract, code_v1, diffs,
        attempt=1, client=client, allow_empty_heldout_for_tests=True,
    )
    assert repair_out.status == "REPAIRED"

    py_v2 = tmp_path / "v2.py"
    py_v2.write_text(repair_out.code, encoding="utf-8")
    out2 = json.loads(subprocess.check_output([sys.executable, str(py_v2), str(in_file)], text=True).strip())
    assert out2["fields"]["WS-FINAL-TOTAL"] == "10.56"  # Parity reached after repair


def test_llm_shim_contract_signatures(tmp_path: Path) -> None:
    """llm/gemini_client.py shim delegates CONTRACT.md signatures to ai_layer."""
    src = "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. SHIMTEST.\n"
    client = FakeGeminiClient(
        responses=[
            json.dumps({"module_name": "SHIMTEST", "rules": []}),
            "def run(inputs: dict[str, str]) -> dict[str, str]:\n    return {}\n",
            "def run(inputs: dict[str, str]) -> dict[str, str]:\n    return {}\n",
        ],
        log_path=tmp_path / "calls.jsonl",
    )
    rules = llm_shim.extract_rules(src, client=client, allow_empty_heldout_for_tests=True)
    assert rules["module_name"] == "SHIMTEST"
    code_a = llm_shim.translate(src, rules, "A", client=client, allow_empty_heldout_for_tests=True)
    assert 'if __name__ == "__main__":' in code_a
    repaired = llm_shim.repair(src, code_a, [], client=client, allow_empty_heldout_for_tests=True)
    assert "def run(" in repaired
