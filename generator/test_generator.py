"""Deterministic PIC-driven test generator for ParityGuard (500 records/module: 300 repair, 200 held-out)."""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path

from cobol.schemas import MODULE_SPECS, REPO_ROOT, SUPPORTED_MODULES
from generator.pic_parser import ParsedPic, parse_cobol_pics

INPUTS_DIR = REPO_ROOT / "data" / "inputs"


def _fmt_dec(val: Decimal, dec_digits: int = 2) -> str:
    if val == 0:
        return f"0.{'0' * dec_digits}"
    return f"{val:.{dec_digits}f}"


def _pic_bounds(pics: dict[str, ParsedPic], name: str, fallback_int: int, fallback_dec: int = 2) -> ParsedPic:
    if name in pics and pics[name].kind == "numeric":
        return pics[name]
    return ParsedPic(name, f"S9({fallback_int})V{'9' * fallback_dec}", "DISPLAY", True, "numeric", fallback_int, fallback_dec, fallback_int + fallback_dec)


def _build_cbact04c_cases(pics: dict[str, ParsedPic]) -> tuple[list[dict], list[dict]]:
    bal_pic = _pic_bounds(pics, "TRAN-CAT-BAL", 9)
    rate_pic = _pic_bounds(pics, "DIS-INT-RATE", 4)
    out_pic = _pic_bounds(pics, "WS-MONTHLY-INT", 9)

    bal_max = bal_pic.max_value or Decimal("999999999.99")
    bal_min = bal_pic.min_value or Decimal("-999999999.99")
    rate_max = rate_pic.max_value or Decimal("9999.99")
    rate_min = rate_pic.min_value or Decimal("-9999.99")
    out_ovf = out_pic.overflow_step or Decimal("1000000000.00")

    def rec(bal: str | Decimal, rate: str | Decimal) -> dict:
        b = Decimal(str(bal))
        r = Decimal(str(rate))
        assert bal_min <= b <= bal_max, f"TRAN-CAT-BAL out of PIC bounds: {b}"
        assert rate_min <= r <= rate_max, f"DIS-INT-RATE out of PIC bounds: {r}"
        return {"TRAN-CAT-BAL": _fmt_dec(b), "DIS-INT-RATE": _fmt_dec(r)}

    # Deterministic PIC boundary seeds for repair (300) and heldout (200)
    # Repair includes iconic PPT/CONTRACT cases at id=17 (0.075 tie) and id=42 (overflow 234567890.55)
    repair_seeds: list[dict] = [
        # Zero cases
        rec("0.00", "0.00"),
        rec("0.00", "6.00"),
        rec("15.00", "0.00"),
        rec("-15.00", "0.00"),
        rec("0.00", rate_max),
        rec("0.00", rate_min),
        rec(bal_max, "0.00"),
        rec(bal_min, "0.00"),
        # Max & min PIC extremes
        rec(bal_max, "0.01"),
        rec(bal_min, "0.01"),
        rec("0.01", rate_max),
        rec("-0.01", rate_max),
        rec(bal_max, "12.00"),
        rec(bal_min, "12.00"),
        rec("1200.00", rate_max),
        rec("-1200.00", rate_max),
        # Overflow cases (where |(bal*rate)/1200| >= 1,000,000,000.00)
        rec(bal_max, rate_max),
        rec(bal_min, rate_max),
        rec(bal_max, rate_min),
        rec(bal_min, rate_min),
        rec("740740734.33", "2000.00"),  # Exact 1234567890.55 -> 234567890.55
        rec("-740740734.33", "2000.00"),  # -1234567890.55 -> -234567890.55
        rec("600000000.00", "2000.00"),  # Exact 1,000,000,000.00 -> 0.00
        rec("-600000000.00", "2000.00"),
        rec("600000000.00", "2000.01"),
        rec("999999999.99", "1200.01"),
        rec("-999999999.99", "1200.01"),
        rec("500000000.00", "3600.00"),  # 1,500,000,000.00 -> 500,000,000.00
        rec("-500000000.00", "3600.00"),
        rec("800000000.00", "2500.00"),
        # Negatives (one negative, both negative)
        rec("-24.00", "6.00"),  # -0.12
        rec("24.00", "-6.00"),  # -0.12
        rec("-24.00", "-6.00"),  # +0.12
        rec("-0.01", "1200.00"),  # -0.01
        rec("-100.00", "0.01"),  # -0.000833 -> 0.00
        rec("-100.00", "1.20"),  # -0.10
        rec("-19.99", "6.00"),  # -0.09995 -> -0.09
        rec("19.99", "-6.00"),  # -0.09995 -> -0.09
        rec("-19.99", "-6.00"),  # +0.09995 -> +0.09
        # Half-cent ties: (bal_cents * rate_bp) = (2m + 1) * 60000 -> exact .xx5!
        rec("1.00", "6.00"),   # 0.005 (even hundredth 0)
        rec("3.00", "6.00"),   # 0.015 (odd hundredth 1)
        rec("5.00", "6.00"),   # 0.025 (even hundredth 2)
        rec("7.00", "6.00"),   # 0.035 (odd hundredth 3)
        rec("9.00", "6.00"),   # 0.045 (even hundredth 4)
        rec("11.00", "6.00"),  # 0.055 (odd hundredth 5)
        rec("13.00", "6.00"),  # 0.065 (even hundredth 6)
        rec("15.00", "6.00"),  # 0.075 (odd hundredth 7) -> id 17 will be placed here
        rec("-1.00", "6.00"),  # -0.005
        rec("-3.00", "6.00"),  # -0.015
        rec("-5.00", "6.00"),  # -0.025
        rec("-15.00", "6.00"), # -0.075
        rec("15.00", "-6.00"), # -0.075
        rec("-15.00", "-6.00"),# +0.075
        rec("10.00", "3.00"),  # 0.025
        rec("25.00", "1.20"),  # 0.025
        rec("35.00", "1.20"),  # 0.035
        rec("600000000.00", "2000.01"), # overflow + fractional
        # Sub-cent precision (non-half ties: .001, .004, .006, .009)
        rec("0.20", "6.00"),   # 0.001
        rec("0.80", "6.00"),   # 0.004
        rec("1.20", "6.00"),   # 0.006
        rec("1.80", "6.00"),   # 0.009
        rec("-0.20", "6.00"),  # -0.001
        rec("-0.80", "6.00"),  # -0.004
        rec("-1.20", "6.00"),  # -0.006
        rec("-1.80", "6.00"),  # -0.009
        rec("15.01", "0.01"),  # intermediate mul test
        rec("999.99", "19.99"),
    ]

    # Place CONTRACT/PPT examples at exact id=17 (index 16) and id=42 (index 41) in repair
    # First remove duplicates of them if any, then insert cleanly
    repair_seeds = [
        r for r in repair_seeds
        if not (r["TRAN-CAT-BAL"] == "15.00" and r["DIS-INT-RATE"] == "6.00")
        and not (r["TRAN-CAT-BAL"] == "740740734.33" and r["DIS-INT-RATE"] == "2000.00")
    ]

    rng_repair = random.Random(20260401)
    while len(repair_seeds) < 298:
        cat_choice = rng_repair.random()
        if cat_choice < 0.15:
            # Algebraic half-cent ties across diverse balances & rates
            m = rng_repair.randint(0, 5000)
            sign_b = -1 if rng_repair.random() < 0.4 else 1
            bal_c = sign_b * (2 * m + 1) * 100
            rate_bp = 600
            repair_seeds.append(rec(Decimal(bal_c) / 100, Decimal(rate_bp) / 100))
        elif cat_choice < 0.30:
            # Overflow range
            b = Decimal(rng_repair.randint(300_000_000_00, 999_999_999_99)) / 100
            if rng_repair.random() < 0.35:
                b = -b
            r = Decimal(rng_repair.randint(1500_00, 9999_99)) / 100
            if rng_repair.random() < 0.25:
                r = -r
            repair_seeds.append(rec(b, r))
        else:
            b = Decimal(rng_repair.randint(-100_000_00, 100_000_00)) / 100
            r = Decimal(rng_repair.randint(-30_00, 50_00)) / 100
            repair_seeds.append(rec(b, r))

    repair_seeds.insert(16, rec("15.00", "6.00"))          # id 17
    repair_seeds.insert(41, rec("740740734.33", "2000.00"))  # id 42
    repair_cases = repair_seeds[:300]

    # Distinct unseen held-out cases (200) covering all 5 PIC categories
    heldout_seeds: list[dict] = [
        rec("0.00", "12.34"),
        rec("123.45", "0.00"),
        rec("0.00", "-0.00"),
        rec(bal_max, "1.00"),
        rec(bal_min, "1.00"),
        rec("1200.00", rate_max),
        rec("-1200.00", rate_min),
        # Unseen overflows
        rec("987654321.12", "1500.00"),
        rec("-987654321.12", "1500.00"),
        rec("888888888.88", "2400.00"),
        rec("-888888888.88", "2400.00"),
        rec("600000000.01", "2000.00"),
        rec("750000000.00", "3200.00"),
        rec("-750000000.00", "-3200.00"),
        # Unseen half-cent ties
        rec("21.00", "6.00"),   # 0.105
        rec("23.00", "6.00"),   # 0.115
        rec("25.00", "6.00"),   # 0.125
        rec("27.00", "6.00"),   # 0.135
        rec("-21.00", "6.00"),  # -0.105
        rec("-23.00", "6.00"),  # -0.115
        rec("-25.00", "6.00"),  # -0.125
        rec("150.00", "3.00"),  # 0.375
        rec("50.00", "9.00"),   # 0.375
        rec("-50.00", "9.00"),  # -0.375
        rec("0.40", "6.00"),    # 0.002
        rec("-0.40", "6.00"),   # -0.002
        rec("1.40", "6.00"),    # 0.007
        rec("-1.40", "6.00"),   # -0.007
    ]
    rng_held = random.Random(20260402)
    while len(heldout_seeds) < 200:
        cat_choice = rng_held.random()
        if cat_choice < 0.20:
            m = rng_held.randint(5001, 15000)
            sign_b = -1 if rng_held.random() < 0.45 else 1
            bal_c = sign_b * (2 * m + 1) * 100
            heldout_seeds.append(rec(Decimal(bal_c) / 100, Decimal("6.00")))
        elif cat_choice < 0.38:
            b = Decimal(rng_held.randint(400_000_000_00, 999_999_999_99)) / 100
            if rng_held.random() < 0.4:
                b = -b
            r = Decimal(rng_held.randint(1600_00, 9999_99)) / 100
            if rng_held.random() < 0.3:
                r = -r
            heldout_seeds.append(rec(b, r))
        else:
            b = Decimal(rng_held.randint(-250_000_00, 250_000_00)) / 100
            r = Decimal(rng_held.randint(-40_00, 60_00)) / 100
            heldout_seeds.append(rec(b, r))

    assert out_ovf > 0
    return repair_cases, heldout_seeds[:200]


