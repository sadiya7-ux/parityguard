"""Offline Stage 3 tests for run_arm, experiments, budget, resume, dry-run, and aggregation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_layer import config
from ai_layer.budget import BudgetExceeded, BudgetTracker, estimate_calls
from ai_layer.experiments import (
    COMPLETE_STATUSES,
    INCOMPLETE_STATUSES,
    aggregate_runs,
    median_min_max,
    run_experiments,
)
from ai_layer.gemini_client import DailyQuotaExceeded, FakeGeminiClient, GeminiClient, TransientGeminiError
from ai_layer.guards import HeldOutPromptData
from ai_layer.run_arm import run_arm
from ai_layer.schemas import DiffReport
from tests.fixtures.mock_bundles import FIXTURES_DIR, build_mock_bundle_from_cbl


def _valid_rules_json(bundle) -> str:
    line = next(iter(bundle.source_line_map.keys()))
    return json.dumps(
        {
            "module_name": bundle.module_name,
            "rules": [
                {
                    "rule_id": "R001",
                    "description": "Compute rule",
                    "cobol_file": f"{bundle.module_name}.cbl",
                    "line_start": line,
                    "line_end": line,
                    "paragraph_or_section": "0000-MAIN",
                    "fields": [],
                    "risk_flags": [],
                }
            ],
        }
    )


def test_budget_estimate_and_blocks_before_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """estimate_calls matches A=1, B=1, C=5; BudgetTracker raises BEFORE calling client."""
    b_sup = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    b_unsup = build_mock_bundle_from_cbl(FIXTURES_DIR / "SQLPROG.cbl")
    assert estimate_calls([b_sup, b_unsup], ["A", "B", "C"], runs=2) == 1 * 2 * (1 + 1 + 5)

    budget_path = tmp_path / "budget.json"
    tracker = BudgetTracker(budget_path, call_budget=1)
    client = GeminiClient(log_path=tmp_path / "gemini_calls.jsonl", max_retries=0)
    calls: list[str] = []
    monkeypatch.setattr(client, "_validate_model_catalog", lambda: None)
    monkeypatch.setattr(
        client,
        "_call_api",
        lambda prompt, model: (
            calls.append(model) or "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            1,
            1,
            {"fake": False},
        ),
    )

    def real_ok(py_file: Path, mod: str) -> DiffReport:
        return DiffReport(module=mod, parity=True, total_fields_checked=1, field_mismatches=0, verifier_mode="real")

    m1 = run_arm(
        b_sup, "A", 1, client, real_ok,
        output_root=tmp_path, budget_tracker=tracker, allow_empty_heldout_for_tests=True,
    )
    assert m1["status"] == "PARITY"
    assert calls == [config.MODEL_MAIN]

    # Second run must hit BudgetExceeded BEFORE calling client
    m2 = run_arm(
        b_sup, "A", 2, client, real_ok,
        output_root=tmp_path, budget_tracker=tracker, allow_empty_heldout_for_tests=True,
    )
    assert m2["status"] == "BUDGET_STOP"
    assert calls == [config.MODEL_MAIN]  # Never invoked a second time.
    assert "BudgetExceeded" in m2["failure_details"]["error_type"]


def test_budget_tracker_resets_only_the_per_run_cap(tmp_path: Path) -> None:
    tracker = BudgetTracker(tmp_path / "budget.json", call_budget=5, run_call_cap=2)
    tracker.reserve_call(arm="A", module="M", run_idx=1, step="translate")
    tracker.reserve_call(arm="A", module="M", run_idx=1, step="translate")
    with pytest.raises(BudgetExceeded, match="Run call cap exceeded"):
        tracker.reserve_call(arm="A", module="M", run_idx=1, step="translate")

    tracker.begin_run()
    tracker.reserve_call(arm="A", module="M", run_idx=2, step="translate")
    assert tracker.used_calls == 3


def test_experiments_stop_after_unexpected_run_error(tmp_path: Path) -> None:
    client = FakeGeminiClient.permanent_failure_scenario(
        log_path=tmp_path / "calls.jsonl",
    )
    output_root = tmp_path / "halt"
    summary = run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        module="ROUNDTEST",
        arm="A",
        runs=2,
        resume=True,
        client=client,
        output_root=output_root,
        max_calls_per_run=8,
        allow_empty_heldout_for_tests=True,
    )

    assert summary["stop_reason"].startswith("api_error:")
    assert (output_root / "ROUNDTEST" / "A" / "run_1" / config.PROMPT_VERSION / "run_meta.json").is_file()
    assert not (output_root / "ROUNDTEST" / "A" / "run_2" / config.PROMPT_VERSION / "run_meta.json").exists()


def test_fake_clients_do_not_consume_real_call_budget(tmp_path: Path) -> None:
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    tracker = BudgetTracker(tmp_path / "budget.json", call_budget=1)
    client = FakeGeminiClient(
        responses=["def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}"] * 2,
        log_path=tmp_path / "fake_calls.jsonl",
    )

    def real_ok(py_file: Path, mod: str) -> DiffReport:
        return DiffReport(module=mod, parity=True, total_fields_checked=1, field_mismatches=0, verifier_mode="real")

    for run_idx in (1, 2):
        result = run_arm(
            bundle,
            "A",
            run_idx,
            client,
            real_ok,
            output_root=tmp_path / f"run_{run_idx}",
            budget_tracker=tracker,
            allow_empty_heldout_for_tests=True,
        )
        assert result["status"] == "PARITY"

    assert len(client.calls) == 2
    assert tracker.used_calls == 0
    assert tracker.remaining_daily_calls(config.MODEL_MAIN) == config.LIMITS[config.MODEL_MAIN]["rpd"]


def test_budget_refreshes_stale_limits_and_preserves_120_call_cap(tmp_path: Path) -> None:
    budget_path = tmp_path / "budget.json"
    budget_path.write_text(
        json.dumps(
            {
                "call_budget": 120,
                "used_calls": 2,
                "daily_rpd_limits": {
                    "gemini-2.5-flash": 1500,
                    "gemini-2.5-flash-lite": 1500,
                },
                "history": [],
            }
        ),
        encoding="utf-8",
    )
    tracker = BudgetTracker(budget_path)

    assert tracker.call_budget == 120
    assert tracker.daily_rpd_limits == {
        config.MODEL_MAIN: 500,
        config.MODEL_FALLBACK: 500,
    }
    state = json.loads(budget_path.read_text(encoding="utf-8"))
    assert state["call_budget"] == 120
    assert state["used_calls"] == 2
    assert state["model_limits"] == config.LIMITS


def test_run_call_cap_is_additional_and_preserves_global_cap(tmp_path: Path) -> None:
    tracker = BudgetTracker(tmp_path / "budget.json", run_call_cap=8)
    assert tracker.remaining_calls == 8
    for run_idx in range(1, 9):
        tracker.reserve_call(
            arm="C",
            module="M",
            run_idx=run_idx,
            step="translate",
            model=config.MODEL_MAIN,
        )

    assert tracker.used_calls == 8
    assert tracker.remaining_calls == 0
    state = json.loads((tmp_path / "budget.json").read_text(encoding="utf-8"))
    assert state["call_budget"] == 120
    with pytest.raises(BudgetExceeded, match="Run call cap exceeded"):
        tracker.reserve_call(
            arm="C",
            module="M",
            run_idx=9,
            step="repair",
            model=config.MODEL_MAIN,
        )


def test_budget_persists_across_sessions(tmp_path: Path) -> None:
    """BudgetTracker persists used_calls in budget.json across separate instances."""
    budget_path = tmp_path / "budget.json"
    t1 = BudgetTracker(budget_path, call_budget=2)
    assert t1.reserve_call(arm="A", module="M", run_idx=1, step="translate") == 1
    assert t1.reserve_call(arm="B", module="M", run_idx=1, step="translate") == 2

    # Simulate new session loading the same budget.json
    t2 = BudgetTracker(budget_path, call_budget=2)
    assert t2.used_calls == 2
    assert t2.remaining_calls == 0
    with pytest.raises(BudgetExceeded):
        t2.reserve_call(arm="C", module="M", run_idx=1, step="extract")


def test_budget_enforces_per_model_daily_rpd(tmp_path: Path) -> None:
    tracker = BudgetTracker(
        tmp_path / "daily_budget.json",
        call_budget=100,
        daily_rpd_limits={"flash": 1, "lite": 2},
    )
    tracker.reserve_call(arm="A", module="M", run_idx=1, step="translate", model="flash")
    assert tracker.remaining_daily_calls("flash") == 0
    assert tracker.remaining_daily_calls("lite") == 2
    with pytest.raises(BudgetExceeded, match="Daily RPD exhausted"):
        tracker.reserve_call(arm="B", module="M", run_idx=1, step="translate", model="flash")


def test_daily_quota_429_stops_all_arms_and_persists_resume_state(tmp_path: Path) -> None:
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")

    class QuotaClient:
        calls = 0

        def generate(self, prompt, model, **kwargs):
            self.calls += 1
            raise DailyQuotaExceeded(429, "requests per day quota exhausted")

    client = QuotaClient()
    summary = run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        module="ROUNDTEST",
        arm="ALL",
        runs=1,
        client=client,
        output_root=tmp_path / "out",
        sleep_fn=lambda _: None,
        allow_empty_heldout_for_tests=True,
    )
    run_meta = tmp_path / "out" / "ROUNDTEST" / "A" / "run_1" / config.PROMPT_VERSION / "run_meta.json"
    assert client.calls == 1
    assert list(summary["arms"]) == ["A"]
    assert json.loads(run_meta.read_text(encoding="utf-8"))["status"] == "BUDGET_STOP"


def test_dry_run_isolation_never_touches_real_results(tmp_path: Path) -> None:
    """--dry-run writes under the test temp directory and never modifies results/ai_layer/."""
    real_dir = config.RESULTS_DIR
    before_real = sorted(str(p) for p in real_dir.rglob("*")) if real_dir.exists() else []

    client = FakeGeminiClient(
        responses=[
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            _valid_rules_json(build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")),
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
        ],
        log_path=tmp_path / "dry_calls.jsonl",
    )
    summary = run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        arm="ALL",
        runs=1,
        dry_run=True,
        client=client,
        output_root=tmp_path / "dryrun",
        allow_empty_heldout_for_tests=True,
    )
    after_real = sorted(str(p) for p in real_dir.rglob("*")) if real_dir.exists() else []
    assert before_real == after_real
    assert summary["DRY_RUN"] is True
    dryrun_dir = tmp_path / "dryrun"
    assert (dryrun_dir / "summary.json").exists()
    assert "DRY_RUN: true" in (dryrun_dir / "summary.md").read_text(encoding="utf-8")
    meta = json.loads(
        (dryrun_dir / "ROUNDTEST" / "A" / "run_1" / config.PROMPT_VERSION / "run_meta.json").read_text(encoding="utf-8")
    )
    assert meta["DRY_RUN"] is True
    assert meta["verifier_mode"] == "fixture"
    assert meta["status"] == "UNVERIFIED"  # Fixture fallback never becomes PARITY


def test_resume_skips_complete_and_reruns_incomplete(tmp_path: Path) -> None:
    """Resume skips PARITY/MISMATCH/EXEC_ERROR/UNVERIFIED/UNSUPPORTED; reruns API_ERROR/BUDGET_STOP."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    out_root = tmp_path / "res"

    # Pre-populate run_1..run_5 with all 5 complete statuses and run_6..run_7 with incomplete statuses
    complete_list = sorted(COMPLETE_STATUSES)
    incomplete_list = sorted(INCOMPLETE_STATUSES)
    for idx, st in enumerate(complete_list + incomplete_list, start=1):
        rdir = out_root / bundle.module_name / "A" / f"run_{idx}" / config.PROMPT_VERSION
        rdir.mkdir(parents=True, exist_ok=True)
        (rdir / "run_meta.json").write_text(
            json.dumps(
                {
                    "DRY_RUN": False,
                    "module": bundle.module_name,
                    "arm": "A",
                    "run_idx": idx,
                    "tokens_in": 10,
                    "tokens_out": 10,
                    "tokens_total": 20,
                    "cost_inr": 0.0,
                    "wall_time_s": 0.1,
                    "repair_attempts": 0,
                    "invalid_citations": 0,
                    "status": st,
                }
            ),
            encoding="utf-8",
        )

    client = FakeGeminiClient(
        responses=["def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}"] * 2,
        log_path=tmp_path / "calls.jsonl",
    )

    def real_ok(py_file: Path, mod: str) -> DiffReport:
        return DiffReport(module=mod, parity=True, total_fields_checked=1, field_mismatches=0, verifier_mode="real")

    run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        arm="A",
        runs=len(complete_list) + len(incomplete_list),
        resume=True,
        client=client,
        verifier=real_ok,
        output_root=out_root,
        sleep_fn=lambda _: None,
        allow_empty_heldout_for_tests=True,
    )
    # Only the 2 incomplete runs (API_ERROR, BUDGET_STOP) should have called Gemini!
    assert len(client.calls) == 2
    assert [c["run_idx"] for c in client.calls] == [6, 7]


