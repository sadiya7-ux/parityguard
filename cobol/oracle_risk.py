"""Verify 10 hand-derived IBM Enterprise COBOL vs GnuCOBOL 3.2 oracle-risk boundary cases."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from cobol.compiler import exe_ext, find_cobc
from cobol.schemas import BIN_DIR, HARNESS_DIR, REPO_ROOT

DEFAULT_ORACLE_JSON = REPO_ROOT / "docs" / "evidence" / "oracle_risk.json"
DEFAULT_ORACLE_MD = REPO_ROOT / "docs" / "evidence" / "oracle_risk.md"


@dataclass(frozen=True)
class OracleBoundaryCase:
    case_id: str
    category: str
    description: str
    ibm_expected: str
    ibm_rule: str
    disagreement_note: str = ""


CASES: list[OracleBoundaryCase] = [
    OracleBoundaryCase(
        "OR01",
        "rounding",
        "COMPUTE WS-MONTHLY-INT = (15.00 * 6.00) / 1200 without ROUNDED",
        "0.07",
        "IBM Enterprise COBOL truncates excess decimal digits toward zero when ROUNDED is omitted (0.075 -> 0.07).",
    ),
    OracleBoundaryCase(
        "OR02",
        "rounding_sign",
        "COMPUTE WS-MONTHLY-INT = (-15.00 * 6.00) / 1200 without ROUNDED",
        "-0.07",
        "IBM Enterprise COBOL truncates toward zero while preserving sign (-0.075 -> -0.07).",
    ),
    OracleBoundaryCase(
        "OR03",
        "rounding",
        "COMPUTE WS-MONTHLY-INT ROUNDED = (15.00 * 6.00) / 1200",
        "0.08",
        "IBM Enterprise COBOL ROUNDED defaults to round-half-away-from-zero (0.075 -> 0.08).",
    ),
    OracleBoundaryCase(
        "OR04",
        "rounding_sign",
        "COMPUTE WS-MONTHLY-INT ROUNDED = (-15.00 * 6.00) / 1200",
        "-0.08",
        "IBM Enterprise COBOL ROUNDED rounds negative ties away from zero (-0.075 -> -0.08).",
    ),
    OracleBoundaryCase(
        "OR05",
        "overflow",
        "COMPUTE WS-INT = (740740734.33 * 2000.00) / 1200 into PIC S9(09)V99 without ON SIZE ERROR",
        "234567890.55",
        "IBM Enterprise COBOL silently drops high-order integer digits exceeding PIC S9(09)V99 (1234567890.55 -> 234567890.55).",
    ),
    OracleBoundaryCase(
        "OR06",
        "size_error",
        "COMPUTE WS-INT = 1234567890.55 ON SIZE ERROR (prior value 12.34)",
        "12.34|Y",
        "IBM Enterprise COBOL preserves original receiving value (12.34) and runs ON SIZE ERROR branch (flag Y).",
    ),
    OracleBoundaryCase(
        "OR07",
        "compiler_option",
        "MOVE 12345 TO PIC S9(04) BINARY (compiler TRUNC(STD) vs TRUNC(BIN))",
        "2345",
        "IBM Enterprise COBOL default TRUNC(STD) truncates BINARY targets to PIC digit count (4 digits -> 2345).",
        "GnuCOBOL -std=ibm sets binary-truncate: no (matching IBM TRUNC(BIN)), keeping 12345; -std=default gives 2345 matching TRUNC(STD). Does not affect CBACT04C/CBTRN02C/CBTRN03C core decimal arithmetic.",
    ),
    OracleBoundaryCase(
        "OR08",
        "comp3_nibble",
        "COMPUTE on uninitialized/SPACE-filled PIC S9(05) COMP-3 (invalid sign/digit nibbles)",
        "S0C7_ABEND",
        "IBM Enterprise COBOL z/OS packed-decimal instructions raise an S0C7 Data Exception ABEND on invalid nibbles.",
        "GnuCOBOL does not raise S0C7 on invalid COMP-3 nibbles (ASCII SPACES 0x202020 silently evaluates as +20203 with no SIZE ERROR). Genuine z/OS oracle risk if uninitialized COMP-3 fields are read.",
    ),
    OracleBoundaryCase(
        "OR09",
        "collation",
        "Alphanumeric comparison: IF 'A' < '1'",
        "TRUE",
        "IBM z/OS EBCDIC collating sequence places 'A' (0xC1) before '1' (0xF1), so 'A' < '1' is TRUE.",
        "GnuCOBOL runs in host ASCII where '1' (0x31) precedes 'A' (0x41), evaluating 'A' < '1' as FALSE. Affects mixed alphanumeric key ordering/comparisons unless compiled with an EBCDIC alphabet.",
    ),
    OracleBoundaryCase(
        "OR10",
        "zoned_encoding",
        "Raw byte encoding (REDEFINES PIC X(11)) of -0.12 in PIC S9(09)V99 USAGE DISPLAY",
        "0000000001K",
        "IBM z/OS EBCDIC zoned decimal encodes trailing -2 as 0xD2 ('K'), yielding raw bytes '0000000001K'.",
        "GnuCOBOL ASCII zoned decimal encodes trailing -2 as 0x72 ('r'), yielding '0000000001r'. Arithmetic values agree (-0.12), while raw REDEFINES PIC X byte views differ.",
    ),
]


def _normalize_gnucobol_value(case_id: str, raw_val: str) -> str:
    if case_id in ("OR01", "OR02", "OR03", "OR04", "OR05"):
        s = raw_val.strip()
        neg = s.startswith("-")
        num = s.lstrip("+-0")
        if num.startswith("."):
            num = "0" + num
        return ("-" if neg else "") + (num or "0.00")
    if case_id == "OR06":
        left, flag = raw_val.split("|", 1)
        return f"{_normalize_gnucobol_value('OR01', left)}|{flag.strip()}"
    if case_id == "OR07":
        return str(int(raw_val.strip()))
    return raw_val


def run_oracle_risk_check() -> dict:
    """Compile and execute ORACLE_RISK.cbl under GnuCOBOL -std=ibm and -std=default."""
    cobc = find_cobc()
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    src = HARNESS_DIR / "ORACLE_RISK.cbl"

    compiler_line = "GnuCOBOL"
    ver_proc = subprocess.run([cobc, "--version"], capture_output=True, text=True)
    if ver_proc.returncode == 0 and ver_proc.stdout.strip():
        compiler_line = ver_proc.stdout.splitlines()[0].strip()

    observed_by_std: dict[str, dict[str, str]] = {}
    rc_by_std: dict[str, int] = {}
    for std in ("ibm", "default"):
        exe = BIN_DIR / f"ORACLE_RISK_{std}{exe_ext()}"
        comp = subprocess.run([cobc, "-x", f"-std={std}", "-o", str(exe), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"Failed to compile ORACLE_RISK.cbl ({std}): {comp.stderr}")
        run = subprocess.run([str(exe)], capture_output=True, text=True)
        rc_by_std[std] = run.returncode
        parsed: dict[str, str] = {}
        for line in run.stdout.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                parsed[k.strip()] = v.rstrip("\r\n")
        observed_by_std[std] = parsed

    rows = []
    for c in CASES:
        raw_ibm = observed_by_std["ibm"].get(c.case_id, "<MISSING>")
        raw_def = observed_by_std["default"].get(c.case_id, "<MISSING>")
        norm_ibm = _normalize_gnucobol_value(c.case_id, raw_ibm)
        norm_def = _normalize_gnucobol_value(c.case_id, raw_def)
        agrees_ibm = norm_ibm == c.ibm_expected
        agrees_def = norm_def == c.ibm_expected
        rows.append(
            {
                **asdict(c),
                "gnucobol_ibm": norm_ibm,
                "gnucobol_default": norm_def,
                "agrees_std_ibm": agrees_ibm,
                "agrees_std_default": agrees_def,
                "status": "AGREE" if agrees_ibm else "DISAGREE",
            }
        )

    agree_count = sum(1 for r in rows if r["agrees_std_ibm"])
    disagree_count = len(rows) - agree_count
    agree_def_count = sum(1 for r in rows if r["agrees_std_default"])
    return {
        "report_type": "oracle_risk",
        "compiler": compiler_line,
        "summary_text": f"{agree_count} of {len(rows)} agree, {disagree_count} disagree under GnuCOBOL -std=ibm",
        "total_cases": len(rows),
        "agrees_std_ibm": agree_count,
        "disagrees_std_ibm": disagree_count,
        "agrees_std_default": agree_def_count,
        "disagrees_std_default": len(rows) - agree_def_count,
        "rc_by_std": rc_by_std,
        "cases": rows,
    }


def render_oracle_risk_markdown(report: dict) -> str:
    """Render the 10-case IBM Enterprise COBOL vs GnuCOBOL table and disagreement notes as Markdown."""
    lines = [
        "# Oracle Risk Validation: IBM Enterprise COBOL vs. GnuCOBOL",
        "",
        f"- **Oracle compiler:** `{report.get('compiler', 'GnuCOBOL')}`",
        f"- **Summary (`-std=ibm`):** **{report['agrees_std_ibm']} of {report['total_cases']} agree**, "
        f"**{report['disagrees_std_ibm']} of {report['total_cases']} disagree**",
        f"- **Summary (`-std=default`):** **{report.get('agrees_std_default', '?')} of {report['total_cases']} agree**",
        f"- **Source COBOL harness:** `cobol/harnesses/ORACLE_RISK.cbl`",
        "",
        "| Case | Category | Boundary Test | IBM Enterprise COBOL Expected | GnuCOBOL `-std=ibm` | GnuCOBOL `-std=default` | Status |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in report["cases"]:
        ibm_exp = str(r["ibm_expected"]).replace("|", "\\|")
        g_ibm = str(r["gnucobol_ibm"]).replace("|", "\\|")
        g_def = str(r["gnucobol_default"]).replace("|", "\\|")
        lines.append(
            f"| `{r['case_id']}` | {r['category']} | `{r['description']}` | `{ibm_exp}` | `{g_ibm}` | `{g_def}` | **{r['status']}** |"
        )

    lines.extend(["", "## Honest Disagreements & Mitigation Notes", ""])
    disagreements = [r for r in report["cases"] if not r["agrees_std_ibm"]]
    if not disagreements:
        lines.append("No disagreements observed.")
    else:
        for r in disagreements:
            lines.append(f"- **`{r['case_id']}` ({r['category']}):** {r['disagreement_note']}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run 10 hand-derived IBM vs GnuCOBOL oracle-risk boundary cases.")
    parser.add_argument(
        "--json-out",
        default=str(DEFAULT_ORACLE_JSON),
        help="Path to write JSON report (default: docs/evidence/oracle_risk.json; pass '' to skip)",
    )
    parser.add_argument(
        "--md-out",
        default=str(DEFAULT_ORACLE_MD),
        help="Path to write Markdown table report (default: docs/evidence/oracle_risk.md; pass '' to skip)",
    )
    args = parser.parse_args(argv)

    report = run_oracle_risk_check()
    if args.json_out:
        p = Path(args.json_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.md_out:
        mp = Path(args.md_out)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(render_oracle_risk_markdown(report), encoding="utf-8")

    print(
        f"Oracle Risk Check (-std=ibm): {report['agrees_std_ibm']} of {report['total_cases']} AGREE, "
        f"{report['disagrees_std_ibm']} DISAGREE"
    )
    for r in report["cases"]:
        print(
            f"[{r['status']}] {r['case_id']} ({r['category']}): ibm_expected={r['ibm_expected']!r} "
            f"gnucobol_ibm={r['gnucobol_ibm']!r} gnucobol_default={r['gnucobol_default']!r}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
