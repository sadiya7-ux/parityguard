"""Real COBOL ingestion using GnuCOBOL preprocessing."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ai_layer.schemas import (
    AnalysisArithmetic,
    AnalysisJson,
    AnalysisPicField,
    IOContract,
    IOFieldSpec,
    ModuleBundle,
    SourceLineMapEntry,
)
from cobol.schemas import MODULE_SPECS, REPO_ROOT, COPYBOOK_DIR


_PID_RE = re.compile(r"PROGRAM-ID\.\s+([A-Z0-9-]+)", re.IGNORECASE)
_LINE_RE = re.compile(r'^#line\s+(\d+)\s+"([^"]+)"')
_PIC_RE = re.compile(
    r"^\s*(\d{2})\s+([A-Z0-9-]+)\s+.*?\bPIC(?:TURE)?\s+(?:IS\s+)?"
    r"([SX9V\(\)0-9+-,\.]+)(?:\s+(COMP-3|COMP|BINARY))?",
    re.IGNORECASE,
)
_ARITH_RE = re.compile(r"^\s*(COMPUTE|ADD|SUBTRACT|MULTIPLY|DIVIDE)\b(.*)$", re.IGNORECASE)
_PARA_RE = re.compile(r"^\s{0,7}([A-Z0-9][A-Z0-9-]*)\.\s*$", re.IGNORECASE)
_EXEC_RE = re.compile(r"\bEXEC\s+(?:SQL|CICS)\b", re.IGNORECASE)


def _parse_pic(name: str, pic: str, usage: str = "DISPLAY") -> tuple[bool, int, int, int]:
    upper = pic.upper()
    signed = upper.startswith("S")
    body = upper.lstrip("S")
    if "V" in body:
        left, right = body.split("V", 1)
    else:
        left, right = body, ""

    def digits(part: str) -> int:
        total = 0
        for token in re.findall(r"([X9])(?:\((\d+)\))?", part):
            total += int(token[1]) if token[1] else 1
        return total

    int_digits = digits(left)
    dec_digits = digits(right)
    length = int_digits + dec_digits
    if "X" in upper:
        length = digits(body)
        return signed, int_digits, dec_digits, length
    return signed, int_digits, dec_digits, length


def cobc_preprocess(
    cbl_path: Path,
    *,
    copybook_dirs: list[Path] | None = None,
) -> str:
    """Run `cobc -E` and return compiler-expanded source."""
    cobc = shutil.which("cobc")
    if cobc is None:
        raise RuntimeError("GnuCOBOL compiler 'cobc' not found on PATH")
    dirs = list(copybook_dirs or [COPYBOOK_DIR])
    cmd = [cobc, "-E"]
    for directory in dirs:
        cmd.extend(["-I", str(directory)])
    cmd.append(str(cbl_path))
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"cobc preprocessing failed (rc={proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
        )
    return proc.stdout


def build_real_module_bundle(
    cbl_path: str | Path,
    *,
    copybook_dirs: list[Path] | None = None,
) -> ModuleBundle:
    """Build a ModuleBundle from real `cobc -E` output and MODULE_SPECS."""
    path = Path(cbl_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(path)

    expanded = cobc_preprocess(path, copybook_dirs=copybook_dirs)
    raw_pid = _PID_RE.search(expanded)
    module_name = raw_pid.group(1).upper() if raw_pid else path.stem.upper()

    numbered: list[str] = []
    line_map: dict[int, SourceLineMapEntry] = {}
    copybooks: list[str] = []
    pics: list[AnalysisPicField] = []
    arithmetic: list[AnalysisArithmetic] = []
    paragraphs: list[str] = []
    risks: set[str] = set()
    unsupported: list[str] = []
    warnings: list[str] = []

    current_file = path.name
    orig_line = 1
    for raw in expanded.splitlines():
        directive = _LINE_RE.match(raw)
        if directive:
            orig_line = int(directive.group(1))
            raw_file = directive.group(2)
            current_file = str(Path(raw_file).name)
            if raw_file.lower().endswith(".cpy"):
                if current_file not in copybooks:
                    copybooks.append(current_file)
            continue

        expanded_line = len(numbered) + 1
        numbered.append(f"{expanded_line:04d}: {raw}")
        line_map[expanded_line] = SourceLineMapEntry(
            expanded_line=expanded_line,
            cobol_file=current_file,
            orig_line=orig_line,
        )

        pm = _PIC_RE.match(raw)
        if pm:
            _, name, pic, usage = pm.groups()
            pic_upper = pic.upper()
            signed, int_digits, dec_digits, length = _parse_pic(name, pic_upper, usage or "DISPLAY")
            usage_upper = (usage or "DISPLAY").upper()
            analysis_pic = AnalysisPicField(
                name=name.upper(),
                pic=f"PIC {pic}",
                usage=usage_upper,
                signed=signed,
                int_digits=int_digits,
                dec_digits=dec_digits,
                length=length,
                cobol_file=current_file,
                line=expanded_line,
            )
            pics.append(analysis_pic)
            if usage_upper == "COMP-3":
                risks.add("COMP3")

        am = _ARITH_RE.match(raw)
        if am:
            verb = am.group(1).upper()
            detail = am.group(2).upper()
            rounded = "ROUNDED" in detail
            size_error = "SIZE ERROR" in detail
            arithmetic.append(
                AnalysisArithmetic(
                    verb=verb,
                    line=expanded_line,
                    target="",
                    rounded=rounded,
                    on_size_error=size_error,
                    raw=raw.strip(),
                )
            )
            if verb == "COMPUTE" and not rounded:
                risks.add("COMPUTE_NO_ROUNDED")
            if not size_error:
                risks.add("SIZE_ERROR_UNHANDLED")

        if _EXEC_RE.search(raw):
            unsupported.append(f"EXEC SQL/CICS at {current_file}:{orig_line}")
        para = _PARA_RE.match(raw)
        if para:
            name = para.group(1).upper()
            if name not in {"IDENTIFICATION", "ENVIRONMENT", "DATA", "PROCEDURE"}:
                paragraphs.append(name)
        orig_line += 1

    spec = MODULE_SPECS.get(module_name)
    if spec:
        io_contract = IOContract(
            module_name=module_name,
            inputs=[
                IOFieldSpec(
                    name=f.name,
                    kind=f.kind,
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
                    kind=f.kind,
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
    else:
        io_contract = IOContract(module_name=module_name)

    analysis = AnalysisJson(
        program_id=module_name,
        paragraphs=sorted(set(paragraphs)),
        copybooks=copybooks,
        pics=pics,
        arithmetic_statements=arithmetic,
        risk_flags=sorted(risks),
        unsupported_constructs=unsupported,
    )

    status = "unsupported" if unsupported else "supported"
    return ModuleBundle(
        module_name=module_name,
        numbered_source="\n".join(numbered),
        analysis_json=analysis,
        io_contract=io_contract,
        source_line_map=line_map,
        status=status,
        warnings=warnings,
        unsupported_reasons=unsupported,
    )
