"""Module schemas, PIC metadata, and strict Decimal formatting helpers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COBOL_DIR = REPO_ROOT / "cobol"
COPYBOOK_DIR = COBOL_DIR / "copybooks"
HARNESS_DIR = COBOL_DIR / "harnesses"
WORK_DIR = REPO_ROOT / "data" / "work"
BIN_DIR = WORK_DIR / "bin"


@dataclass(frozen=True)
class FieldSpec:
    """Typed specification for a COBOL input or output field."""

    name: str
    kind: str  # "decimal", "int", "string", "flag"
    pic: str
    signed: bool = False
    int_digits: int = 0
    dec_digits: int = 0
    length: int = 0


MODULE_SPECS: dict[str, dict] = {
    "CBACT04C": {
        "description": "Batch interest calculation (WS-MONTHLY-INT without ROUNDED, PIC S9(09)V99).",
        "cbl_file": "cobol/CBACT04C.cbl",
        "copybooks": ["CVTRA01Y.cpy", "CVACT03Y.cpy", "CVTRA02Y.cpy", "CVACT01Y.cpy", "CVTRA05Y.cpy"],
        "aliases": {"RATE": "DIS-INT-RATE"},
        "inputs": [
            FieldSpec("TRAN-CAT-BAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("DIS-INT-RATE", "decimal", "PIC S9(04)V99", signed=True, int_digits=4, dec_digits=2),
        ],
        "outputs": [
            FieldSpec("WS-MONTHLY-INT", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
        ],
    },
    "CBTRN02C": {
        "description": "Daily transaction validation & posting (WS-TEMP-BAL S9(09)V99 vs 10-digit limits, sign branching).",
        "cbl_file": "cobol/CBTRN02C.cbl",
        "copybooks": ["CVTRA06Y.cpy", "CVTRA05Y.cpy", "CVACT03Y.cpy", "CVACT01Y.cpy", "CVTRA01Y.cpy"],
        "aliases": {},
        "inputs": [
            FieldSpec("DALYTRAN-AMT", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("DALYTRAN-ORIG-TS", "string", "PIC X(26)", length=26),
            FieldSpec("ACCT-CURR-BAL", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-CREDIT-LIMIT", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-CURR-CYC-CREDIT", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-CURR-CYC-DEBIT", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-EXPIRAION-DATE", "string", "PIC X(10)", length=10),
            FieldSpec("TRAN-CAT-BAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("CARD-EXISTS", "flag", "PIC X(01)", length=1),
            FieldSpec("ACCT-EXISTS", "flag", "PIC X(01)", length=1),
            FieldSpec("TCATBAL-EXISTS", "flag", "PIC X(01)", length=1),
        ],
        "outputs": [
            FieldSpec("WS-VALIDATION-FAIL-REASON", "int", "PIC 9(04)", signed=False, int_digits=4, dec_digits=0),
            FieldSpec("ACCT-CURR-BAL", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-CURR-CYC-CREDIT", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("ACCT-CURR-CYC-DEBIT", "decimal", "PIC S9(10)V99", signed=True, int_digits=10, dec_digits=2),
            FieldSpec("TRAN-CAT-BAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("RETURN-CODE", "int", "PIC 9(04)", signed=False, int_digits=4, dec_digits=0),
        ],
    },
    "CBTRN03C": {
        "description": "Transaction detail report (date filter NEXT SENTENCE, card break, EOF total & S9(09)V99 overflow).",
        "cbl_file": "cobol/CBTRN03C.cbl",
        "copybooks": ["CVTRA05Y.cpy", "CVACT03Y.cpy", "CVTRA03Y.cpy", "CVTRA04Y.cpy", "CVTRA07Y.cpy"],
        "aliases": {},
        "inputs": [
            FieldSpec("WS-START-DATE", "string", "PIC X(10)", length=10),
            FieldSpec("WS-END-DATE", "string", "PIC X(10)", length=10),
            FieldSpec("TRAN-AMT-1", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("TRAN-PROC-TS-1", "string", "PIC X(26)", length=26),
            FieldSpec("TRAN-CARD-NUM-1", "string", "PIC X(16)", length=16),
            FieldSpec("TRAN-AMT-2", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("TRAN-PROC-TS-2", "string", "PIC X(26)", length=26),
            FieldSpec("TRAN-CARD-NUM-2", "string", "PIC X(16)", length=16),
        ],
        "outputs": [
            FieldSpec("DETAIL-COUNT", "int", "PIC 9(04)", signed=False, int_digits=4, dec_digits=0),
            FieldSpec("ACCOUNT-TOTAL-COUNT", "int", "PIC 9(04)", signed=False, int_digits=4, dec_digits=0),
            FieldSpec("WS-ACCOUNT-TOTAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("WS-PAGE-TOTAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("WS-GRAND-TOTAL", "decimal", "PIC S9(09)V99", signed=True, int_digits=9, dec_digits=2),
            FieldSpec("REPT-GRAND-TOTAL", "string", "PIC +ZZZ,ZZZ,ZZZ.ZZ", length=15),
        ],
    },
}

SUPPORTED_MODULES = tuple(MODULE_SPECS.keys())


def get_module_spec(module: str) -> dict:
    """Return schema spec for module, raising ValueError if unknown."""
    key = module.strip().upper()
    if key not in MODULE_SPECS:
        raise ValueError(f"Unsupported module '{module}'. Supported: {SUPPORTED_MODULES}")
    return MODULE_SPECS[key]


def format_pic_signed(value: str | Decimal, int_digits: int, dec_digits: int) -> str:
    """Format a decimal value as fixed-width COBOL SIGN LEADING SEPARATE text."""
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value for PIC field: {value!r}") from exc

    scale = Decimal(10) ** (-dec_digits)
    quantized = dec.quantize(scale, rounding=ROUND_DOWN)
    sign = "-" if quantized < 0 else "+"
    scaled_int = int(abs(quantized) * (10 ** dec_digits))
    mod = 10 ** (int_digits + dec_digits)
    truncated = scaled_int % mod
    if truncated == 0:
        sign = "+"
    return f"{sign}{truncated:0{int_digits + dec_digits}d}"


def parse_pic_signed(raw: str, int_digits: int, dec_digits: int) -> str:
    """Parse COBOL SIGN LEADING SEPARATE text into canonical decimal string (e.g. '-0.12')."""
    expected_len = 1 + int_digits + dec_digits
    if len(raw) != expected_len:
        raise ValueError(f"Expected {expected_len} chars for signed PIC, got {len(raw)}: {raw!r}")
    sign = raw[0]
    digits = raw[1:]
    if sign not in ("+", "-") or not digits.isdigit():
        raise ValueError(f"Malformed COBOL signed PIC text: {raw!r}")
    if dec_digits > 0:
        val = Decimal(f"{sign}{digits[:-dec_digits]}.{digits[-dec_digits:]}")
    else:
        val = Decimal(f"{sign}{digits}")
    if val == 0:
        return f"0.{'0' * dec_digits}" if dec_digits > 0 else "0"
    if dec_digits > 0:
        return f"{val:.{dec_digits}f}"
    return str(int(val))


def parse_pic_unsigned_int(raw: str) -> str:
    """Parse unsigned COBOL integer digits into canonical integer string."""
    s = raw.strip()
    if not s.isdigit():
        raise ValueError(f"Malformed unsigned COBOL int: {raw!r}")
    return str(int(s))


def infer_module_from_fields(field_names: set[str]) -> str | None:
    """Infer module name from output field names when filename doesn't specify it."""
    if "WS-MONTHLY-INT" in field_names:
        return "CBACT04C"
    if "WS-VALIDATION-FAIL-REASON" in field_names or "ACCT-CURR-CYC-DEBIT" in field_names:
        return "CBTRN02C"
    if "REPT-GRAND-TOTAL" in field_names or "DETAIL-COUNT" in field_names:
        return "CBTRN03C"
    return None
