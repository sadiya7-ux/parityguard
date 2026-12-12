from decimal import Decimal, ROUND_DOWN

def run(inputs: dict[str, str]) -> dict[str, str]:
    """
    COBOL Module CBACT04C Modernized Entrypoint.
    Contract Inputs:
      - TRAN-CAT-BAL: PIC S9(09)V99
      - DIS-INT-RATE: PIC S9(04)V99 (alias RATE)
    Contract Outputs:
      - WS-MONTHLY-INT: PIC S9(09)V99
    """
    # Initialize inputs using Decimal for precision business arithmetic
    # Aliased input support: RATE maps to DIS-INT-RATE
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0"))

    tran_cat_bal = Decimal(tran_cat_bal_str)
    dis_int_rate = Decimal(dis_int_rate_str)

    # COBOL Rule R003 / Lines 528-529:
    # COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # Rule R003: Compute monthly interest using transaction category balance and disclosure interest rate 
    # without rounded option or size error handling. Truncate toward zero per standard COBOL arithmetic without ROUNDED.
    numerator = tran_cat_bal * dis_int_rate
    raw_monthly_int = numerator / Decimal("1200")

    # Apply PIC S9(09)V99 semantics: truncate to 2 decimal places (ROUND_DOWN / toward zero)
    ws_monthly_int = raw_monthly_int.quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    # Format output to string matching PIC S9(09)V99 (e.g., standard Decimal string representation)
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
