from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """CBACT04C modernized execution entrypoint.

    Translates core COBOL arithmetic rules for interest calculation.
    """
    # Parse inputs based on io_contract.json
    # TRAN-CAT-BAL PIC S9(09)V99
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    tran_cat_bal = Decimal(tran_cat_bal_str)

    # DIS-INT-RATE PIC S9(04)V99 (Alias: RATE)
    dis_int_rate_str = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0"))
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL Rule R003: Compute monthly interest using transaction category balance
    # and disclosure interest rate divided by 1200.
    # Lines 528-529: COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # Rule ID: R003, Risk flags: COMPUTE_NO_ROUNDED, SIZE_ERROR_UNHANDLED
    raw_monthly_int = (tran_cat_bal * dis_int_rate) / Decimal("1200")

    # Apply COBOL truncation semantics (ROUND_DOWN toward zero) since ROUNDED is absent
    ws_monthly_int = raw_monthly_int.quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    # Enforce PIC S9(09)V99 capacity (9 integer digits, 2 decimal digits)
    # Truncate high-order integer digits if exceeding PIC S9(09) capacity per GnuCOBOL semantics
    max_val = Decimal("999999999.99")
    min_val = Decimal("-999999999.99")
    if ws_monthly_int > max_val:
        # Simple high-order truncation keeping sign and scale
        ws_monthly_int = Decimal(
            str(ws_monthly_int).split(".")[0][-9:]
            + "."
            + str(ws_monthly_int).split(".")[1]
        )
    elif ws_monthly_int < min_val:
        ws_monthly_int = -Decimal(
            str(abs(ws_monthly_int)).split(".")[0][-9:]
            + "."
            + str(abs(abs(ws_monthly_int))).split(".")[1]
        )

    # Normalize negative zero to positive zero per COBOL numeric display standards
    if ws_monthly_int == 0:
        ws_monthly_int = Decimal("0")

    # Format output per WS-MONTHLY-INT PIC S9(09)V99 contract
    return {"WS-MONTHLY-INT": f"{ws_monthly_int:.2f}"}

if __name__ == "__main__":
    import json as _pg_json
    import sys as _pg_sys

    if len(_pg_sys.argv) < 2:
        raise SystemExit("Usage: python <module.py> <inputs.jsonl>")
    with open(_pg_sys.argv[1], "r", encoding="utf-8") as _pg_fh:
        for _pg_line in _pg_fh:
            _pg_stripped = _pg_line.strip()
            if not _pg_stripped:
                continue
            _pg_rec = _pg_json.loads(_pg_stripped)
            try:
                _pg_out = run(_pg_rec.get("fields", {}))
                _pg_payload = {"id": _pg_rec["id"], "fields": _pg_out, "error": None}
            except Exception as _pg_exc:
                _pg_payload = {"id": _pg_rec["id"], "fields": {}, "error": f"runtime_error: {_pg_exc}"}
            print(_pg_json.dumps(_pg_payload, separators=(",", ":")))
