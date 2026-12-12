"""GnuCOBOL oracle runner for ParityGuard (implements run_cobol per CONTRACT.md)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from cobol.compiler import compile_module
from cobol.schemas import (
    BIN_DIR,
    REPO_ROOT,
    WORK_DIR,
    format_pic_signed,
    get_module_spec,
    parse_pic_signed,
    parse_pic_unsigned_int,
)

BATCH_LIMIT = 1000


def _load_inputs(inputs_path: Path) -> list[dict]:
    records: list[dict] = []
    with inputs_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            obj = json.loads(stripped)
            if "id" not in obj or "fields" not in obj:
                raise ValueError(f"Malformed input record on line {line_no} of {inputs_path}")
            records.append(obj)
    return records


def _parse_edited_total(raw_15: str) -> str:
    """Parse COBOL PIC +ZZZ,ZZZ,ZZZ.ZZ edited string into canonical decimal string."""
    cleaned = raw_15.replace(",", "").replace(" ", "")
    if not cleaned:
        return "0.00"
    val = Decimal(cleaned)
    if val == 0:
        return "0.00"
    return f"{val:.2f}"


def _encode_case_line(module: str, rec_id: int, fields: dict[str, Any]) -> str:
    idx_str = f"{rec_id:06d}"
    if module == "CBACT04C":
        bal = fields["TRAN-CAT-BAL"]
        rate = fields.get("DIS-INT-RATE", fields.get("RATE"))
        if rate is None:
            raise KeyError("Missing 'DIS-INT-RATE' (or 'RATE') in CBACT04C input fields")
        return idx_str + format_pic_signed(bal, 9, 2) + format_pic_signed(rate, 4, 2)

    if module == "CBTRN02C":
        orig_ts = str(fields.get("DALYTRAN-ORIG-TS", "2026-06-15-12.00.00.000000"))[:26].ljust(26)
        exp_date = str(fields.get("ACCT-EXPIRAION-DATE", "2028-12-31"))[:10].ljust(10)
        card_ex = "Y" if str(fields.get("CARD-EXISTS", "Y")).upper().startswith("Y") else "N"
        acct_ex = "Y" if str(fields.get("ACCT-EXISTS", "Y")).upper().startswith("Y") else "N"
        tcat_ex = "Y" if str(fields.get("TCATBAL-EXISTS", "Y")).upper().startswith("Y") else "N"
        return (
            idx_str
            + format_pic_signed(fields["DALYTRAN-AMT"], 9, 2)
            + orig_ts
            + format_pic_signed(fields["ACCT-CURR-BAL"], 10, 2)
            + format_pic_signed(fields["ACCT-CREDIT-LIMIT"], 10, 2)
            + format_pic_signed(fields["ACCT-CURR-CYC-CREDIT"], 10, 2)
            + format_pic_signed(fields["ACCT-CURR-CYC-DEBIT"], 10, 2)
            + exp_date
            + format_pic_signed(fields["TRAN-CAT-BAL"], 9, 2)
            + card_ex
            + acct_ex
            + tcat_ex
        )

    if module == "CBTRN03C":
        start_d = str(fields["WS-START-DATE"])[:10].ljust(10)
        end_d = str(fields["WS-END-DATE"])[:10].ljust(10)
        ts1 = str(fields["TRAN-PROC-TS-1"])[:26].ljust(26)
        card1 = str(fields["TRAN-CARD-NUM-1"])[:16].ljust(16)
        ts2 = str(fields["TRAN-PROC-TS-2"])[:26].ljust(26)
        card2 = str(fields["TRAN-CARD-NUM-2"])[:16].ljust(16)
        return (
            idx_str
            + start_d
            + end_d
            + format_pic_signed(fields["TRAN-AMT-1"], 9, 2)
            + ts1
            + card1
            + format_pic_signed(fields["TRAN-AMT-2"], 9, 2)
            + ts2
            + card2
        )

    raise ValueError(f"Unsupported module: {module}")


def _decode_batch_output(module: str, cases: list[dict], cases_out_path: Path) -> list[dict]:
    lines = cases_out_path.read_text(encoding="ascii", errors="replace").splitlines()
    if module == "CBACT04C":
        by_id: dict[int, dict] = {}
        for line in lines:
            if len(line) < 18:
                continue
            cid = int(line[0:6])
            monthly_int = parse_pic_signed(line[6:18], 9, 2)
            by_id[cid] = {"id": cid, "fields": {"WS-MONTHLY-INT": monthly_int}, "error": None}
        return [by_id.get(int(c["id"]), {"id": int(c["id"]), "fields": {}, "error": "missing_output"}) for c in cases]

    if module == "CBTRN02C":
        by_id = {}
        for line in lines:
            if len(line) < 65:
                continue
            cid = int(line[0:6])
            reason = parse_pic_unsigned_int(line[6:10])
            curr_bal = parse_pic_signed(line[10:23], 10, 2)
            cyc_cred = parse_pic_signed(line[23:36], 10, 2)
            cyc_deb = parse_pic_signed(line[36:49], 10, 2)
            cat_bal = parse_pic_signed(line[49:61], 9, 2)
            rc = parse_pic_unsigned_int(line[61:65])
            by_id[cid] = {
                "id": cid,
                "fields": {
                    "WS-VALIDATION-FAIL-REASON": reason,
                    "ACCT-CURR-BAL": curr_bal,
                    "ACCT-CURR-CYC-CREDIT": cyc_cred,
                    "ACCT-CURR-CYC-DEBIT": cyc_deb,
                    "TRAN-CAT-BAL": cat_bal,
                    "RETURN-CODE": rc,
                },
                "error": None,
            }
        return [by_id.get(int(c["id"]), {"id": int(c["id"]), "fields": {}, "error": "missing_output"}) for c in cases]

    if module == "CBTRN03C":
        grouped: dict[int, list[str]] = {}
        for line in lines:
            if len(line) < 10:
                continue
            cid = int(line[0:6])
            tag = line[6:10]
            body = line[10:].ljust(133)[:133]
            grouped.setdefault(cid, [])
            if tag == "LINE":
                grouped[cid].append(body)

        results: list[dict] = []
        for c in cases:
            cid = int(c["id"])
            rep_lines = grouped.get(cid, [])
            detail_count = 0
            acct_total_count = 0
            ws_acct_total = "0.00"
            ws_page_total = "0.00"
            ws_grand_total = "0.00"
            rept_grand_total = ""
            for rline in rep_lines:
                if rline.startswith("TX"):
                    detail_count += 1
                elif rline.startswith("Account Total"):
                    acct_total_count += 1
                    ws_acct_total = _parse_edited_total(rline[97:112])
                elif rline.startswith("Page Total"):
                    ws_page_total = _parse_edited_total(rline[97:112])
                elif rline.startswith("Grand Total"):
                    rept_grand_total = rline[97:112]
                    ws_grand_total = _parse_edited_total(rept_grand_total)

            results.append(
                {
                    "id": cid,
                    "fields": {
                        "DETAIL-COUNT": str(detail_count),
                        "ACCOUNT-TOTAL-COUNT": str(acct_total_count),
                        "WS-ACCOUNT-TOTAL": ws_acct_total,
                        "WS-PAGE-TOTAL": ws_page_total,
                        "WS-GRAND-TOTAL": ws_grand_total,
                        "REPT-GRAND-TOTAL": rept_grand_total,
                    },
                    "error": None,
                }
            )
        return results

    raise ValueError(f"Unsupported module: {module}")


def _run_batch(module: str, harness_exe: Path, cases: list[dict]) -> list[dict]:
    """Execute one batch of <= BATCH_LIMIT records; divide-and-conquer if an abend occurs."""
    if not cases:
        return []

    with tempfile.TemporaryDirectory(prefix=f"pg_{module}_") as tmp_dir_str:
        tmp = Path(tmp_dir_str)
        cases_in = tmp / "cases_in.txt"
        cases_out = tmp / "cases_out.txt"

        encoded_lines = [_encode_case_line(module, int(c["id"]), c["fields"]) for c in cases]
        cases_in.write_text("\n".join(encoded_lines) + "\n", encoding="ascii")

        env = os.environ.copy()
        existing_lib = env.get("COB_LIBRARY_PATH", "")
        env["COB_LIBRARY_PATH"] = f"{BIN_DIR}{os.pathsep}{existing_lib}" if existing_lib else str(BIN_DIR)
        env["CASESIN"] = str(cases_in)
        env["CASESOUT"] = str(cases_out)
        # DD assignments for all 3 CardDemo modules
        env["TCATBALF"] = str(tmp / "tcatbal.dat")
        env["XREFFILE"] = str(tmp / "xref.dat")
        env["DISCGRP"] = str(tmp / "discgrp.dat")
        env["ACCTFILE"] = str(tmp / "acct.dat")
        env["TRANSACT"] = str(tmp / "transact.dat")
        env["DALYTRAN"] = str(tmp / "dalytran.dat")
        env["TRANFILE"] = str(tmp / "tranfile.dat")
        env["DALYREJS"] = str(tmp / "dalyrejs.dat")
        env["CARDXREF"] = str(tmp / "cardxref.dat")
        env["TRANTYPE"] = str(tmp / "trantype.dat")
        env["TRANCATG"] = str(tmp / "trancatg.dat")
        env["DATEPARM"] = str(tmp / "dateparm.dat")
        env["TRANREPT"] = str(tmp / "tranrept.dat")

        proc = subprocess.run([str(harness_exe)], env=env, capture_output=True, text=True)
        if proc.returncode == 0 and cases_out.exists():
            return _decode_batch_output(module, cases, cases_out)

    # Batch failed (e.g., CEE3ABD abend or unexpected runtime error) -> isolate offending case(s)
    if len(cases) == 1:
        return [{"id": int(cases[0]["id"]), "fields": {}, "error": "runtime_error"}]

    mid = len(cases) // 2
    return _run_batch(module, harness_exe, cases[:mid]) + _run_batch(module, harness_exe, cases[mid:])


def run_cobol(
    module: str,
    inputs_path: str,
    output_path: str | Path | None = None,
) -> str:
    """Run the GnuCOBOL oracle and write JSONL to the chosen path or the default work path."""
    mod = module.strip().upper()
    get_module_spec(mod)
    compiled = compile_module(mod)
    harness_exe = compiled["harness"]

    in_path = Path(inputs_path)
    cases = _load_inputs(in_path)

    out_path = Path(output_path) if output_path is not None else WORK_DIR / f"{mod}_cobol_out.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Use sequential indices 1..N internally inside batch harness while preserving real record id
    # Note: for CBACT04C and CBTRN02C, harness stores IN-ID and maps by loop index 1..WS-COUNT,
    # so arbitrary record IDs (including gaps or >1000) work cleanly!
    all_outputs: list[dict] = []
    for start in range(0, len(cases), BATCH_LIMIT):
        chunk = cases[start : start + BATCH_LIMIT]
        all_outputs.extend(_run_batch(mod, harness_exe, chunk))

    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in all_outputs:
            fh.write(json.dumps(rec, separators=(",", ":")) + "\n")

    try:
        return out_path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(out_path)
