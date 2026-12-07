"""Verified reference Python implementation of CBTRN03C matching GnuCOBOL 3.2 semantics."""

from __future__ import annotations

import json
import sys
from decimal import Decimal, ROUND_DOWN


def trunc_pic_signed(val: Decimal, int_digits: int, dec_digits: int = 2) -> Decimal:
    quantum = Decimal(10) ** (-dec_digits)
    q = val.quantize(quantum, rounding=ROUND_DOWN)
    mod = Decimal(10 ** int_digits)
    mag = abs(q) % mod
    if mag == 0:
        return Decimal("0.00")
    return -mag if q < 0 else mag


def format_pic_plus_z9(val: Decimal) -> str:
    """Format Decimal per COBOL PIC +ZZZ,ZZZ,ZZZ.ZZ (15 chars)."""
    q = trunc_pic_signed(val, 9, 2)
    if q == 0:
        return " " * 15
    sign = "-" if q < 0 else "+"
    num_str = f"{abs(q):,.2f}"
    # Sign occupies position 0; spaces pad between sign and first digit (total 15 chars)
    return sign + num_str.rjust(14)


def evaluate_cbtrn03c(fields: dict) -> dict[str, str]:
    start_d = str(fields["WS-START-DATE"])[:10]
    end_d = str(fields["WS-END-DATE"])[:10]
    txs = [
        (trunc_pic_signed(Decimal(fields["TRAN-AMT-1"]), 9, 2), str(fields["TRAN-PROC-TS-1"])[:10], str(fields["TRAN-CARD-NUM-1"])),
        (trunc_pic_signed(Decimal(fields["TRAN-AMT-2"]), 9, 2), str(fields["TRAN-PROC-TS-2"])[:10], str(fields["TRAN-CARD-NUM-2"])),
    ]

    first_time = True
    line_counter = 0
    page_size = 20
    curr_card = "                "
    ws_page_total = Decimal("0.00")
    ws_acct_total = Decimal("0.00")
    ws_grand_total = Decimal("0.00")
    last_printed_acct_total = Decimal("0.00")
    detail_count = 0
    acct_total_count = 0
    last_amt = Decimal("0.00")
    eof_reached = False
    early_exit = False

    for amt, d_str, card in txs:
        last_amt = amt
        if not (start_d <= d_str <= end_d):
            early_exit = True
            break
        if curr_card != card:
            if not first_time:
                acct_total_count += 1
                last_printed_acct_total = ws_acct_total
                ws_acct_total = Decimal("0.00")
                line_counter += 2
            curr_card = card
        if first_time:
            first_time = False
            line_counter += 4
        if line_counter % page_size == 0:
            ws_grand_total = trunc_pic_signed(ws_grand_total + ws_page_total, 9, 2)
            ws_page_total = Decimal("0.00")
            line_counter += 6
        ws_page_total = trunc_pic_signed(ws_page_total + amt, 9, 2)
        ws_acct_total = trunc_pic_signed(ws_acct_total + amt, 9, 2)
        detail_count += 1
        line_counter += 1

    if not early_exit:
        eof_reached = True

    rept_grand_str = ""
    final_page_total = Decimal("0.00")
    final_grand_total = Decimal("0.00")

    if eof_reached:
        # CBTRN03C lines 197-203: EOF triggers ELSE when last buffer date is in range
        ws_page_total = trunc_pic_signed(ws_page_total + last_amt, 9, 2)
        ws_acct_total = trunc_pic_signed(ws_acct_total + last_amt, 9, 2)
        final_page_total = ws_page_total
        ws_grand_total = trunc_pic_signed(ws_grand_total + ws_page_total, 9, 2)
        final_grand_total = ws_grand_total
        rept_grand_str = format_pic_plus_z9(final_grand_total)

    return {
        "DETAIL-COUNT": str(detail_count),
        "ACCOUNT-TOTAL-COUNT": str(acct_total_count),
        "WS-ACCOUNT-TOTAL": f"{last_printed_acct_total:.2f}",
        "WS-PAGE-TOTAL": f"{final_page_total:.2f}",
        "WS-GRAND-TOTAL": f"{final_grand_total:.2f}",
        "REPT-GRAND-TOTAL": rept_grand_str,
    }


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python cbtrn03c_ref.py <inputs.jsonl>")
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            rec = json.loads(s)
            out = evaluate_cbtrn03c(rec["fields"])
            print(json.dumps({"id": rec["id"], "fields": out, "error": None}, separators=(",", ":")))


if __name__ == "__main__":
    main()
