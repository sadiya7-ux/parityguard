from __future__ import annotations

from typing import Any

from ui.config import SUPPORTED_MODULES


def parity_percentage(run: dict[str, Any] | None, module: str) -> float | None:
    if not run:
        return None
    sample = 500
    repair = run.get("repair_set_mismatches")
    heldout = run.get("heldout_mismatches")
    if isinstance(repair, (int, float)) and isinstance(heldout, (int, float)):
        return round(max(0.0, (sample - float(repair) - float(heldout)) / sample * 100), 2)
    parity = run.get("parity")
    if isinstance(parity, (int, float)):
        return round(float(parity) * 100 if parity <= 1 else float(parity), 2)
    return None


def compute_verification(module: str, runs: list[dict[str, Any]], diffs: list[dict[str, Any]]) -> dict[str, Any]:
    run_rows = [r for r in runs if str(r.get("module", "")).upper() == module]
    arm_c = [r for r in run_rows if str(r.get("arm", "")).upper() == "C"]
    real_evidence = bool(run_rows) and all(r.get("_source") == "real" for r in run_rows)
    real_evidence = real_evidence and all(r.get("verifier_mode") != "fixture" for r in run_rows)
    real_evidence = real_evidence and all(r.get("dry_run") is not True for r in run_rows)
    real_evidence = real_evidence and all(r.get("DRY_RUN") is not True for r in run_rows)
    real_evidence = real_evidence and all(r.get("sample") is not True for r in run_rows)
    real_evidence = real_evidence and all(r.get("verifier_mode") == "real" for r in arm_c)

    if not run_rows:
        return {"status": "UNVERIFIED", "reason": "Required evidence unavailable", "real": False}

    complete = bool(arm_c)
    heldout_complete = complete and all(
        isinstance(r.get("heldout_mismatches"), (int, float))
        for r in arm_c
    )
    if not heldout_complete:
        return {"status": "UNVERIFIED", "reason": "Held-out verification is incomplete", "real": real_evidence}
    if not real_evidence:
        return {"status": "UNVERIFIED", "reason": "Data is sample or dry-run evidence", "real": False}
    if any(str(r.get("status", "")).upper() != "VERIFIED" for r in arm_c):
        return {"status": "UNVERIFIED", "reason": "Verification failed", "real": True}
    if any(str(r.get("reason", "")).strip().lower() != "heldout_pass" for r in arm_c):
        return {"status": "UNVERIFIED", "reason": "Held-out pass evidence is unavailable", "real": True}
    if any(int(r.get("heldout_mismatches", 1)) != 0 for r in arm_c):
        return {"status": "UNVERIFIED", "reason": "Held-out mismatches remain", "real": True}
    if not diffs:
        return {"status": "UNVERIFIED", "reason": "Field-level evidence unavailable", "real": True}
    return {"status": "VERIFIED", "reason": "Complete real evidence passed", "real": True}


def risk_category(cobol: Any, python: Any, field: str, match: bool) -> tuple[str, str]:
    if match:
        return "No mismatch", "Low"
    c = str(cobol).strip()
    p = str(python).strip()
    if "ERROR" in p.upper() or "__error__" in field.lower():
        return "Runtime or overflow error", "High"
    if c.startswith("-") and not p.startswith("-"):
        return "Sign error", "High"
    if p.startswith("-") and not c.startswith("-"):
        return "Sign error", "High"
    if any(x in p.upper() for x in ("OVERFLOW", "SIZE")):
        return "Overflow", "High"
    try:
        from decimal import Decimal
        c_dec = Decimal(c)
        p_dec = Decimal(p)
        if c_dec != 0 and p_dec == 0:
            return "Decimal precision problem", "High"
        if abs(abs(p_dec) - abs(c_dec)) >= Decimal("100000000") or (
            abs(p_dec) >= Decimal("1000000000") and abs(c_dec) < Decimal("1000000000")
        ):
            return "Overflow", "High"
        if c_dec.as_tuple().exponent != p_dec.as_tuple().exponent:
            return "Decimal precision problem", "Medium"
        if abs(c_dec - p_dec) <= Decimal("0.01"):
            if "0.075" in f"{c}|{p}" or "0.075" in f"{c_dec}|{p_dec}":
                return "Half-cent rounding discrepancy", "Medium"
            return "Rounding error", "Medium"
        if abs(c_dec - p_dec) <= Decimal("1.00"):
            return "Rounding error", "Medium"
    except Exception:
        pass
    if c != p:
        return "Other field-level discrepancy", "Medium"
    return "Unknown field discrepancy", "Low"
