"""Verified reference Python implementation of CBACT04C matching GnuCOBOL 3.2 semantics."""

from __future__ import annotations

import json
import sys
from decimal import Decimal, ROUND_DOWN


def trunc_pic_signed(val: Decimal, int_digits: int, dec_digits: int = 2) -> Decimal:
    """Truncate Decimal toward zero and apply COBOL PIC S9(n)V99 high-order digit wrap."""
    quantum = Decimal(10) ** (-dec_digits)
    q = val.quantize(quantum, rounding=ROUND_DOWN)
    mod = Decimal(10 ** int_digits)
    mag = abs(q) % mod
    if mag == 0:
        return Decimal("0.00")
    return -mag if q < 0 else mag


def compute_monthly_int(bal_str: str, rate_str: str) -> str:
    bal = trunc_pic_signed(Decimal(bal_str), 9, 2)
    rate = trunc_pic_signed(Decimal(rate_str), 4, 2)
    if rate == 0:
        return "0.00"
    raw = (bal * rate) / Decimal(1200)
    monthly = trunc_pic_signed(raw, 9, 2)
    return f"{monthly:.2f}"


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python cbact04c_ref.py <inputs.jsonl>")
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            rec = json.loads(s)
            fields = rec["fields"]
            rate = fields.get("DIS-INT-RATE", fields.get("RATE"))
            out_val = compute_monthly_int(fields["TRAN-CAT-BAL"], rate)
            print(json.dumps({"id": rec["id"], "fields": {"WS-MONTHLY-INT": out_val}, "error": None}, separators=(",", ":")))


if __name__ == "__main__":
    main()
