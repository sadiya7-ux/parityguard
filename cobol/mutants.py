"""20 seeded-fault mutant study (rounding mode, sign, overflow) for ParityGuard verifier."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from cobol.compiler import find_cobc
from cobol.runner import run_cobol
from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES
from cobol.verify import verify_python_file
from generator.test_generator import generate_inputs

REF_DIR = REPO_ROOT / "cobol" / "reference"
DEFAULT_MUTANT_JSON = REPO_ROOT / "docs" / "evidence" / "mutant_study.json"


@dataclass(frozen=True)
class MutantSpec:
    mutant_id: str
    module: str
    category: str  # "rounding_mode", "sign", "overflow"
    description: str
    mutate_fn: Callable[[str], str]


def _replace_once(src: str, old: str, new: str) -> str:
    if old not in src:
        raise ValueError(f"Mutation target snippet not found:\n{old}")
    return src.replace(old, new, 1)


MUTANTS: list[MutantSpec] = [
    # --- Rounding Mode (7) ---
    MutantSpec(
        "M01",
        "CBACT04C",
        "rounding_mode",
        "Use ROUND_HALF_UP instead of COBOL truncation (ROUND_DOWN) on WS-MONTHLY-INT",
        lambda s: _replace_once(
            _replace_once(s, "from decimal import Decimal, ROUND_DOWN", "from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP"),
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    q = raw.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n    mag = abs(q) % Decimal(10**9)\n    monthly = Decimal('0.00') if mag == 0 else (-mag if q < 0 else mag)",
        ),
    ),
    MutantSpec(
        "M02",
        "CBACT04C",
        "rounding_mode",
        "Use Python default ROUND_HALF_EVEN (banker's rounding) instead of ROUND_DOWN",
        lambda s: _replace_once(
            _replace_once(s, "from decimal import Decimal, ROUND_DOWN", "from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN"),
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    q = raw.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)\n    mag = abs(q) % Decimal(10**9)\n    monthly = Decimal('0.00') if mag == 0 else (-mag if q < 0 else mag)",
        ),
    ),
    MutantSpec(
        "M03",
        "CBACT04C",
        "rounding_mode",
        "Use ROUND_CEILING instead of ROUND_DOWN on WS-MONTHLY-INT",
        lambda s: _replace_once(
            _replace_once(s, "from decimal import Decimal, ROUND_DOWN", "from decimal import Decimal, ROUND_DOWN, ROUND_CEILING"),
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    q = raw.quantize(Decimal('0.01'), rounding=ROUND_CEILING)\n    mag = abs(q) % Decimal(10**9)\n    monthly = Decimal('0.00') if mag == 0 else (-mag if q < 0 else mag)",
        ),
    ),
    MutantSpec(
        "M04",
        "CBACT04C",
        "rounding_mode",
        "Use ROUND_FLOOR instead of ROUND_DOWN (diverges on negative fractions)",
        lambda s: _replace_once(
            _replace_once(s, "from decimal import Decimal, ROUND_DOWN", "from decimal import Decimal, ROUND_DOWN, ROUND_FLOOR"),
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    q = raw.quantize(Decimal('0.01'), rounding=ROUND_FLOOR)\n    mag = abs(q) % Decimal(10**9)\n    monthly = Decimal('0.00') if mag == 0 else (-mag if q < 0 else mag)",
        ),
    ),
    MutantSpec(
        "M05",
        "CBACT04C",
        "rounding_mode",
        "Use ROUND_UP (away from zero) instead of ROUND_DOWN",
        lambda s: _replace_once(
            _replace_once(s, "from decimal import Decimal, ROUND_DOWN", "from decimal import Decimal, ROUND_DOWN, ROUND_UP"),
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    q = raw.quantize(Decimal('0.01'), rounding=ROUND_UP)\n    mag = abs(q) % Decimal(10**9)\n    monthly = Decimal('0.00') if mag == 0 else (-mag if q < 0 else mag)",
        ),
    ),
    MutantSpec(
        "M06",
        "CBACT04C",
        "rounding_mode",
        "Use Python float arithmetic instead of Decimal in 1300-COMPUTE-INTEREST",
        lambda s: _replace_once(
            s,
            "    raw = (bal * rate) / Decimal(1200)\n    monthly = trunc_pic_signed(raw, 9, 2)",
            "    f_val = (float(bal) * float(rate)) / 1200.0\n    monthly = trunc_pic_signed(Decimal(str(round(f_val, 2))), 9, 2)",
        ),
    ),
    MutantSpec(
        "M07",
        "CBACT04C",
        "rounding_mode",
        "Quantize (TRAN-CAT-BAL / 1200) to 2 decimals before multiplying by DIS-INT-RATE",
        lambda s: _replace_once(
            s,
            "    raw = (bal * rate) / Decimal(1200)",
            "    raw = (bal / Decimal(1200)).quantize(Decimal('0.01'), rounding=ROUND_DOWN) * rate",
        ),
    ),
    # --- Sign (6) ---
    MutantSpec(
        "M08",
        "CBACT04C",
        "sign",
        "Treat WS-MONTHLY-INT as unsigned PIC 9(09)V99 (drop minus sign)",
        lambda s: _replace_once(
            s,
            '    return f"{monthly:.2f}"',
            '    return f"{abs(monthly):.2f}"',
        ),
    ),
    MutantSpec(
        "M09",
        "CBACT04C",
        "sign",
        "Ignore negative sign on TRAN-CAT-BAL (use abs(bal))",
        lambda s: _replace_once(
            s,
            "    bal = trunc_pic_signed(Decimal(bal_str), 9, 2)",
            "    bal = abs(trunc_pic_signed(Decimal(bal_str), 9, 2))",
        ),
    ),
    MutantSpec(
        "M10",
        "CBACT04C",
        "sign",
        "Use Python int floor-modulo wrap on cents on overflow instead of COBOL magnitude truncation",
        lambda s: _replace_once(
            s,
            "    mag = abs(q) % mod\n    if mag == 0:\n        return Decimal(\"0.00\")\n    return -mag if q < 0 else mag",
            "    if abs(q) < mod:\n        return Decimal('0.00') if q == 0 else q\n    cents = int(q * (10 ** dec_digits)) % int(mod * (10 ** dec_digits))\n    return Decimal(cents) / (10 ** dec_digits)",
        ),
    ),
    MutantSpec(
        "M11",
        "CBTRN02C",
        "sign",
        "Add abs(DALYTRAN-AMT) instead of signed DALYTRAN-AMT to ACCT-CURR-CYC-DEBIT",
        lambda s: _replace_once(
            s,
            "            cyc_deb = trunc_pic_signed(cyc_deb + amt, 10, 2)",
            "            cyc_deb = trunc_pic_signed(cyc_deb + abs(amt), 10, 2)",
        ),
    ),
    MutantSpec(
        "M12",
        "CBTRN02C",
        "sign",
        "Add ACCT-CURR-CYC-DEBIT instead of subtracting it in WS-TEMP-BAL check",
        lambda s: _replace_once(
            s,
            "        ws_temp_bal = trunc_pic_signed(cyc_cred - cyc_deb + amt, 9, 2)",
            "        ws_temp_bal = trunc_pic_signed(cyc_cred + cyc_deb + amt, 9, 2)",
        ),
    ),
    MutantSpec(
        "M13",
        "CBTRN03C",
        "sign",
        "Place minus sign adjacent to digits instead of fixed leading col in PIC +ZZZ,ZZZ,ZZZ.ZZ",
        lambda s: _replace_once(
            s,
            "    return sign + num_str.rjust(14)",
            "    return (sign + num_str).rjust(15)",
        ),
    ),
    # --- Overflow (7) ---
    MutantSpec(
        "M14",
        "CBACT04C",
        "overflow",
        "Omit PIC S9(09)V99 overflow truncation on WS-MONTHLY-INT (keep all digits)",
        lambda s: _replace_once(
            s,
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    monthly = raw.quantize(Decimal('0.01'), rounding=ROUND_DOWN)",
        ),
    ),
    MutantSpec(
        "M15",
        "CBACT04C",
        "overflow",
        "Truncate WS-MONTHLY-INT to 8 integer digits PIC S9(08)V99 instead of 9",
        lambda s: _replace_once(
            s,
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    monthly = trunc_pic_signed(raw, 8, 2)",
        ),
    ),
    MutantSpec(
        "M16",
        "CBACT04C",
        "overflow",
        "Truncate WS-MONTHLY-INT to 10 integer digits PIC S9(10)V99 instead of 9",
        lambda s: _replace_once(
            s,
            "    monthly = trunc_pic_signed(raw, 9, 2)",
            "    monthly = trunc_pic_signed(raw, 10, 2)",
        ),
    ),
    MutantSpec(
        "M17",
        "CBTRN02C",
        "overflow",
        "Omit PIC S9(09)V99 truncation on WS-TEMP-BAL before credit-limit check",
        lambda s: _replace_once(
            s,
            "        ws_temp_bal = trunc_pic_signed(cyc_cred - cyc_deb + amt, 9, 2)",
            "        ws_temp_bal = (cyc_cred - cyc_deb + amt).quantize(Decimal('0.01'), rounding=ROUND_DOWN)",
        ),
    ),
    MutantSpec(
        "M18",
        "CBTRN02C",
        "overflow",
        "Omit PIC S9(10)V99 overflow truncation on ACCT-CURR-BAL",
        lambda s: _replace_once(
            s,
            "        curr_bal = trunc_pic_signed(curr_bal + amt, 10, 2)",
            "        curr_bal = (curr_bal + amt).quantize(Decimal('0.01'), rounding=ROUND_DOWN)",
        ),
    ),
    MutantSpec(
        "M19",
        "CBTRN03C",
        "overflow",
        "Omit PIC S9(09)V99 truncation on WS-PAGE-TOTAL and WS-GRAND-TOTAL",
        lambda s: _replace_once(
            _replace_once(
                s,
                "        ws_page_total = trunc_pic_signed(ws_page_total + amt, 9, 2)",
                "        ws_page_total = ws_page_total + amt",
            ),
            "        ws_page_total = trunc_pic_signed(ws_page_total + last_amt, 9, 2)\n"
            "        ws_acct_total = trunc_pic_signed(ws_acct_total + last_amt, 9, 2)\n"
            "        final_page_total = ws_page_total\n"
            "        ws_grand_total = trunc_pic_signed(ws_grand_total + ws_page_total, 9, 2)",
            "        ws_page_total = ws_page_total + last_amt\n"
            "        ws_acct_total = trunc_pic_signed(ws_acct_total + last_amt, 9, 2)\n"
            "        final_page_total = ws_page_total\n"
            "        ws_grand_total = ws_grand_total + ws_page_total",
        ),
    ),
    MutantSpec(
        "M20",
        "CBTRN03C",
        "overflow",
        "Truncate EOF WS-GRAND-TOTAL to 8 integer digits PIC S9(08)V99 instead of 9",
        lambda s: _replace_once(
            s,
            "        final_page_total = ws_page_total\n        ws_grand_total = trunc_pic_signed(ws_grand_total + ws_page_total, 9, 2)",
            "        final_page_total = ws_page_total\n        ws_grand_total = trunc_pic_signed(ws_grand_total + ws_page_total, 8, 2)",
        ),
    ),
]


def run_mutant_study() -> dict[str, Any]:
    """Run all 20 seeded faults through verify_python_file against cached GnuCOBOL oracle outputs."""
    assert len(MUTANTS) == 20

    ref_files = {
        "CBACT04C": REF_DIR / "cbact04c_ref.py",
        "CBTRN02C": REF_DIR / "cbtrn02c_ref.py",
        "CBTRN03C": REF_DIR / "cbtrn03c_ref.py",
    }

    inputs_map: dict[str, str] = {}
    cobol_map: dict[str, str] = {}
    for mod in ref_files:
        in_p = REPO_ROOT / "data" / "inputs" / f"{mod}.jsonl"
        inputs_map[mod] = in_p.relative_to(REPO_ROOT).as_posix() if in_p.exists() else generate_inputs(mod)
        cobol_map[mod] = run_cobol(mod, inputs_map[mod])

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pg_mutants_") as td:
        tmp = Path(td)
        for m in MUTANTS:
            base_src = ref_files[m.module].read_text(encoding="utf-8")
            mutated_src = m.mutate_fn(base_src)
            assert mutated_src != base_src, f"Mutant {m.mutant_id} failed to alter source"

            mut_py = tmp / f"{m.mutant_id}_{m.module}.py"
            mut_out = tmp / f"{m.mutant_id}_{m.module}_out.jsonl"
            mut_py.write_text(mutated_src, encoding="utf-8")

            report = verify_python_file(
                m.module,
                mut_py,
                inputs_path=inputs_map[m.module],
                cobol_out_path=cobol_map[m.module],
                python_out_path=mut_out,
            )
            summary = report["summary"]
            mismatches = [d for d in report["diffs"] if not d["match"]]
            caught = not summary["parity"]
            results.append(
                {
                    "mutant_id": m.mutant_id,
                    "module": m.module,
                    "category": m.category,
                    "description": m.description,
                    "caught": caught,
                    "field_mismatches": summary["field_mismatches"],
                    "repair_field_mismatches": summary.get("repair_field_mismatches", 0),
                    "heldout_field_mismatches": summary.get("heldout_field_mismatches", 0),
                    "sample_diff": mismatches[0] if mismatches else None,
                }
            )

    caught_count = sum(1 for r in results if r["caught"])
    missed_count = len(results) - caught_count
    by_category: dict[str, dict[str, int]] = {}
    for cat in ("rounding_mode", "sign", "overflow"):
        sub = [r for r in results if r["category"] == cat]
        by_category[cat] = {"caught": sum(1 for r in sub if r["caught"]), "total": len(sub)}

    by_module: dict[str, dict[str, int]] = {}
    for mod in SUPPORTED_MODULES:
        sub = [r for r in results if r["module"] == mod]
        by_module[mod] = {"caught": sum(1 for r in sub if r["caught"]), "total": len(sub)}

    compiler_line = "GnuCOBOL (-std=ibm)"
    try:
        ver_proc = subprocess.run([find_cobc(), "--version"], capture_output=True, text=True)
        if ver_proc.returncode == 0 and ver_proc.stdout.strip():
            compiler_line = f"{ver_proc.stdout.splitlines()[0].strip()} (-std=ibm)"
    except Exception:
        pass

    return {
        "report_type": "seeded_fault_study",
        "summary_text": f"{caught_count} of {len(results)} caught",
        "score_text": f"{caught_count} of {len(results)}",
        "total_mutants": len(results),
        "caught_count": caught_count,
        "missed_count": missed_count,
        "catch_rate": round(caught_count / len(results), 4) if results else 0.0,
        "target_threshold": 18,
        "target_met": caught_count >= 18,
        "compiler": compiler_line,
        "by_category": by_category,
        "by_module": by_module,
        "mutants": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ParityGuard 20 seeded-fault mutant study.")
    parser.add_argument(
        "--json-out",
        default=str(DEFAULT_MUTANT_JSON),
        help="Path to write JSON report (default: docs/evidence/mutant_study.json; pass '' to skip)",
    )
    args = parser.parse_args(argv)

    study = run_mutant_study()
    if args.json_out:
        p = Path(args.json_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(study, indent=2) + "\n", encoding="utf-8")

    print(f"ParityGuard Mutant Study: {study['summary_text']}")
    for cat, counts in study["by_category"].items():
        print(f"  {cat}: {counts['caught']} of {counts['total']}")
    print("")
    for r in study["mutants"]:
        tag = "CAUGHT" if r["caught"] else "MISSED"
        print(
            f"[{tag}] {r['mutant_id']} ({r['module']} / {r['category']}): "
            f"mismatches={r['field_mismatches']} (repair={r['repair_field_mismatches']}, "
            f"heldout={r['heldout_field_mismatches']}) - {r['description']}"
        )
        if r["sample_diff"]:
            sd = r["sample_diff"]
            print(f"         e.g. id={sd['id']} {sd['field']}: cobol={sd['cobol']!r} python={sd['python']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
