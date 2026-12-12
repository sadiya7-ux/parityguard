from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """CBACT04C modernised entrypoint.

    Performs interest calculation based on transaction category balance and interest rate:
    WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    """
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", "0")

    try:
        tran_cat_bal = Decimal(tran_cat_bal_str)
    except Exception:
        tran_cat_bal = Decimal("0")

    try:
        dis_int_rate = Decimal(dis_int_rate_str)
    except Exception:
        dis_int_rate = Decimal("0")

    # COBOL COMPUTE logic: (TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # PIC S9(09)V99 -> 9 integer digits, 2 decimal digits, signed.
    # Without ROUNDED specified, truncation toward zero (ROUND_DOWN for positive, ROUND_UP for negative) applies.
    # In standard COBOL, intermediate results have extended precision, but final assignment
    # truncates/scales to the receiving PIC.
    raw_result = (tran_cat_bal * dis_int_rate) / Decimal("1200")

    # Quantize to 2 decimal places with rounding down (towards zero)
    if raw_result >= 0:
        monthly_int = raw_result.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    else:
        # For negative numbers, ROUND_DOWN makes it more negative (floor),
        # but COBOL truncation toward zero truncates toward 0 (ceil for negative).
        # We can implement truncation toward zero explicitly:
        # trunc(val, scale) -> int(val * 10**scale) / 10**scale
        scaled = raw_result * Decimal("100")
        if scaled >= 0:
            truncated = int(scaled)
        else:
            # Python int() truncates towards zero (like C / COBOL integer division)
            import math

            truncated = math.trunc(scaled)
        monthly_int = Decimal(truncated) / Decimal("100")

    # Enforce PIC S9(09)V99 capacity limits (9 integer digits: -999999999.99 to +999999999.99)
    max_val = Decimal("999999999.99")
    min_val = Decimal("-999999999.99")
    if monthly_int > max_val:
        monthly_int = max_val
    elif monthly_int < min_val:
        monthly_int = min_val

    # Format output according to PIC S9(09)V99 (standard decimal string representation with 2 decimal places)
    formatted_output = f"{monthly_int:.2f}"

    return {"WS-MONTHLY-INT": formatted_output}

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
