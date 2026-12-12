from decimal import Decimal, ROUND_DOWN

def run(inputs: dict[str, str]) -> dict[str, str]:
    """
    COBOL modernization engineer translation of CBACT04C (partial snippet for interest computation).
    Entrypoint: run(inputs) -> dict[str, str]
    """
    # Parse inputs corresponding to contract definitions
    # TRAN-CAT-BAL: PIC S9(09)V99
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    tran_cat_bal = Decimal(tran_cat_bal_str)

    # DIS-INT-RATE (alias RATE): PIC S9(04)V99
    dis_int_rate_str = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0"))
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL: 0232: 05 WS-MONTHLY-INT PIC S9(09)V99.
    # COBOL: 0528: COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200 (Rule R003)
    # COBOL: 528: COMPUTE_NO_ROUNDED, SIZE_ERROR_UNHANDLED
    # Perform arithmetic using Decimal with ROUND_DOWN truncation per COBOL specification when ROUNDED is absent.
    numerator = tran_cat_bal * dis_int_rate
    divisor = Decimal("1200")
    
    # Division with explicit ROUND_DOWN truncation to match unrounded COBOL fixed-point semantics.
    raw_monthly_int = numerator / divisor
    ws_monthly_int = raw_monthly_int.quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    # Ensure negative zero is normalized to positive zero to match COBOL display/sign handling semantics.
    if ws_monthly_int == 0:
        ws_monthly_int = Decimal("0")

    # Apply PIC S9(09)V99 overflow capacity limit (truncating high-order integer digits if exceeding 9 digits)
    # Integer part limit: 9 digits (-999999999 to 999999999)
    max_val = Decimal("999999999.99")
    min_val = Decimal("-999999999.99")
    if ws_monthly_int > max_val or ws_monthly_int < min_val:
        # GnuCOBOL high-order truncation behavior simulation
        sign = -1 if ws_monthly_int < 0 else 1
        abs_val = abs(ws_monthly_int)
        # Keep only lower integer digits and scale
        scaled_int = int(abs_val * 100) % 100000000000
        ws_monthly_int = Decimal(sign) * Decimal(scaled_int) / Decimal("100")
        if ws_monthly_int == 0:
            ws_monthly_int = Decimal("0")

    # Format output to string matching PIC S9(09)V99 representation (fixed two decimal places)
    return {
        "WS-MONTHLY-INT": f"{ws_monthly_int:.2f}"
    }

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
