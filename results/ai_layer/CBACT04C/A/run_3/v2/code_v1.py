from decimal import Decimal, ROUND_HALF_UP


def run(inputs: dict[str, str]) -> dict[str, str]:
    # Extract inputs based on io_contract.json
    tran_cat_bal_str = inputs.get("TRAN-CAT-BAL", "0")
    dis_int_rate_str = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0"))

    # Convert to Decimal with 2 decimal places (PIC S9(09)V99 and PIC S9(04)V99)
    tran_cat_bal = Decimal(tran_cat_bal_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    dis_int_rate = Decimal(dis_int_rate_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Replicate paragraph 1300-COMPUTE-INTEREST:
    # COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE ) / 1200
    numerator = tran_cat_bal * dis_int_rate
    ws_monthly_int = numerator / Decimal("1200")

    # Quantize to PIC S9(09)V99 (2 decimal places)
    ws_monthly_int = ws_monthly_int.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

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
