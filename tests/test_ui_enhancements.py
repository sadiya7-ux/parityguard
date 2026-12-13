from __future__ import annotations

from ui.data_loader import (
    load_budget_and_failures,
    load_code_artifacts,
    load_mutant_study,
    load_oracle_risk,
    load_real_diffs,
    load_repair_trajectories,
    load_rules,
)
from ui.live_sandbox import run_module_comparison


def test_real_artifact_loaders_for_cbact04c() -> None:
    real_diffs = load_real_diffs("CBACT04C", include_initial=True, max_runs_per_arm=1)
    assert len(real_diffs) >= 1500
    assert any(r.get("arm") == "A" and r.get("match") is False for r in real_diffs)
    assert all(r.get("match") is True for r in real_diffs if r.get("arm") == "C" and r.get("stage") == "Final")

    trajectories = load_repair_trajectories("CBACT04C")
    assert len(trajectories) >= 5
    assert any(t["repair_split_mismatches"] > 0 and t["attempt"] == 0 for t in trajectories)
    assert any(t["repair_split_mismatches"] == 0 and t["attempt"] >= 1 for t in trajectories)

    rules = load_rules("CBACT04C")
    assert len(rules) >= 1
    assert any(r.get("rule_id") == "R003" for r in rules)

    code = load_code_artifacts("CBACT04C")
    assert "COBOL Source" in code
    assert "Arm C (ParityGuard Repaired)" in code

    mutants = load_mutant_study()
    assert mutants and mutants["caught_count"] == 20 and mutants["total_mutants"] == 20

    oracle = load_oracle_risk()
    assert oracle and oracle["total_cases"] == 10 and oracle["agrees_std_ibm"] == 6

    audit = load_budget_and_failures()
    assert "budget" in audit and "failures" in audit


def test_live_sandbox_catches_rounding_and_overflow_in_arm_a_and_passes_arm_c() -> None:
    rounding = run_module_comparison("CBACT04C", {"TRAN-CAT-BAL": "15.00", "DIS-INT-RATE": "6.00"})
    by_arm = {r["Arm"]: r for r in rounding}
    assert by_arm["Oracle"]["Outputs"]["WS-MONTHLY-INT"] == "0.07"
    assert by_arm["A"]["Outputs"]["WS-MONTHLY-INT"] == "0.08"
    assert by_arm["A"]["Match"] is False
    assert by_arm["C"]["Outputs"]["WS-MONTHLY-INT"] == "0.07"
    assert by_arm["C"]["Match"] is True

    overflow = run_module_comparison("CBACT04C", {"TRAN-CAT-BAL": "740740734.33", "DIS-INT-RATE": "2000.00"})
    by_arm_ov = {r["Arm"]: r for r in overflow}
    assert by_arm_ov["Oracle"]["Outputs"]["WS-MONTHLY-INT"] == "234567890.55"
    assert by_arm_ov["A"]["Match"] is False
    assert by_arm_ov["C"]["Outputs"]["WS-MONTHLY-INT"] == "234567890.55"
    assert by_arm_ov["C"]["Match"] is True


def test_live_sandbox_works_for_cbtrn02c_and_cbtrn03c_reference() -> None:
    r2 = run_module_comparison(
        "CBTRN02C",
        {
            "DALYTRAN-AMT": "125.50", "DALYTRAN-ORIG-TS": "2026-06-15-10.00.00.000000",
            "ACCT-CURR-BAL": "1000.00", "ACCT-CREDIT-LIMIT": "5000.00",
            "ACCT-CURR-CYC-CREDIT": "0.00", "ACCT-CURR-CYC-DEBIT": "0.00",
            "ACCT-EXPIRAION-DATE": "2028-12-31", "TRAN-CAT-BAL": "400.00",
            "CARD-EXISTS": "Y", "ACCT-EXISTS": "Y", "TCATBAL-EXISTS": "Y",
        },
    )
    assert r2[0]["Outputs"]["ACCT-CURR-BAL"] == "1125.50"

    r3 = run_module_comparison(
        "CBTRN03C",
        {
            "WS-START-DATE": "2026-01-01", "WS-END-DATE": "2026-12-31",
            "TRAN-AMT-1": "1250.75", "TRAN-PROC-TS-1": "2026-05-01-12.00.00.000000", "TRAN-CARD-NUM-1": "4000123456789001",
            "TRAN-AMT-2": "-250.25", "TRAN-PROC-TS-2": "2026-05-02-14.30.00.000000", "TRAN-CARD-NUM-2": "4000123456789002",
        },
    )
    # CBTRN03C lines 197-203 EOF quirk adds last in-range transaction buffer before finalizing total
    assert r3[0]["Outputs"]["WS-GRAND-TOTAL"] == "750.25"