def _build_cbtrn02c_cases(pics: dict[str, ParsedPic]) -> tuple[list[dict], list[dict]]:
    amt_pic = _pic_bounds(pics, "DALYTRAN-AMT", 9)
    acct_pic = _pic_bounds(pics, "ACCT-CURR-BAL", 10)
    tcat_pic = _pic_bounds(pics, "TRAN-CAT-BAL", 9)

    amt_max = amt_pic.max_value or Decimal("999999999.99")
    amt_min = amt_pic.min_value or Decimal("-999999999.99")
    acct_max = acct_pic.max_value or Decimal("9999999999.99")
    acct_min = acct_pic.min_value or Decimal("-9999999999.99")
    tcat_max = tcat_pic.max_value or Decimal("999999999.99")
    tcat_min = tcat_pic.min_value or Decimal("-999999999.99")

    def rec(
        amt: str | Decimal,
        curr_bal: str | Decimal = "100.00",
        cred_lim: str | Decimal = "5000.00",
        cyc_cred: str | Decimal = "0.00",
        cyc_deb: str | Decimal = "0.00",
        cat_bal: str | Decimal = "50.00",
        orig_ts: str = "2026-06-15-12.00.00.000000",
        exp_date: str = "2028-12-31",
        card_ex: str = "Y",
        acct_ex: str = "Y",
        tcat_ex: str = "Y",
    ) -> dict:
        a = Decimal(str(amt))
        cb = Decimal(str(curr_bal))
        cl = Decimal(str(cred_lim))
        cc = Decimal(str(cyc_cred))
        cd = Decimal(str(cyc_deb))
        tb = Decimal(str(cat_bal)) if tcat_ex == "Y" else Decimal("0.00")
        assert amt_min <= a <= amt_max
        assert acct_min <= cb <= acct_max
        assert acct_min <= cl <= acct_max
        assert acct_min <= cc <= acct_max
        assert acct_min <= cd <= acct_max
        assert tcat_min <= tb <= tcat_max
        return {
            "DALYTRAN-AMT": _fmt_dec(a),
            "DALYTRAN-ORIG-TS": orig_ts,
            "ACCT-CURR-BAL": _fmt_dec(cb),
            "ACCT-CREDIT-LIMIT": _fmt_dec(cl),
            "ACCT-CURR-CYC-CREDIT": _fmt_dec(cc),
            "ACCT-CURR-CYC-DEBIT": _fmt_dec(cd),
            "ACCT-EXPIRAION-DATE": exp_date,
            "TRAN-CAT-BAL": _fmt_dec(tb),
            "CARD-EXISTS": card_ex,
            "ACCT-EXISTS": acct_ex,
            "TCATBAL-EXISTS": tcat_ex,
        }

    def make_split(seed: int, count: int) -> list[dict]:
        cases: list[dict] = [
            # Zero boundaries
            rec("0.00", "0.00", "0.00", "0.00", "0.00", "0.00"),
            rec("0.00", "0.00", "0.00", "0.00", "0.00", "0.00", tcat_ex="N"),
            # Exact credit limit == WS-TEMP-BAL (passes) and +0.01 overlimit (102)
            rec("500.00", "100.00", "500.00", "0.00", "0.00", "0.00"),
            rec("500.01", "100.00", "500.00", "0.00", "0.00", "0.00"),
            rec("100.00", "100.00", "500.00", "600.00", "200.00", "10.00"),  # 600-200+100=500 == limit
            rec("100.01", "100.00", "500.00", "600.00", "200.00", "10.00"),  # 500.01 -> 102
            # WS-TEMP-BAL PIC S9(09)V99 overflow vs ACCT-CREDIT-LIMIT PIC S9(10)V99
            rec("500.00", "100.00", "5000.00", "999999999.00", "0.00", "50.00"),
            rec("1.00", "100.00", "100.00", "999999999.99", "0.00", "0.00"),
            rec("-500.00", "100.00", "-1000.00", "0.00", "999999999.00", "50.00"),
            rec("200.00", "0.00", "1000.00", "1999999900.00", "0.00", "0.00"),
            # ACCT-CURR-BAL 10-digit overflow & TRAN-CAT-BAL 9-digit overflow
            rec("50.00", "9999999990.00", "9999999999.99", "0.00", "0.00", "999999990.00"),
            rec("-50.00", "-9999999990.00", "9999999999.99", "0.00", "0.00", "-999999990.00"),
            rec(amt_max, acct_max, acct_max, "0.00", "0.00", tcat_max),
            rec(amt_min, acct_min, acct_max, "0.00", "0.00", tcat_min),
            # Negatives (adds to ACCT-CURR-CYC-DEBIT, reduces ACCT-CURR-BAL & TRAN-CAT-BAL)
            rec("-0.01", "10.00", "100.00", "0.00", "10.00", "5.00"),
            rec("-25.50", "100.00", "500.00", "50.00", "25.00", "10.00", tcat_ex="N"),
            rec("-25.50", "100.00", "500.00", "50.00", "-25.00", "10.00"),
            # Expiration boundary & precedence (102 overwritten by 103)
            rec("10.00", "100.00", "500.00", "0.00", "0.00", "0.00", orig_ts="2028-12-31-23.59.59.000000", exp_date="2028-12-31"),
            rec("10.00", "100.00", "500.00", "0.00", "0.00", "0.00", orig_ts="2029-01-01-00.00.00.000000", exp_date="2028-12-31"),
            rec("999.00", "100.00", "50.00", "0.00", "0.00", "0.00", orig_ts="2029-01-01-00.00.00.000000", exp_date="2028-12-31"),
            # Missing card (100) and missing account (101)
            rec("25.00", card_ex="N"),
            rec("25.00", acct_ex="N"),
        ]
        rng = random.Random(seed)
        while len(cases) < count:
            p = rng.random()
            if p < 0.06:
                cases.append(rec(Decimal(rng.randint(-50000, 50000)) / 100, card_ex="N"))
            elif p < 0.12:
                cases.append(rec(Decimal(rng.randint(-50000, 50000)) / 100, acct_ex="N"))
            elif p < 0.28:
                # Overflow & boundary cases
                amt = Decimal(rng.randint(100, 999999)) / 100
                if rng.random() < 0.4:
                    amt = -amt
                cyc_c = Decimal(rng.randint(999_999_000_00, 2_500_000_000_00)) / 100
                cyc_d = Decimal(rng.randint(0, 100_000_00)) / 100
                lim = Decimal(rng.randint(0, 5_000_00)) / 100
                cb = Decimal(rng.randint(9_999_990_000_00, 9_999_999_999_99)) / 100
                tb = Decimal(rng.randint(999_990_000_00, 999_999_999_99)) / 100
                if rng.random() < 0.4:
                    cb = -cb
                    tb = -tb
                cases.append(rec(amt, cb, lim, cyc_c, cyc_d, tb, tcat_ex="Y" if rng.random() < 0.7 else "N"))
            else:
                amt = Decimal(rng.randint(-5000_00, 5000_00)) / 100
                cb = Decimal(rng.randint(-10000_00, 10000_00)) / 100
                lim = Decimal(rng.randint(0, 10000_00)) / 100
                cyc_c = Decimal(rng.randint(0, 5000_00)) / 100
                cyc_d = Decimal(rng.randint(-2000_00, 5000_00)) / 100
                tb = Decimal(rng.randint(-5000_00, 5000_00)) / 100
                yr = rng.choice(["2026", "2028", "2029", "2030"])
                cases.append(
                    rec(
                        amt, cb, lim, cyc_c, cyc_d, tb,
                        orig_ts=f"{yr}-06-15-12.00.00.000000",
                        exp_date="2028-12-31",
                        tcat_ex="Y" if rng.random() < 0.7 else "N",
                    )
                )
        return cases[:count]

    return make_split(20260411, 300), make_split(20260412, 200)


