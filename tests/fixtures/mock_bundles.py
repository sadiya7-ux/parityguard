"""Clearly marked MOCK upstream bundles for Stages 1-3 (until shared pipeline exists).

Derives numbered source, line maps, PIC metadata, and I/O contracts from existing
`cobol/*.cbl`, `cobol/copybooks/*.cpy`, `generator/pic_parser.py`, and `tests/fixtures/*.cbl`
without editing any teammate-owned files.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from ai_layer.schemas import (
    AnalysisArithmetic,
    AnalysisJson,
    AnalysisPicField,
    IOContract,
    IOFieldSpec,
    ModuleBundle,
    ModuleStatus,
    SourceLineMapEntry,
)
from generator.pic_parser import parse_pic_clause

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COBOL_DIR = REPO_ROOT / "cobol"
COPYBOOK_DIR = COBOL_DIR / "copybooks"
FIXTURES_DIR = Path(__file__).resolve().parent

_PROGRAM_ID_RE = re.compile(r"PROGRAM-ID\.\s+([A-Z0-9-]+)", re.IGNORECASE)
_COPY_RE = re.compile(r"^\s*COPY\s+([A-Z0-9-]+)\s*\.", re.IGNORECASE)
_PIC_RE = re.compile(
    r"^\s*(\d{2})\s+([A-Z0-9-]+)\s+.*?\bPIC(?:TURE)?\s+(?:IS\s+)?([SX9V\(\)0-9+-,\.]+)(?:\s+(COMP-3|COMP|BINARY))?",
    re.IGNORECASE,
)
_ARITH_RE = re.compile(r"^\s*(COMPUTE|ADD|SUBTRACT|MULTIPLY|DIVIDE)\b(.*)$", re.IGNORECASE)
_EXEC_SQL_RE = re.compile(r"\bEXEC\s+(?:SQL|CICS)\b", re.IGNORECASE)
_PARA_RE = re.compile(r"^[\s]{0,7}([A-Z0-9][A-Z0-9-]*)\.\s*$", re.IGNORECASE)


def _expand_and_number(
    cbl_path: Path,
    copybook_dirs: list[Path],
) -> tuple[str, dict[int, SourceLineMapEntry], list[str], list[str]]:
    """Expand COPY statements into numbered source and source_line_map."""
    raw_lines = cbl_path.read_text(encoding="utf-8", errors="replace").splitlines()
    numbered_lines: list[str] = []
    line_map: dict[int, SourceLineMapEntry] = {}
    copybooks_found: list[str] = []
    warnings: list[str] = []
    expanded_idx = 0

    for orig_idx, raw in enumerate(raw_lines, start=1):
        m = _COPY_RE.match(raw)
        if m:
            cpy_name = m.group(1).upper()
            cpy_path: Path | None = None
            for cdir in copybook_dirs:
                for ext in (".cpy", ".CPY", ""):
                    candidate = cdir / f"{cpy_name}{ext}"
                    if candidate.exists():
                        cpy_path = candidate
                        break
                if cpy_path:
                    break
            if cpy_path is not None:
                copybooks_found.append(cpy_path.name)
                for c_idx, c_raw in enumerate(
                    cpy_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
                ):
                    expanded_idx += 1
                    numbered_lines.append(f"{expanded_idx:04d}: {c_raw}")
                    line_map[expanded_idx] = SourceLineMapEntry(
                        expanded_line=expanded_idx,
                        cobol_file=cpy_path.name,
                        orig_line=c_idx,
                    )
                continue
            warnings.append(f"Unresolved copybook: {cpy_name}")

        expanded_idx += 1
        numbered_lines.append(f"{expanded_idx:04d}: {raw}")
        line_map[expanded_idx] = SourceLineMapEntry(
            expanded_line=expanded_idx,
            cobol_file=cbl_path.name,
            orig_line=orig_idx,
        )

    return "\n".join(numbered_lines), line_map, copybooks_found, warnings


def build_mock_bundle_from_cbl(
    cbl_path: Path,
    *,
    copybook_dirs: list[Path] | None = None,
    io_contract_override: IOContract | None = None,
) -> ModuleBundle:
    """Build a mock ModuleBundle from any .cbl file using read-only regex/pic_parser."""
    cdirs = copybook_dirs or [COPYBOOK_DIR, FIXTURES_DIR]
    numbered_source, line_map, copybooks, warnings = _expand_and_number(cbl_path, cdirs)

    raw_text = cbl_path.read_text(encoding="utf-8", errors="replace")
    pid_match = _PROGRAM_ID_RE.search(raw_text)
    module_name = pid_match.group(1).upper() if pid_match else cbl_path.stem.upper()

    pics: list[AnalysisPicField] = []
    arith: list[AnalysisArithmetic] = []
    paragraphs: list[str] = []
    risk_flags: set[str] = set()
    unsupported_constructs: list[str] = []

    for exp_line, entry in line_map.items():
        text_line = numbered_source.splitlines()[exp_line - 1].split(": ", 1)[1]
        if _EXEC_SQL_RE.search(text_line):
            unsupported_constructs.append(f"EXEC SQL/CICS at {entry.cobol_file}:{entry.orig_line}")
        pm = _PIC_RE.match(text_line)
        if pm:
            _, name, pic_str, usage = pm.groups()
            usage_str = (usage or "DISPLAY").upper()
            parsed = parse_pic_clause(name, pic_str, usage_str)
            pics.append(
                AnalysisPicField(
                    name=parsed.name,
                    pic=f"PIC {parsed.pic_raw}",
                    usage=parsed.usage,
                    signed=parsed.signed,
                    int_digits=parsed.int_digits,
                    dec_digits=parsed.dec_digits,
                    length=parsed.length,
                    cobol_file=entry.cobol_file,
                    line=exp_line,
                )
            )
            if usage_str == "COMP-3":
                risk_flags.add("COMP3")
        am = _ARITH_RE.match(text_line)
        if am:
            verb = am.group(1).upper()
            upper_line = text_line.upper()
            rounded = "ROUNDED" in upper_line
            size_err = "SIZE ERROR" in upper_line
            if verb == "COMPUTE" and not rounded:
                risk_flags.add("COMPUTE_NO_ROUNDED")
            if not size_err:
                risk_flags.add("SIZE_ERROR_UNHANDLED")
            arith.append(
                AnalysisArithmetic(
                    verb=verb,
                    line=exp_line,
                    rounded=rounded,
                    on_size_error=size_err,
                    raw=text_line.strip(),
                )
            )
        para_m = _PARA_RE.match(text_line)
        if para_m and para_m.group(1).upper() not in ("IDENTIFICATION", "DATA", "PROCEDURE"):
            paragraphs.append(para_m.group(1).upper())

    status: ModuleStatus = "supported"
    unsupported_reasons: list[str] = []
    if unsupported_constructs:
        status = "unsupported"
        unsupported_reasons.extend(unsupported_constructs)
    elif any(w.startswith("Unresolved copybook:") for w in warnings):
        status = "incomplete"
        unsupported_reasons.extend(warnings)

    analysis = AnalysisJson(
        program_id=module_name,
        paragraphs=paragraphs,
        copybooks=copybooks,
        pics=pics,
        arithmetic_statements=arith,
        risk_flags=sorted(risk_flags),
        unsupported_constructs=unsupported_constructs,
    )

    if io_contract_override is not None:
        io_contract = io_contract_override
    else:
        # Derive simple generic I/O contract from parsed PICs for fixture testing.
        inputs = [
            IOFieldSpec(
                name=p.name,
                kind="string" if "X" in p.pic else ("decimal" if p.dec_digits > 0 else "int"),
                pic=p.pic,
                signed=p.signed,
                int_digits=p.int_digits,
                dec_digits=p.dec_digits,
                length=p.length,
            )
            for p in pics[:-1]
        ]
        outputs = (
            [
                IOFieldSpec(
                    name=pics[-1].name,
                    kind="string" if "X" in pics[-1].pic else ("decimal" if pics[-1].dec_digits > 0 else "int"),
                    pic=pics[-1].pic,
                    signed=pics[-1].signed,
                    int_digits=pics[-1].int_digits,
                    dec_digits=pics[-1].dec_digits,
                    length=pics[-1].length,
                )
            ]
            if pics
            else []
        )
        io_contract = IOContract(module_name=module_name, inputs=inputs, outputs=outputs)

    return ModuleBundle(
        module_name=module_name,
        numbered_source=numbered_source,
        analysis_json=analysis,
        io_contract=io_contract,
        source_line_map=line_map,
        status=status,
        warnings=warnings,
        unsupported_reasons=unsupported_reasons,
    )


def build_carddemo_mock_bundle(module_name: str) -> ModuleBundle:
    """Build a mock ModuleBundle for a CardDemo module using cobol/schemas.py (read-only)."""
    from cobol.schemas import get_module_spec

    mod = module_name.strip().upper()
    spec = get_module_spec(mod)
    cbl_path = REPO_ROOT / spec["cbl_file"]
    io_contract = IOContract(
        module_name=mod,
        inputs=[
            IOFieldSpec(
                name=f.name,
                kind=f.kind,  # type: ignore[arg-type]
                pic=f.pic,
                signed=f.signed,
                int_digits=f.int_digits,
                dec_digits=f.dec_digits,
                length=f.length,
            )
            for f in spec["inputs"]
        ],
        outputs=[
            IOFieldSpec(
                name=f.name,
                kind=f.kind,  # type: ignore[arg-type]
                pic=f.pic,
                signed=f.signed,
                int_digits=f.int_digits,
                dec_digits=f.dec_digits,
                length=f.length,
            )
            for f in spec["outputs"]
        ],
        aliases=dict(spec.get("aliases", {})),
    )
    return build_mock_bundle_from_cbl(cbl_path, io_contract_override=io_contract)


def create_sample_zip_fixture(dest_zip: Path) -> Path:
    """Create a zip upload fixture containing COPYPROG.cbl and TESTCPY.cpy."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(FIXTURES_DIR / "COPYPROG.cbl", arcname="COPYPROG.cbl")
        zf.write(FIXTURES_DIR / "TESTCPY.cpy", arcname="TESTCPY.cpy")
    return dest_zip