def test_median_range_math_and_aggregation(tmp_path: Path) -> None:
    """median_min_max and aggregate_runs compute exact median/(min,max) and failed_run_paths."""
    stats = median_min_max([10, 2, 100, 4, 6])
    assert stats == {"median": 6.0, "min": 2.0, "max": 100.0}

    metas = [
        {
            "module": "M1", "arm": "C", "run_idx": 1, "status": "PARITY",
            "wall_time_s": 1.0, "tokens_total": 100, "cost_inr": 0.1,
            "repair_attempts": 0, "invalid_citations": 0,
        },
        {
            "module": "M1", "arm": "C", "run_idx": 2, "status": "MISMATCH",
            "wall_time_s": 3.0, "tokens_total": 300, "cost_inr": 0.3,
            "repair_attempts": 3, "invalid_citations": 2,
        },
        {
            "module": "M1", "arm": "C", "run_idx": 3, "status": "EXEC_ERROR",
            "wall_time_s": 2.0, "tokens_total": 200, "cost_inr": 0.2,
            "repair_attempts": 1, "invalid_citations": 1,
        },
    ]
    agg = aggregate_runs(metas, base_dir=tmp_path, dry_run=False)
    c = agg["arms"]["C"]
    assert c["parity_rate"] == round(1 / 3, 4)
    assert c["time_s"] == {"median": 2.0, "min": 1.0, "max": 3.0}
    assert c["tokens_total"] == {"median": 200.0, "min": 100.0, "max": 300.0}
    assert c["invalid_citations_count"] == 3
    assert len(c["failed_run_paths"]) == 2


