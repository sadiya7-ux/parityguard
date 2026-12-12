from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """CBACT04C interest calculation module entrypoint.

    Performs the interest computation logic from CBACT04C based on
    TRAN-CAT-BAL and DIS-INT-RATE, returning WS-MONTHLY-INT.
    """
    # Extract inputs according to io_contract.json
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", "0")

    tran_cat_bal = Decimal(tran_cat_bal_str)
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL COMPUTE statement:
    # COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE ) / 1200
    # No ROUNDED keyword is present, so truncate toward zero (ROUND_DOWN).
    numerator = tran_cat_bal * dis_int_rate
    ws_monthly_int = numerator / Decimal("1200")

    # Quantize to 2 decimal places per PIC S9(09)V99 (scale = 2) with ROUND_DOWN truncation
    ws_monthly_int_quantized = ws_monthly_int.quantize(
        Decimal("0.01"), rounding=ROUND_DOWN
    )

    # Respect PIC S9(09)V99 capacity (integer digits: 9, scale: 2)
    # Truncate high-order digits if it exceeds 9 integer digits
    max_val = Decimal("999999999.99")
    min_val = Decimal("-999999999.99")

    if ws_monthly_int_quantized > max_val:
        # High-order digit truncation behavior for positive numbers
        s = f"{ws_monthly_int_quantized.to_integral_value(rounding=ROUND_DOWN)}"
        # Keep last 9 integer digits plus fractional part
        if len(s) > 9:
            s_trunc = s[-9:]
            ws_monthly_int_quantized = Decimal(s_trunc) + (
                ws_monthly_int_quantized - ws_monthly_int_quantized.to_integral_value(rounding=ROUND_DOWN)
            )
    elif ws_monthly_int_quantized < min_val:
        s = f"{abs(ws_monthly_int_quantized.to_integral_value(rounding=ROUND_DOWN))}"
        if len(s) > 9:
            s_trunc = s[-9:]
            base = Decimal(s_trunc) + (
                abs(ws_monthly_int_quantized) - abs(ws_monthly_int_quantized).to_integral_value(rounding=ROUND_DOWN)
            )
            ws_monthly_int_quantized = -base

    # Format output according to PIC S9(09)V99 (e.g. standard decimal string format)
    return {
        "WS-MONTHLY-INT": f"{ws_monthly_int_quantized:.2f}"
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
