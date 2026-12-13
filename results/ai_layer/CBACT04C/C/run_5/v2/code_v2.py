from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """Modernized Python 3.12 implementation for COBOL module CBACT04C.

    Entrypoint contract per io_contract.json.
    """
    # Extract inputs safely with defaults matching PIC S9(09)V99 and S9(04)V99
    # TRAN-CAT-BAL: PIC S9(09)V99
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0.00")
    tran_cat_bal = Decimal(tran_cat_bal_str)

    # DIS-INT-RATE (alias RATE): PIC S9(04)V99
    dis_int_rate_str = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0.00"))
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL: COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # Rule ID: R003 (COBOL lines 528-529)
    # Note: ROUNDED is absent, so truncate toward zero (ROUND_DOWN).
    # Risk flags: COMPUTE_NO_ROUNDED, SIZE_ERROR_UNHANDLED
    divisor = Decimal("1200")
    if divisor != 0:
        raw_monthly_int = (tran_cat_bal * dis_int_rate) / divisor
    else:
        raw_monthly_int = Decimal("0")

    # Apply PIC S9(09)V99 constraints: 9 integer digits, 2 decimal digits
    # Truncate to scale 2 using ROUND_DOWN (COBOL standard without ROUNDED)
    scaled_monthly_int = raw_monthly_int.quantize(
        Decimal("0.01"), rounding=ROUND_DOWN
    )

    # Check integer capacity for PIC S9(09)V99 (-999999999.99 to 999999999.99)
    max_val = Decimal("999999999.99")
    min_val = Decimal("-999999999.99")

    if scaled_monthly_int > max_val:
        # GnuCOBOL behavior without ON SIZE ERROR: truncate high-order digits.
        # Fixed-width truncation corresponds to taking modulo of the capacity base
        # (10**integer_digits = 10**9 = 1,000,000,000), preserving sign and fractional part.
        base = Decimal("1000000000")
        frac = scaled_monthly_int % Decimal("1")
        integ = (scaled_monthly_int - frac) % base
        scaled_monthly_int = integ + frac
    elif scaled_monthly_int < min_val:
        base = Decimal("1000000000")
        abs_val = -scaled_monthly_int
        frac = abs_val % Decimal("1")
        integ = (abs_val - frac) % base
        scaled_monthly_int = -(integ + frac)

    # Normalize negative zero to zero
    if scaled_monthly_int == 0:
        scaled_monthly_int = Decimal("0.00")

    # Format output according to PIC S9(09)V99 (standard decimal string representation)
    ws_monthly_int_formatted = f"{scaled_monthly_int.quantize(Decimal('0.01'))}"

    return {"WS-MONTHLY-INT": ws_monthly_int_formatted}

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