def test_failures_persisted_with_traceback_and_c_totals_include_extract_repair(tmp_path: Path) -> None:
    """API_ERROR persists traceback; Arm C sums extract + translate + repair tokens/cost."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")

    # 1. Permanent API failure -> API_ERROR with traceback
    fail_client = FakeGeminiClient.permanent_failure_scenario(log_path=tmp_path / "fail.jsonl")
    fail_meta = run_arm(
        bundle, "A", 1, fail_client,
        output_root=tmp_path / "f", allow_empty_heldout_for_tests=True,
    )
    assert fail_meta["status"] == "API_ERROR"
    assert "Traceback" in fail_meta["failure_details"]["traceback"]

    # 2. Arm C extract + translate + 1 repair -> PARITY with combined tokens
    c_client = FakeGeminiClient(
        responses=[
            _valid_rules_json(bundle),
            "def run(inputs): return {'WS-FINAL-TOTAL': '0.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': '10.56'}",
        ],
        log_path=tmp_path / "c_calls.jsonl",
    )
    eval_calls = {"n": 0}

    def verifier(py_file: Path, mod: str) -> DiffReport:
        eval_calls["n"] += 1
        if eval_calls["n"] == 1:
            return DiffReport(
                module=mod,
                parity=False,
                total_fields_checked=1,
                field_mismatches=1,
                verifier_mode="real",
                diffs=[{"module": mod, "id": 1, "field": "WS-FINAL-TOTAL", "cobol": "10.56", "python": "0.00", "match": False}],
            )
        return DiffReport(module=mod, parity=True, total_fields_checked=1, field_mismatches=0, verifier_mode="real")

    c_meta = run_arm(
        bundle, "C", 1, c_client, verifier,
        output_root=tmp_path / "c", allow_empty_heldout_for_tests=True,
    )
    assert c_meta["status"] == "PARITY"
    assert c_meta["repair_attempts"] == 1
    assert len(c_client.calls) == 3  # extract + translate + repair_1
    run_dir = tmp_path / "c" / bundle.module_name / "C" / "run_1" / config.PROMPT_VERSION
    assert (run_dir / "rules.json").exists()
    assert (run_dir / "code_v1.py").exists()
    assert (run_dir / "code_v2.py").exists()
    assert (run_dir / "diff_v1.json").exists()
    assert (run_dir / "diff_v2.json").exists()
    assert (run_dir / "candidate_attempt_0.py").exists()
    assert (run_dir / "candidate_attempt_1.py").exists()
    assert json.loads((run_dir / "snapshot_attempt_0.json").read_text())["repair_split_mismatches"] == 1
    assert json.loads((run_dir / "snapshot_attempt_1.json").read_text())["repair_split_mismatches"] == 0
    audit_files = list((run_dir / "calls").glob("*.json"))
    assert len(audit_files) == 3
    assert all(
        json.loads(p.read_text(encoding="utf-8"))["prompt_version"] == config.PROMPT_VERSION
        for p in audit_files
    )
    assert c_meta["tokens_total"] > 0


def test_arm_c_saves_all_attempt_snapshots_and_checks_heldout_once(tmp_path: Path) -> None:
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    code = "def run(inputs): return {'WS-FINAL-TOTAL': '0.00'}"
    client = FakeGeminiClient(
        responses=[_valid_rules_json(bundle), code, code, code, code],
        log_path=tmp_path / "snapshot_calls.jsonl",
    )
    repair_calls = 0
    final_calls = 0

    def repair_verifier(py_file: Path, module: str) -> DiffReport:
        nonlocal repair_calls
        repair_calls += 1
        return DiffReport(
            module=module,
            parity=False,
            total_fields_checked=1,
            field_mismatches=1,
            repair_field_mismatches=1,
            verifier_mode="real",
            diffs=[
                {
                    "module": module,
                    "id": 1,
                    "field": "WS-FINAL-TOTAL",
                    "cobol": "1.00",
                    "python": "0.00",
                    "match": False,
                }
            ],
        )

    def final_verifier(py_file: Path, module: str) -> DiffReport:
        nonlocal final_calls
        final_calls += 1
        return DiffReport(
            module=module,
            parity=False,
            total_fields_checked=2,
            field_mismatches=1,
            repair_field_mismatches=0,
            heldout_field_mismatches=1,
            verifier_mode="real",
            diffs=[
                {
                    "module": module,
                    "id": 9000,
                    "field": "WS-FINAL-TOTAL",
                    "cobol": "2.00",
                    "python": "0.00",
                    "match": False,
                }
            ],
        )

    heldout_data = HeldOutPromptData(
        ids=(9000,),
        input_records=({"id": 9000, "split": "heldout", "fields": {}},),
        cobol_outputs=({"id": 9000, "fields": {"WS-FINAL-TOTAL": "123456789.12"}},),
    )
    meta = run_arm(
        bundle,
        "C",
        1,
        client,
        final_verifier,
        repair_verifier=repair_verifier,
        output_root=tmp_path / "snapshots",
        heldout_ids=[9000],
        heldout_prompt_data=heldout_data,
    )

    assert meta["repair_attempts"] == 3
    assert repair_calls == 4
    assert final_calls == 1
    run_dir = tmp_path / "snapshots" / bundle.module_name / "C" / "run_1" / config.PROMPT_VERSION
    for attempt in range(4):
        assert (run_dir / f"candidate_attempt_{attempt}.py").is_file()
        snapshot = json.loads((run_dir / f"snapshot_attempt_{attempt}.json").read_text())
        assert snapshot["repair_split_mismatches"] == 1
    assert len(list((run_dir / "calls").glob("*.json"))) == 5


def test_unsupported_never_calls_gemini_and_hints_off_by_default(tmp_path: Path) -> None:
    """Unsupported module skips Gemini; hints are off by default and equal across arms when enabled."""
    sql_bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "SQLPROG.cbl")
    client = FakeGeminiClient(responses=["{}"], log_path=tmp_path / "calls.jsonl")
    meta = run_arm(sql_bundle, "C", 1, client, output_root=tmp_path / "u")
    assert meta["status"] == "UNSUPPORTED"
    assert len(client.calls) == 0

    hints_dir = tmp_path / "hints"
    hints_dir.mkdir()
    (hints_dir / "ROUNDTEST.md").write_text("Use ROUND_HALF_UP for ROUNDED.", encoding="utf-8")

    # Default: hints off
    c1 = FakeGeminiClient(
        responses=["def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}"] * 3,
        log_path=tmp_path / "no_hints.jsonl",
    )
    run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        arm="ALL",
        runs=1,
        dry_run=True,
        client=c1,
        output_root=tmp_path / "nh",
        hints_dir=hints_dir,
        allow_empty_heldout_for_tests=True,
    )
    assert all("Use ROUND_HALF_UP for ROUNDED." not in c["prompt"] for c in c1.calls)

    # With --use-hints: equivalent hint in A, B, C and recorded in run_meta
    c2 = FakeGeminiClient(
        responses=[
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
            _valid_rules_json(build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")),
            "def run(inputs): return {'WS-FINAL-TOTAL': '1.00'}",
        ],
        log_path=tmp_path / "with_hints.jsonl",
    )
    run_experiments(
        FIXTURES_DIR / "ROUNDTEST.cbl",
        arm="ALL",
        runs=1,
        dry_run=True,
        use_hints=True,
        client=c2,
        output_root=tmp_path / "wh",
        hints_dir=hints_dir,
        allow_empty_heldout_for_tests=True,
    )
    assert all("Use ROUND_HALF_UP for ROUNDED." in c["prompt"] for c in c2.calls)
    for arm_name in ("A", "B", "C"):
        m = json.loads(
            (tmp_path / "wh" / "ROUNDTEST" / arm_name / "run_1" / config.PROMPT_VERSION / "run_meta.json").read_text()
        )
        assert m["hint_usage"]["applied"] is True
        assert m["temperature"] == config.TEMPERATURE
        assert m["top_p"] == config.TOP_P
        assert m["model_ids"]["main"] == config.MODEL_MAIN


def test_zip_upload_fixture_discovery(tmp_path: Path) -> None:
    """Zip upload fixture (bundle_sample.zip) discovers COPYPROG and resolves TESTCPY.cpy."""
    zip_path = FIXTURES_DIR / "bundle_sample.zip"
    assert zip_path.exists()
    client = FakeGeminiClient(
        responses=["def run(inputs): return {'CPY-LINE-TOTAL': '10.00'}"],
        log_path=tmp_path / "zip_calls.jsonl",
    )
    summary = run_experiments(
        zip_path,
        arm="A",
        runs=1,
        dry_run=True,
        client=client,
        output_root=tmp_path / "zip_out",
        allow_empty_heldout_for_tests=True,
    )
    assert summary["arms"]["A"]["total_runs"] == 1
    assert (tmp_path / "zip_out" / "COPYPROG" / "summary.json").exists()


def test_zip_discovery_deduplicates_case_insensitive_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: one physical .cbl fixture produces exactly one bundle and one run even if rglob yields case duplicates."""
    from ai_layer.experiments import _collect_cbl_files, _discover_bundles_from_input

    zip_path = FIXTURES_DIR / "bundle_sample.zip"
    orig_rglob = Path.rglob

    def _windows_like_rglob(self: Path, pattern: str):
        # Simulate Windows case-insensitive rglob returning the same physical file twice
        items = list(orig_rglob(self, pattern))
        if pattern == "*":
            return items + [Path(str(p).replace("COPYPROG.cbl", "copyprog.cbl")) if p.name == "COPYPROG.cbl" else p for p in items]
        return items

    monkeypatch.setattr(Path, "rglob", _windows_like_rglob)
    collected = _collect_cbl_files(FIXTURES_DIR, recursive=True)
    copyprog_hits = [p for p in collected if p.stem.upper() == "COPYPROG"]
    assert len(copyprog_hits) == 1

    bundles = _discover_bundles_from_input(zip_path)
    assert len(bundles) == 1

    client = FakeGeminiClient(
        responses=["def run(inputs): return {'CPY-LINE-TOTAL': '10.00'}"],
        log_path=tmp_path / "dedup_calls.jsonl",
    )
    summary = run_experiments(
        zip_path,
        arm="A",
        runs=1,
        dry_run=True,
        client=client,
        output_root=tmp_path / "dedup_out",
        allow_empty_heldout_for_tests=True,
    )
    assert summary["arms"]["A"]["total_runs"] == 1
    assert len(client.calls) == 1
