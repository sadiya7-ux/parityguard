"""Stage 4 tests: real-verifier integration, real generator held-out format, and --smoke guards."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ai_layer import config
from ai_layer.adapter import append_cli_adapter, evaluate
from ai_layer.budget import BudgetExceeded
from ai_layer.experiments import run_experiments, run_preflight
from ai_layer.gemini_client import FakeGeminiClient, GeminiClient
from ai_layer.guards import (
    HeldOutLeakError,
    HeldOutPromptData,
    HeldOutSourceError,
    guard_outgoing_prompt,
    load_heldout_ids_from_jsonl,
)
from ai_layer.repair import select_representative_diffs
from ai_layer.run_arm import _repair_set_diffs_from_report, run_arm
from ai_layer.schemas import DiffReport, DiffRow
from tests.fixtures.mock_bundles import (
    FIXTURES_DIR,
    REPO_ROOT,
    build_carddemo_mock_bundle,
    build_mock_bundle_from_cbl,
)


def _cbact04c_run_from_reference(*, broken: bool = False) -> str:
    """Wrap cobol/reference/cbact04c_ref.py logic (read-only) in the Stage 1 `def run` contract."""
    ref_path = REPO_ROOT / "cobol" / "reference" / "cbact04c_ref.py"
    assert ref_path.exists()
    if not broken:
        return (
            "from decimal import Decimal, ROUND_DOWN\n"
            "from cobol.reference.cbact04c_ref import compute_monthly_int\n"
            "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
            "    rate = inputs.get('DIS-INT-RATE', inputs.get('RATE', '0.00'))\n"
            "    return {'WS-MONTHLY-INT': compute_monthly_int(inputs['TRAN-CAT-BAL'], rate)}\n"
        )
    return (
        "from decimal import Decimal, ROUND_HALF_UP\n"
        "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
        "    bal = Decimal(inputs['TRAN-CAT-BAL'])\n"
        "    rate = Decimal(inputs.get('DIS-INT-RATE', inputs.get('RATE', '0.00')))\n"
        "    val = ((bal * rate) / Decimal(1200)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n"
        "    return {'WS-MONTHLY-INT': f'{val:.2f}'}\n"
    )


def test_real_verifier_with_carddemo_reference_and_broken_diff(tmp_path: Path) -> None:
    """Prove translate -> append_cli_adapter -> cobol/verify.py -> typed diff -> PARITY/repair."""
    bundle = build_carddemo_mock_bundle("CBACT04C")
    ref_code = _cbact04c_run_from_reference(broken=False)
    broken_code = _cbact04c_run_from_reference(broken=True)

    py_ref = tmp_path / "ref_cand.py"
    py_ref.write_text(append_cli_adapter(ref_code), encoding="utf-8")

    if shutil.which("cobc") is None:
        with pytest.raises(RuntimeError, match="cobc") as exc_info:
            evaluate(py_ref, "CBACT04C")
        pytest.skip(f"cobc unavailable on PATH: {exc_info.value}")

    # When cobc IS available, run real verification for both reference and broken->repaired
    report_ok = evaluate(py_ref, "CBACT04C")
    assert report_ok.verifier_mode == "real"
    assert report_ok.parity is True
    repair_report = evaluate(py_ref, "CBACT04C", record_split="repair")
    assert repair_report.total_fields_checked == 300
    assert repair_report.heldout_field_mismatches == 0
    assert all(1 <= row.id <= 300 for row in repair_report.diffs)

    valid_line = next(iter(bundle.source_line_map.keys()))
    rules_json = json.dumps(
        {
            "module_name": "CBACT04C",
            "rules": [
                {
                    "rule_id": "R001",
                    "description": "Monthly interest without ROUNDED",
                    "cobol_file": "CBACT04C.cbl",
                    "line_start": valid_line,
                    "line_end": valid_line,
                    "paragraph_or_section": "1050-UPDATE-ACCOUNT",
                    "fields": [{"name": "WS-MONTHLY-INT", "pic": "PIC S9(09)V99"}],
                    "risk_flags": ["COMPUTE_NO_ROUNDED"],
                }
            ],
        }
    )
    client = FakeGeminiClient(
        responses=[rules_json, broken_code, ref_code],
        log_path=tmp_path / "real_verify_calls.jsonl",
    )
    real_inputs = REPO_ROOT / "data" / "inputs" / "CBACT04C.jsonl"
    heldout_ids = load_heldout_ids_from_jsonl(real_inputs)
    meta = run_arm(
        bundle,
        "C",
        1,
        client,
        output_root=tmp_path / "out",
        heldout_ids=heldout_ids,
    )
    assert meta["verifier_mode"] == "real"
    assert meta["status"] == "PARITY"
    assert meta["repair_attempts"] == 1


def test_heldout_guard_matches_real_generator_jsonl() -> None:
    """Verify held-out guard against real data/inputs/CBACT04C.jsonl format (ids 301..500)."""
    real_inputs = REPO_ROOT / "data" / "inputs" / "CBACT04C.jsonl"
    assert real_inputs.exists()
    heldout_ids = load_heldout_ids_from_jsonl(real_inputs)
    assert len(heldout_ids) == 200
    assert heldout_ids[0] == 301 and heldout_ids[-1] == 500

    # cobol/diff.py omits 'split' from diff rows; _repair_set_diffs_from_report must exclude heldout_ids
    report = DiffReport(
        module="CBACT04C",
        parity=False,
        total_fields_checked=2,
        field_mismatches=2,
        verifier_mode="real",
        diffs=[
            DiffRow(module="CBACT04C", id=17, field="WS-MONTHLY-INT", cobol="0.07", python="0.08", match=False),
            DiffRow(module="CBACT04C", id=301, field="WS-MONTHLY-INT", cobol="0.00", python="0.01", match=False),
        ],
    )
    filtered = _repair_set_diffs_from_report(report, heldout_ids=set(heldout_ids))
    assert [r["id"] for r in filtered] == [17]

    with pytest.raises(HeldOutLeakError):
        guard_outgoing_prompt('{"id": 301, "cobol": "0.00"}', heldout_ids=heldout_ids)
    with pytest.raises(HeldOutLeakError):
        guard_outgoing_prompt("Mismatch on id=301", heldout_ids=heldout_ids)


def test_heldout_input_and_cobol_output_values_are_blocked() -> None:
    heldout_input = {
        "id": 9001,
        "split": "heldout",
        "fields": {"TRAN-CAT-BAL": "987654321.23"},
    }
    heldout_output = {
        "id": 9001,
        "fields": {"WS-MONTHLY-INT": "876543210.98"},
        "error": None,
    }
    with pytest.raises(HeldOutLeakError, match="held-out input value"):
        guard_outgoing_prompt(
            "Context value 987654321.23",
            heldout_ids=[9001],
            heldout_input_records=[heldout_input],
        )
    with pytest.raises(HeldOutLeakError, match="held-out COBOL output"):
        guard_outgoing_prompt(
            'Example: "876543210.98"',
            heldout_ids=[9001],
            heldout_cobol_outputs=[heldout_output],
        )


def test_run_arm_blocks_value_leak_before_gemini_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    client = GeminiClient(
        log_path=tmp_path / "gemini_calls.jsonl",
        max_retries=0,
    )
    network_calls: list[str] = []
    monkeypatch.setattr(client, "_validate_model_catalog", lambda: network_calls.append("catalog"))
    monkeypatch.setattr(client, "_call_api", lambda prompt, model: network_calls.append("generate"))
    heldout_data = HeldOutPromptData(
        ids=(9001,),
        input_records=(
            {
                "id": 9001,
                "split": "heldout",
                "fields": {"TRAN-CAT-BAL": "987654321.23"},
            },
        ),
        cobol_outputs=(),
    )
    meta = run_arm(
        bundle,
        "A",
        1,
        client,
        output_root=tmp_path / "blocked",
        heldout_ids=[9001],
        heldout_prompt_data=heldout_data,
        use_hints=True,
        hint_text="held-out value: 987654321.23",
    )
    assert meta["status"] == "EXEC_ERROR"
    assert "held-out input value" in meta["failure_details"]["message"]
    assert network_calls == []
    assert client.api_attempts == 0


def test_smoke_mode_guards_and_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--smoke enforces strict pre-flight checks, typed confirmation, and never prints API key."""
    cbl = REPO_ROOT / "tests" / "fixtures" / "ROUNDTEST.cbl"

    with pytest.raises(ValueError, match="Cannot combine --dry-run and --smoke"):
        run_experiments(cbl, module="ROUNDTEST", arm="A", runs=1, dry_run=True, smoke=True, output_root=tmp_path)

    with pytest.raises(ValueError, match="--smoke requires"):
        run_experiments(cbl, module="ROUNDTEST", arm="C", runs=1, smoke=True, output_root=tmp_path)

    # Validate smoke preflight still rejects a TODO model, despite the pinned default.
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-smoke-key")
    monkeypatch.setattr("ai_layer.experiments.MODEL_MAIN", "TODO_TEST_MODEL")
    with pytest.raises(ValueError, match="TODO"):
        run_experiments(cbl, module="ROUNDTEST", arm="A", runs=1, smoke=True, output_root=tmp_path)

    # Patch MODEL_MAIN to a non-TODO value and test aborted confirmation + budget check
    monkeypatch.setattr("ai_layer.experiments.MODEL_MAIN", "gemini-test-flash")
    client = FakeGeminiClient(
        responses=["def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}"],
        log_path=tmp_path / "smoke_calls.jsonl",
    )

    with pytest.raises(RuntimeError, match="aborted"):
        run_experiments(
            cbl, module="ROUNDTEST", arm="A", runs=1, smoke=True,
            client=client, output_root=tmp_path, confirm_fn=lambda _: "NO",
        )
    assert len(client.calls) == 0

    with pytest.raises(BudgetExceeded):
        run_experiments(
            cbl, module="ROUNDTEST", arm="A", runs=1, smoke=True,
            client=client, output_root=tmp_path / "b0", call_budget=0, confirm_fn=lambda _: "SMOKE",
        )

    # Valid confirmation runs 1 call and never leaks API key in stdout
    run_experiments(
        cbl, module="ROUNDTEST", arm="A", runs=1, smoke=True,
        client=client,
        verifier=lambda p, m: DiffReport(module=m, parity=True, total_fields_checked=1, field_mismatches=0, verifier_mode="fixture"),
        output_root=tmp_path / "ok",
        confirm_fn=lambda _: "SMOKE",
        allow_empty_heldout_for_tests=True,
    )
    assert len(client.calls) == 1
    out = capsys.readouterr().out
    assert "super-secret-smoke-key" not in out


