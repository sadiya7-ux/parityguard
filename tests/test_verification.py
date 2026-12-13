from ui.verification import compute_verification, parity_percentage, risk_category


def test_sample_data_is_unverified() -> None:
    runs = [
        {"module": "CBACT04C", "arm": "C", "status": "VERIFIED",
         "heldout_mismatches": 0, "_source": "sample", "dry_run": False}
    ]
    diffs = [{"module": "CBACT04C", "match": False}]
    result = compute_verification("CBACT04C", runs, diffs)
    assert result["status"] == "UNVERIFIED"
    assert "sample" in result["reason"].lower()


def test_real_complete_evidence_can_verify() -> None:
    runs = [
        {"module": "CBACT04C", "arm": "C", "status": "VERIFIED",
         "reason": "heldout_pass", "heldout_mismatches": 0,
         "_source": "real", "verifier_mode": "real",
         "dry_run": False}
    ]
    diffs = [{"module": "CBACT04C", "match": True}]
    assert compute_verification("CBACT04C", runs, diffs)["status"] == "VERIFIED"


def test_missing_heldout_is_unverified() -> None:
    runs = [{"module": "CBACT04C", "arm": "C", "status": "VERIFIED", "_source": "real"}]
    assert compute_verification("CBACT04C", runs, [{"match": True}])["status"] == "UNVERIFIED"


def test_sample_flag_cannot_verify_even_with_verified_status() -> None:
    runs = [{"module": "CBACT04C", "arm": "C", "status": "VERIFIED",
             "reason": "heldout_pass", "heldout_mismatches": 0,
             "_source": "real", "verifier_mode": "real", "sample": True}]
    assert compute_verification("CBACT04C", runs, [{"match": True}])["status"] == "UNVERIFIED"


def test_dry_run_flag_cannot_verify() -> None:
    runs = [{"module": "CBACT04C", "arm": "C", "status": "VERIFIED",
             "reason": "heldout_pass", "heldout_mismatches": 0,
             "_source": "real", "verifier_mode": "real", "dry_run": True}]
    assert compute_verification("CBACT04C", runs, [{"match": True}])["status"] == "UNVERIFIED"


def test_failed_status_cannot_verify() -> None:
    runs = [{"module": "CBACT04C", "arm": "C", "status": "UNVERIFIED",
             "reason": "heldout_fail", "heldout_mismatches": 1,
             "_source": "real", "verifier_mode": "real"}]
    assert compute_verification("CBACT04C", runs, [{"match": False}])["status"] == "UNVERIFIED"


def test_risk_categories_require_evidence() -> None:
    category, severity = risk_category("123456789.55", "234567890.55",
                                       "WS-MONTHLY-INT", False)
    assert category
    assert severity in {"Low", "Medium", "High"}


def test_parity_uses_loaded_mismatch_counts() -> None:
    run = {"repair_set_mismatches": 41, "heldout_mismatches": 27}
    assert parity_percentage(run, "CBACT04C") == 86.4
