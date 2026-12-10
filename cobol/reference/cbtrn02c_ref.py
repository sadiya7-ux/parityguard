"""Verified reference Python implementation of CBTRN02C matching GnuCOBOL 3.2 semantics."""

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


def evaluate_cbtrn02c(fields: dict) -> dict[str, str]:
    amt = trunc_pic_signed(Decimal(fields["DALYTRAN-AMT"]), 9, 2)
    orig_ts = str(fields["DALYTRAN-ORIG-TS"])
    curr_bal = trunc_pic_signed(Decimal(fields["ACCT-CURR-BAL"]), 10, 2)
    cred_lim = trunc_pic_signed(Decimal(fields["ACCT-CREDIT-LIMIT"]), 10, 2)
    cyc_cred = trunc_pic_signed(Decimal(fields["ACCT-CURR-CYC-CREDIT"]), 10, 2)
    cyc_deb = trunc_pic_signed(Decimal(fields["ACCT-CURR-CYC-DEBIT"]), 10, 2)
    exp_date = str(fields["ACCT-EXPIRAION-DATE"])
    cat_bal = trunc_pic_signed(Decimal(fields["TRAN-CAT-BAL"]), 9, 2)
    card_exists = str(fields["CARD-EXISTS"]).upper() == "Y"
    acct_exists = str(fields["ACCT-EXISTS"]).upper() == "Y"
    tcat_exists = str(fields["TCATBAL-EXISTS"]).upper() == "Y"

    fail_reason = 0
    if not card_exists:
        fail_reason = 100
    elif not acct_exists:
        fail_reason = 101
    else:
        ws_temp_bal = trunc_pic_signed(cyc_cred - cyc_deb + amt, 9, 2)
        if not (cred_lim >= ws_temp_bal):
            fail_reason = 102
        if not (exp_date >= orig_ts[:10]):
            fail_reason = 103

    if fail_reason == 0:
        curr_bal = trunc_pic_signed(curr_bal + amt, 10, 2)
        if amt >= 0:
            cyc_cred = trunc_pic_signed(cyc_cred + amt, 10, 2)
        else:
            cyc_deb = trunc_pic_signed(cyc_deb + amt, 10, 2)
        base_cat = cat_bal if tcat_exists else Decimal("0.00")
        cat_bal = trunc_pic_signed(base_cat + amt, 9, 2)
        rc = 0
    else:
        rc = 4

    return {
        "WS-VALIDATION-FAIL-REASON": str(fail_reason),
        "ACCT-CURR-BAL": f"{curr_bal:.2f}",
        "ACCT-CURR-CYC-CREDIT": f"{cyc_cred:.2f}",
        "ACCT-CURR-CYC-DEBIT": f"{cyc_deb:.2f}",
        "TRAN-CAT-BAL": f"{cat_bal:.2f}",
        "RETURN-CODE": str(rc),
    }


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python cbtrn02c_ref.py <inputs.jsonl>")
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            rec = json.loads(s)
            out = evaluate_cbtrn02c(rec["fields"])
            print(json.dumps({"id": rec["id"], "fields": out, "error": None}, separators=(",", ":")))


if __name__ == "__main__":
    main()
