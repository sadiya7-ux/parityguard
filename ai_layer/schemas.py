"""Pydantic schemas for the ParityGuard AI layer and consumed upstream bundles."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ModuleStatus = Literal["supported", "incomplete", "unsupported"]
ArmName = Literal["A", "B", "C"]
RunStatus = Literal[
    "PARITY",
    "MISMATCH",
    "EXEC_ERROR",
    "API_ERROR",
    "BUDGET_STOP",
    "UNSUPPORTED",
    "UNVERIFIED",
]
RiskFlag = Literal[
    "COMPUTE_NO_ROUNDED",
    "REDEFINES",
    "COMP3",
    "DATE_ARITH",
    "PII",
    "SECURITY_LOGIC",
    "SIZE_ERROR_UNHANDLED",
    "TRUNCATION",
]

ALLOWED_RISK_FLAGS: tuple[str, ...] = (
    "COMPUTE_NO_ROUNDED",
    "REDEFINES",
    "COMP3",
    "DATE_ARITH",
    "PII",
    "SECURITY_LOGIC",
    "SIZE_ERROR_UNHANDLED",
    "TRUNCATION",
)


class SourceLineMapEntry(BaseModel):
    """Maps an expanded/numbered source line back to its original file and line."""

    expanded_line: int
    cobol_file: str
    orig_line: int


class AnalysisPicField(BaseModel):
    """Static-analysis representation of a COBOL PIC data item."""

    name: str
    pic: str
    usage: str = "DISPLAY"
    signed: bool = False
    int_digits: int = 0
    dec_digits: int = 0
    length: int = 0
    cobol_file: str = ""
    line: int = 0


class AnalysisArithmetic(BaseModel):
    """Static-analysis representation of an arithmetic statement."""

    verb: str
    line: int
    target: str = ""
    rounded: bool = False
    on_size_error: bool = False
    raw: str = ""


class AnalysisJson(BaseModel):
    """Consumed static analysis schema (analysis.json) from the shared pipeline."""

    program_id: str
    paragraphs: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    copybooks: list[str] = Field(default_factory=list)
    pics: list[AnalysisPicField] = Field(default_factory=list)
    arithmetic_statements: list[AnalysisArithmetic] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    unsupported_constructs: list[str] = Field(default_factory=list)


class IOFieldSpec(BaseModel):
    """Single input or output field in io_contract.json."""

    name: str
    kind: Literal["decimal", "int", "string", "flag"]
    pic: str
    signed: bool = False
    int_digits: int = 0
    dec_digits: int = 0
    length: int = 0


class IOContract(BaseModel):
    """Consumed I/O contract schema (io_contract.json) for generic Python translation."""

    module_name: str
    inputs: list[IOFieldSpec] = Field(default_factory=list)
    outputs: list[IOFieldSpec] = Field(default_factory=list)
    aliases: dict[str, str] = Field(default_factory=dict)


class ModuleBundle(BaseModel):
    """Consumed module bundle produced by the shared ingestion & analysis pipeline."""

    module_name: str
    numbered_source: str
    analysis_json: AnalysisJson
    io_contract: IOContract
    source_line_map: dict[int, SourceLineMapEntry] = Field(default_factory=dict)
    status: ModuleStatus = "supported"
    warnings: list[str] = Field(default_factory=list)
    unsupported_reasons: list[str] = Field(default_factory=list)


class RuleField(BaseModel):
    """Field reference inside an extracted business rule."""

    name: str
    pic: str = ""


class ExtractedRule(BaseModel):
    """Single extracted COBOL business rule with grounded source citations."""

    rule_id: str
    description: str
    cobol_file: str
    line_start: int
    line_end: int
    paragraph_or_section: str
    fields: list[RuleField] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    unverified_citation: bool = False
    citation_error: str | None = None


class RulesFile(BaseModel):
    """Strict JSON schema returned by the rule extraction step."""

    module_name: str
    rules: list[ExtractedRule] = Field(default_factory=list)


class DiffRow(BaseModel):
    """Single field-level comparison row between COBOL and Python."""

    module: str
    id: int
    field: str
    cobol: str
    python: str
    match: bool
    input_snapshot: dict[str, str] | None = None


class DiffReport(BaseModel):
    """Verification report returned by the verification adapter."""

    module: str
    parity: bool
    total_fields_checked: int
    field_mismatches: int
    repair_field_mismatches: int = 0
    heldout_field_mismatches: int = 0
    execution_ok: bool = True
    execution_error: str | None = None
    verifier_mode: Literal["real", "fixture"] = "real"
    diffs: list[DiffRow] = Field(default_factory=list)


class GenResult(BaseModel):
    """Result returned by GeminiClient.generate and FakeGeminiClient.generate."""

    text: str
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cost_inr: float = 0.0
    raw_response: Any = None
    error: str | None = None
    prompt_version: str = ""
