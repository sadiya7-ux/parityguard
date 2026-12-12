from decimal import Decimal, ROUND_DOWN
import json

def run(inputs: dict[str, str]) -> dict[str, str]:
    """
    Python 3.12 implementation of COBOL module CBACT04C entry point.
    Computes monthly interest based on TRAN-CAT-BAL and DIS-INT-RATE.
    Formula: WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    Truncated toward zero, respecting PIC S9(09)V99.
    """
    # Extract and parse inputs according to io_contract.json
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", "0")

    tran_cat_bal = Decimal(tran_cat_bal_str)
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL COMPUTE statement:
    # COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # Without ROUNDED, default truncation is toward zero (ROUND_DOWN).
    numerator = tran_cat_bal * dis_int_rate
    divisor = Decimal('1200')
    
    # Perform division with ample scale, then truncate down to 2 decimal places
    raw_result = numerator / divisor
    ws_monthly_int = raw_result.quantize(Decimal('0.01'), rounding=ROUND_DOWN)

    # Handle PIC S9(09)V99 overflow check (high-order digit truncation / size error semantics)
    # Max value for S9(09)V99 is 999999999.99, min is -999999999.99
    max_val = Decimal('999999999.99')
    min_val = Decimal('-999999999.99')

    if ws_monthly_int > max_val:
        # High-order truncation simulating GnuCOBOL fixed-width numeric overflow
        ws_monthly_int = Decimal(str(ws_monthly_int)[-12:]) # keep last 11 digits + sign if applicable
    elif ws_monthly_int < min_val:
        ws_monthly_int = -Decimal(str(abs(ws_monthly_int))[-12:])

    # Format output matching PIC S9(09)V99 (e.g., standard decimal string representation)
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
