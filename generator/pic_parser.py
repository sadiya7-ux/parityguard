"""COBOL PIC clause parser for deterministic boundary-value test generation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from cobol.schemas import COBOL_DIR, COPYBOOK_DIR

PIC_LINE_RE = re.compile(
    r"^\s*\d{2}\s+([A-Z0-9-]+)\s+.*?\bPIC(?:TURE)?\s+(?:IS\s+)?([SX9V\(\)0-9+-,\.]+)(?:\s+(COMP-3|COMP|BINARY))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedPic:
    """Structured representation of a COBOL data item parsed from PIC clauses."""

    name: str
    pic_raw: str
    usage: str
    signed: bool
    kind: str  # "numeric" or "alphanumeric"
    int_digits: int
    dec_digits: int
    length: int

    @property
    def max_value(self) -> Decimal | None:
        if self.kind != "numeric":
            return None
        scale = Decimal(10) ** (-self.dec_digits)
        return Decimal(10 ** self.int_digits) - scale

    @property
    def min_value(self) -> Decimal | None:
        if self.kind != "numeric":
            return None
        if not self.signed:
            return Decimal(0)
        return -self.max_value  # type: ignore[operator]

    @property
    def overflow_step(self) -> Decimal | None:
        if self.kind != "numeric":
            return None
        return Decimal(10 ** self.int_digits)


def _expand_pic_count(token: str) -> int:
    """Parse '9(09)' -> 9 or '999' -> 3."""
    m = re.fullmatch(r"([9X])\((\d+)\)", token, re.IGNORECASE)
    if m:
        return int(m.group(2))
    return len(token)


def parse_pic_clause(name: str, pic_str: str, usage: str = "DISPLAY") -> ParsedPic:
    """Parse a PIC clause like 'S9(09)V99', '9(04)', or 'X(26)' into ParsedPic."""
    raw = pic_str.strip().rstrip(".").upper()
    if raw.startswith("X"):
        length = sum(_expand_pic_count(part) for part in re.findall(r"X(?:\(\d+\))?", raw))
        return ParsedPic(
            name=name.upper(),
            pic_raw=raw,
            usage=usage.upper(),
            signed=False,
            kind="alphanumeric",
            int_digits=0,
            dec_digits=0,
            length=length,
        )

    signed = raw.startswith("S")
    body = raw[1:] if signed else raw
    if "V" in body:
        int_part, dec_part = body.split("V", 1)
    else:
        int_part, dec_part = body, ""

    int_digits = sum(_expand_pic_count(tok) for tok in re.findall(r"9(?:\(\d+\))?", int_part))
    dec_digits = sum(_expand_pic_count(tok) for tok in re.findall(r"9(?:\(\d+\))?", dec_part))
    return ParsedPic(
        name=name.upper(),
        pic_raw=raw,
        usage=usage.upper(),
        signed=signed,
        kind="numeric",
        int_digits=int_digits,
        dec_digits=dec_digits,
        length=int_digits + dec_digits,
    )


def parse_cobol_pics(module: str) -> dict[str, ParsedPic]:
    """Extract all PIC clauses from a module's .cbl source and its referenced copybooks."""
    cbl_path = COBOL_DIR / f"{module.strip().upper()}.cbl"
    if not cbl_path.exists():
        raise FileNotFoundError(f"COBOL source not found: {cbl_path}")

    sources: list[Path] = [cbl_path]
    cbl_text = cbl_path.read_text(encoding="utf-8", errors="replace")
    for cpy_name in re.findall(r"\bCOPY\s+([A-Z0-9_-]+)\s*\.", cbl_text, re.IGNORECASE):
        cpy_path = COPYBOOK_DIR / f"{cpy_name.upper()}.cpy"
        if cpy_path.exists():
            sources.append(cpy_path)

    pics: dict[str, ParsedPic] = {}
    for src in sources:
        for raw_line in src.read_text(encoding="utf-8", errors="replace").splitlines():
            code = raw_line[6:72] if len(raw_line) > 6 else raw_line
            if not code or code[0] in ("*", "/"):
                continue
            m = PIC_LINE_RE.match(code)
            if not m:
                continue
            field_name = m.group(1).upper()
            pic_token = m.group(2).upper()
            usage = (m.group(3) or "DISPLAY").upper()
            if field_name == "FILLER":
                continue
            if not re.fullmatch(r"S?(?:9(?:\(\d+\))?)+(?:V(?:9(?:\(\d+\))?)+)?|(?:X(?:\(\d+\))?)+", pic_token):
                continue
            pics[field_name] = parse_pic_clause(field_name, pic_token, usage)
    return pics