def _build_cbtrn03c_cases(pics: dict[str, ParsedPic]) -> tuple[list[dict], list[dict]]:
    amt_pic = _pic_bounds(pics, "TRAN-AMT", 9)
    amt_max = amt_pic.max_value or Decimal("999999999.99")
    amt_min = amt_pic.min_value or Decimal("-999999999.99")
    c1 = "4000123456789012"
    c2 = "4000123456789099"

    def rec(
        amt1: str | Decimal,
        amt2: str | Decimal,
        same_card: bool = True,
        ts1: str = "2026-06-01-12.00.00.000000",
        ts2: str = "2026-06-02-12.00.00.000000",
        start_d: str = "2026-01-01",
        end_d: str = "2026-12-31",
    ) -> dict:
        a1 = Decimal(str(amt1))
        a2 = Decimal(str(amt2))
        assert amt_min <= a1 <= amt_max
        assert amt_min <= a2 <= amt_max
        return {
            "WS-START-DATE": start_d,
            "WS-END-DATE": end_d,
            "TRAN-AMT-1": _fmt_dec(a1),
            "TRAN-PROC-TS-1": ts1,
            "TRAN-CARD-NUM-1": c1,
            "TRAN-AMT-2": _fmt_dec(a2),
            "TRAN-PROC-TS-2": ts2,
            "TRAN-CARD-NUM-2": c1 if same_card else c2,
        }

    def make_split(seed: int, count: int) -> list[dict]:
        cases: list[dict] = [
            # Zeros
            rec("0.00", "0.00", True),
            rec("0.00", "0.00", False),
            rec("100.00", "-50.00", True),  # 100 + (-50) + EOF(-50) = 0.00!
            # Max & min PIC extremes
            rec(amt_max, "0.00", True),
            rec(amt_min, "0.00", True),
            rec(amt_max, amt_max, True),
            rec(amt_min, amt_min, True),
            # Overflow combinations on WS-PAGE-TOTAL / WS-GRAND-TOTAL PIC S9(09)V99
            rec("600000000.00", "600000000.00", True),
            rec("400000000.00", "400000000.00", True),   # 400M + 400M fits, EOF +400M overflows!
            rec("-400000000.00", "-400000000.00", True),
            rec("-600000000.00", "-600000000.00", False),
            rec("500000000.00", "600000000.00", False),
            # Negatives & edited +ZZZ,ZZZ,ZZZ.ZZ formatting
            rec("-50.25", "-100.00", True),
            rec("-50.25", "100.00", True),
            rec("-10.00", "-20.00", False),
            # Date filter boundaries & NEXT SENTENCE behavior
            rec("10.00", "20.00", True, ts1="2026-01-01-00.00.00.000000", ts2="2026-12-31-23.59.59.000000"),
            rec("10.00", "20.00", True, ts1="2025-12-31-23.59.59.000000", ts2="2026-06-01-12.00.00.000000"),
            rec("10.00", "20.00", True, ts1="2026-06-01-12.00.00.000000", ts2="2027-01-01-00.00.00.000000"),
        ]
        rng = random.Random(seed)
        while len(cases) < count:
            p = rng.random()
            same = rng.random() < 0.65
            if p < 0.22:
                a1 = Decimal(rng.randint(300_000_000_00, 999_999_999_99)) / 100
                a2 = Decimal(rng.randint(300_000_000_00, 999_999_999_99)) / 100
                if rng.random() < 0.4:
                    a1, a2 = -a1, -a2
                cases.append(rec(a1, a2, same))
            elif p < 0.34:
                a1 = Decimal(rng.randint(-10000_00, 10000_00)) / 100
                a2 = Decimal(rng.randint(-10000_00, 10000_00)) / 100
                ts1 = rng.choice(["2025-12-31-12.00.00.000000", "2026-01-01-12.00.00.000000", "2026-06-01-12.00.00.000000"])
                ts2 = rng.choice(["2026-12-31-12.00.00.000000", "2027-01-01-12.00.00.000000", "2026-07-01-12.00.00.000000"])
                cases.append(rec(a1, a2, same, ts1=ts1, ts2=ts2))
            else:
                a1 = Decimal(rng.randint(-50000_00, 50000_00)) / 100
                a2 = Decimal(rng.randint(-50000_00, 50000_00)) / 100
                cases.append(rec(a1, a2, same))
        return cases[:count]

    return make_split(20260421, 300), make_split(20260422, 200)


