from decimal import Decimal, ROUND_DOWN


def run(inputs: dict[str, str]) -> dict[str, str]:
    """CBACT04C modernised module.

    Computes monthly interest given transaction category balance and interest rate:
      WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    """
    # Parse inputs according to PIC S9(09)V99 and PIC S9(04)V99
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", "0")

    tran_cat_bal = Decimal(tran_cat_bal_str)
    dis_int_rate = Decimal(dis_int_rate_str)

    # Compute interest: (TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # COBOL semantics: standard arithmetic without ROUNDED uses truncation toward zero (ROUND_DOWN).
    numerator = tran_cat_bal * dis_int_rate
    ws_monthly_int = (numerator / Decimal("1200")).quantize(
        Decimal("0.01"), rounding=ROUND_DOWN
    )

    # Handle PIC S9(09)V99 fixed-width overflow (high-order digit truncation)
    # Integer part limit: 9 digits (-999999999 to 999999999)
    max_int_limit = Decimal("1000000000")
    if ws_monthly_int >= max_int_limit:
        ws_monthly_int = ws_monthly_int % max_int_limit
    elif ws_monthly_int <= -max_int_limit:
        ws_monthly_int = -((-ws_monthly_int) % max_int_limit)

    # Format result to match PIC S9(09)V99 (signed, 9 integer digits, 2 decimal digits)
    # e.g., standard COBOL numeric display / output string representation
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
