from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """CBACT04C modernization entrypoint.

    Computes WS-MONTHLY-INT based on TRAN-CAT-BAL and DIS-INT-RATE using COBOL
    arithmetic and truncation rules.
    """
    # Parse inputs using Decimal as per specification
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", "0")

    tran_cat_bal = Decimal(tran_cat_bal_str)
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL: COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # No ROUNDED keyword is present in the source, so default to truncation toward zero (ROUND_DOWN).
    numerator = tran_cat_bal * dis_int_rate
    divisor = Decimal("1200")

    # Perform division with high precision first, then truncate to 2 decimal places (scale of WS-MONTHLY-INT is V99)
    raw_result = numerator / divisor
    ws_monthly_int = raw_result.quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    # Handle fixed-width PIC overflow (PIC S9(09)V99 -> max integer digits = 9)
    # Integer part cannot exceed 9 digits (max value 999,999,999.99, min -999,999,999.99)
    max_limit = Decimal("999999999.99")
    min_limit = Decimal("-999999999.99")

    if ws_monthly_int > max_limit:
        # High-order truncation simulating GnuCOBOL fixed-width integer overflow
        # Keep lower 9 integer digits plus 2 decimal digits
        scaled_int = int(ws_monthly_int * 100)
        truncated_scaled = scaled_int % 100000000000
        ws_monthly_int = Decimal(truncated_scaled) / Decimal("100")
    elif ws_monthly_int < min_limit:
        scaled_int = int(ws_monthly_int * 100)
        # Handle negative truncation correctly matching COBOL behavior
        truncated_scaled = -((-scaled_int) % 100000000000)
        ws_monthly_int = Decimal(truncated_scaled) / Decimal("100")

    # Format output to match PIC S9(09)V99 string representation
    # e.g., 123.45 -> '000000123.45' or standard decimal string representation matching COBOL numeric output
    return {"WS-MONTHLY-INT": f"{ws_monthly_int:0.2f}"}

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