def generate_inputs(module: str) -> str:
    """Deterministically generate 500 PIC-driven records (300 repair, 200 heldout) for `module`.

    Writes data/inputs/<MODULE>.jsonl and returns its path per CONTRACT.md.
    """
    mod = module.strip().upper()
    if mod not in MODULE_SPECS:
        raise ValueError(f"Unsupported module '{module}'. Supported: {SUPPORTED_MODULES}")

    pics = parse_cobol_pics(mod)
    if mod == "CBACT04C":
        repair, heldout = _build_cbact04c_cases(pics)
    elif mod == "CBTRN02C":
        repair, heldout = _build_cbtrn02c_cases(pics)
    elif mod == "CBTRN03C":
        repair, heldout = _build_cbtrn03c_cases(pics)
    else:
        raise ValueError(f"Unsupported module '{mod}'")

    assert len(repair) == 300 and len(heldout) == 200

    INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = INPUTS_DIR / f"{mod}.jsonl"
    lines: list[str] = []
    rec_id = 1
    for fields in repair:
        lines.append(json.dumps({"id": rec_id, "split": "repair", "fields": fields}, separators=(",", ":")))
        rec_id += 1
    for fields in heldout:
        lines.append(json.dumps({"id": rec_id, "split": "heldout", "fields": fields}, separators=(",", ":")))
        rec_id += 1

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        return out_path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(out_path)


if __name__ == "__main__":
    for m in SUPPORTED_MODULES:
        p = generate_inputs(m)
        print(f"Generated {p} (500 records: 300 repair, 200 heldout)")