def test_fail_closed_heldout_missing_empty_malformed_and_normal(tmp_path: Path) -> None:
    """Fail-closed held-out filtering: missing, empty, malformed, no-heldout raise; normal passes."""
    # 1. Missing file
    with pytest.raises(HeldOutSourceError, match="not found"):
        load_heldout_ids_from_jsonl(tmp_path / "missing.jsonl")

    # 2. Empty file
    empty_file = tmp_path / "empty.jsonl"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(HeldOutSourceError, match="empty"):
        load_heldout_ids_from_jsonl(empty_file)

    # 3. Malformed JSON line
    bad_file = tmp_path / "malformed.jsonl"
    bad_file.write_text('{"id": 1, "split": "repair"}\n{not valid json\n', encoding="utf-8")
    with pytest.raises(HeldOutSourceError, match="Malformed JSON"):
        load_heldout_ids_from_jsonl(bad_file)

    # 4. File with only repair records (no heldout ids)
    no_heldout = tmp_path / "no_heldout.jsonl"
    no_heldout.write_text('{"id": 1, "split": "repair", "fields": {}}\n', encoding="utf-8")
    with pytest.raises(HeldOutSourceError, match="No held-out records"):
        load_heldout_ids_from_jsonl(no_heldout)

    # 5. Repair diff selection and outgoing prompt fail closed without heldout_ids
    with pytest.raises(HeldOutSourceError):
        select_representative_diffs([{"id": 1, "field": "F", "cobol": "1", "python": "2", "match": False}])
    with pytest.raises(HeldOutSourceError):
        guard_outgoing_prompt("some prompt")

    # 6. Normal case
    good = tmp_path / "good.jsonl"
    good.write_text(
        '{"id": 1, "split": "repair", "fields": {}}\n{"id": 301, "split": "heldout", "fields": {}}\n',
        encoding="utf-8",
    )
    ids = load_heldout_ids_from_jsonl(good)
    assert ids == [301]
    guard_outgoing_prompt('{"id": 1}', heldout_ids=ids)


def test_preflight_command_and_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--preflight prints config, LIMITS, REQUEST_INTERVAL, budget, cobc, data_inputs, PASS/FAIL."""
    in_dir = tmp_path / "inputs"
    in_dir.mkdir()
    bpath = tmp_path / "budget.json"
    passed, report = run_preflight(budget_path=bpath, inputs_dir=in_dir)
    out = capsys.readouterr().out
    assert "MODEL_EXTRACT:" in out
    assert "MODEL_MAIN:" in out
    assert "LIMITS:" in out
    assert "REQUEST_INTERVAL:" in out
    assert "REMAINING_BUDGET:" in out
    assert "COBC:" in out
    assert "DATA_INPUTS:" in out
    assert "PREFLIGHT:" in out
    assert passed is False  # TODO models & missing tmp inputs
    assert report["status"] == "FAIL"
