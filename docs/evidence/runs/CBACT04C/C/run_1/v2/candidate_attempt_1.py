from decimal import Decimal, ROUND_DOWN

def run(inputs: dict[str, str]) -> dict[str, str]:
    """
    COBOL Modernization: CBACT04C
    Computes monthly interest (`WS-MONTHLY-INT`) based on transaction category balance
    and disclosure interest rate per COBOL calculation rules (R003).
    """

    # Extract inputs matching io_contract.json aliases / names
    # Aliases: "RATE": "DIS-INT-RATE"
    raw_tran_cat_bal = inputs.get("TRAN-CAT-BAL", "0")
    raw_dis_int_rate = inputs.get("DIS-INT-RATE", inputs.get("RATE", "0"))

    # Convert to Decimal adhering to strict PIC definitions:
    # TRAN-CAT-BAL: PIC S9(09)V99
    # DIS-INT-RATE: PIC S9(04)V99
    tran_cat_bal = Decimal(raw_tran_cat_bal)
    dis_int_rate = Decimal(raw_dis_int_rate)

    # COBOL: 1300-COMPUTE-INTEREST (Lines 528-529) | rule_id: R003
    # COMPUTE WS-MONTHLY-INT = ( TRAN-CAT-BAL * DIS-INT-RATE) / 1200
    # WS-MONTHLY-INT PIC S9(09)V99. (No ROUNDED specified, truncate toward zero)
    divisor = Decimal("1200")
    raw_monthly_int = (tran_cat_bal * dis_int_rate) / divisor

    # Apply truncation to scale 2 (V99) matching target PIC S9(09)V99
    ws_monthly_int = raw_monthly_int.quantize(Decimal("0.01"), rounding=ROUND_DOWN)

    # COBOL PIC capacity handling: WS-MONTHLY-INT has PIC S9(09)V99 (9 integer digits).
    # When a COMPUTE result exceeds the receiving PIC's capacity without ON SIZE ERROR,
    # GnuCOBOL truncates high-order digits.
    # 9 integer digits means max value is 999,999,999.99 (and min -999,999,999.99).
    max_limit = Decimal("999999999.99")
    min_limit = Decimal("-999999999.99")
    if ws_monthly_int > max_limit:
        # Truncate high-order integer digits by taking remainder modulo 10^9
        # (preserving sign and fractional part)
        sign = ws_monthly_int.copy_sign(Decimal("1"))
        frac = ws_monthly_int % 1
        integ = int(abs(ws_monthly_int)) % 1000000000
        ws_monthly_int = Decimal(integ) + frac
        if ws_monthly_int != 0:
            ws_monthly_int = ws_monthly_int.copy_sign(ws_monthly_int)
    elif ws_monthly_int < min_limit:
        sign = ws_monthly_int.copy_sign(Decimal("1"))
        frac = ws_monthly_int % 1
        integ = int(abs(ws_monthly_int)) % 1000000000
        ws_monthly_int = -(Decimal(integ) + frac)

    # Prevent negative zero representations
    if ws_monthly_int == 0:
        ws_monthly_int = Decimal("0.00")

    # Format output ensuring compliance with expected PIC S9(09)V99 string formatting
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
