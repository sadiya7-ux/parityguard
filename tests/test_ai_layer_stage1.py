"""Offline Stage 1 tests for ParityGuard AI layer."""

from __future__ import annotations

import json
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ai_layer import config
from ai_layer.adapter import append_cli_adapter
from ai_layer.budget import BudgetExceeded, BudgetTracker
from ai_layer.extract import InputTokenLimitError, UnsupportedModuleError, extract_rules, validate_citations
from ai_layer.gemini_client import (
    DailyQuotaExceeded,
    FakeGeminiClient,
    GeminiClient,
    TransientGeminiError,
)
from ai_layer.prompt_renderer import render_prompt
from ai_layer.schemas import ExtractedRule, RulesFile
from tests.fixtures.mock_bundles import (
    COBOL_DIR,
    FIXTURES_DIR,
    build_carddemo_mock_bundle,
    build_mock_bundle_from_cbl,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_LAYER_DIR = REPO_ROOT / "ai_layer"

COBOL_RESERVED_WORDS = {
    "IDENTIFICATION", "DIVISION", "PROGRAM-ID", "DATA", "WORKING-STORAGE", "SECTION",
    "PROCEDURE", "COMPUTE", "ROUNDED", "GOBACK", "STOP", "RUN", "PIC", "PICTURE",
    "IS", "COMP", "COMP-3", "BINARY", "COPY", "EXEC", "SQL", "END-EXEC", "SELECT",
    "INTO", "FROM", "WHERE", "FILLER", "VALUE", "VALUES", "DISPLAY", "MOVE", "IF",
    "ELSE", "END-IF", "PERFORM", "EXIT", "RETURN-CODE", "WS", "CPY",
}


def _extract_fixture_identifiers(cbl_files: list[Path]) -> dict[Path, set[str]]:
    pid_re = re.compile(r"PROGRAM-ID\.\s+([A-Z0-9-]+)", re.IGNORECASE)
    data_re = re.compile(r"^\s*(?:0[1-9]|[1-4][0-9]|77|88)\s+([A-Z0-9-]+)\b", re.IGNORECASE)
    per_file: dict[Path, set[str]] = {}
    for path in cbl_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        names: set[str] = set()
        for m in pid_re.finditer(text):
            names.add(m.group(1).upper())
        for line in text.splitlines():
            dm = data_re.match(line)
            if dm:
                tok = dm.group(1).upper()
                if tok not in COBOL_RESERVED_WORDS and len(tok) >= 4:
                    names.add(tok)
        per_file[path] = names
    return per_file


def test_no_hardcoded_fixture_terms_in_ai_layer() -> None:
    """Section 1 enforcement: scan ai_layer/ and prompts/ for any fixture-specific names."""
    cbl_files = [
        COBOL_DIR / "CBACT04C.cbl",
        COBOL_DIR / "CBTRN02C.cbl",
        COBOL_DIR / "CBTRN03C.cbl",
        FIXTURES_DIR / "COMP3CALC.cbl",
        FIXTURES_DIR / "ROUNDTEST.cbl",
        FIXTURES_DIR / "SQLPROG.cbl",
        FIXTURES_DIR / "COPYPROG.cbl",
    ]
    per_file = _extract_fixture_identifiers(cbl_files)
    all_sets = list(per_file.values())
    common_to_all = set.intersection(*all_sets) if all_sets else set()
    forbidden = set().union(*all_sets) - common_to_all - COBOL_RESERVED_WORDS

    hits: list[str] = []
    for target in sorted(AI_LAYER_DIR.rglob("*")):
        if target.is_file() and target.suffix in {".py", ".md"}:
            content_upper = target.read_text(encoding="utf-8").upper()
            for term in sorted(forbidden):
                if re.search(rf"\b{re.escape(term)}\b", content_upper):
                    hits.append(f"{target.relative_to(REPO_ROOT)}: {term}")

    assert not hits, f"Hardcoded fixture terms found in ai_layer/: {hits}"


def test_prompt_renderer_strictness() -> None:
    """Prompts render cleanly with required placeholders and error on missing ones."""
    rendered = render_prompt(
        "extract",
        {
            "module_name": "TESTMOD",
            "numbered_source": "0001: IDENTIFICATION DIVISION.",
            "analysis_json": '{"program_id": "TESTMOD"}',
        },
    )
    assert "TESTMOD" in rendered
    assert "{module_name}" not in rendered

    with pytest.raises(ValueError, match="Missing required placeholders"):
        render_prompt("extract", {"module_name": "TESTMOD"})


def test_extract_rules_and_citation_validation(tmp_path: Path) -> None:
    """Extraction yields valid RulesFile and flags invalid citations without dropping them."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "COMP3CALC.cbl")
    valid_line = next(iter(bundle.source_line_map.keys()))

    fake_payload = {
        "module_name": bundle.module_name,
        "rules": [
            {
                "rule_id": "R001",
                "description": "Valid citation rule",
                "cobol_file": "COMP3CALC.cbl",
                "line_start": valid_line,
                "line_end": valid_line,
                "paragraph_or_section": "0000-MAIN",
                "fields": [{"name": "WS-TOTAL-DUE", "pic": "PIC S9(07)V99"}],
                "risk_flags": ["COMP3"],
            },
            {
                "rule_id": "R002",
                "description": "Out-of-range citation rule",
                "cobol_file": "COMP3CALC.cbl",
                "line_start": 999,
                "line_end": 1005,
                "paragraph_or_section": "0000-MAIN",
                "fields": [],
                "risk_flags": [],
            },
            {
                "rule_id": "R003",
                "description": "Wrong cobol_file citation rule",
                "cobol_file": "WRONGFILE.cbl",
                "line_start": valid_line,
                "line_end": valid_line,
                "paragraph_or_section": "0000-MAIN",
                "fields": [],
                "risk_flags": [],
            },
        ],
    }
    log_path = tmp_path / "call_log.jsonl"
    client = FakeGeminiClient(responses=[json.dumps(fake_payload)], log_path=log_path)

    rules_file, gen_res = extract_rules(bundle, client=client, run_idx=1, allow_empty_heldout_for_tests=True)
    assert gen_res.prompt_version == config.PROMPT_VERSION
    assert len(rules_file.rules) == 3  # Never dropped
    assert rules_file.rules[0].unverified_citation is False
    assert rules_file.rules[1].unverified_citation is True
    assert rules_file.rules[1].line_start == 999  # Never silently fixed
    assert rules_file.rules[2].unverified_citation is True
    assert log_path.exists()


def test_unsupported_module_never_calls_gemini() -> None:
    """Unsupported modules (e.g. EXEC SQL) raise before any Gemini call."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "SQLPROG.cbl")
    assert bundle.status == "unsupported"
    client = FakeGeminiClient(responses=["{}"])

    with pytest.raises(UnsupportedModuleError):
        extract_rules(bundle, client=client)

    assert len(client.calls) == 0


def test_over_input_token_limit_returns_budget_stop_not_truncation() -> None:
    """Oversized source raises InputTokenLimitError (BUDGET_STOP) without calling Gemini."""
    bundle = build_mock_bundle_from_cbl(FIXTURES_DIR / "ROUNDTEST.cbl")
    huge_source = bundle.numbered_source + ("\n0099: * PADDING LINE " * 20000)
    oversized = bundle.model_copy(update={"numbered_source": huge_source})
    client = FakeGeminiClient(responses=["{}"])

    with pytest.raises(InputTokenLimitError, match="BUDGET_STOP"):
        extract_rules(oversized, client=client, allow_empty_heldout_for_tests=True)

    assert len(client.calls) == 0


def test_fake_client_retry_and_permanent_failure(tmp_path: Path) -> None:
    """FakeGeminiClient exercises 429-then-success retry and permanent failure after MAX_RETRIES."""
    seen_callbacks: list[dict] = []
    log_path = tmp_path / "calls.jsonl"

    retry_client = FakeGeminiClient.retry_then_success_scenario(
        '{"ok": true}',
        log_path=log_path,
        on_call=seen_callbacks.append,
    )
    res = retry_client.generate("prompt", "fake-model", arm="C", module="TEST", run_idx=1, step="extract")
    assert res.text == '{"ok": true}'
    assert len(retry_client.calls) == 3
    assert len(retry_client.sleep_delays) == 2
    assert len(seen_callbacks) == 3

    fail_client = FakeGeminiClient.permanent_failure_scenario(status_code=503, log_path=log_path)
    with pytest.raises(TransientGeminiError):
        fail_client.generate("prompt", "fake-model", arm="C", module="TEST", run_idx=1, step="extract")
    assert len(fail_client.calls) == config.MAX_RETRIES + 1
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(records) == config.MAX_RETRIES + 1 + 3
    assert all(record["client"] == "fake" for record in records)


def test_fake_client_default_log_uses_temp_directory() -> None:
    client = FakeGeminiClient(responses=["ok"])
    client.generate("prompt", "fake-model", arm="A", module="TEST", run_idx=1, step="translate")

    assert config.RESULTS_DIR not in client.log_path.parents
    record = json.loads(client.log_path.read_text(encoding="utf-8").splitlines()[0])
    assert record["client"] == "fake"


def test_real_client_tags_successful_log_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = GeminiClient(log_path=tmp_path / "gemini_calls.jsonl", max_retries=0)
    monkeypatch.setattr(client, "_validate_model_catalog", lambda: None)
    monkeypatch.setattr(client, "_call_api", lambda prompt, model: ("ok", 7, 3, {"fake": False}))

    client.generate(
        "prompt",
        config.MODEL_MAIN,
        arm="A",
        module="TEST",
        run_idx=1,
        step="translate",
        audit_dir=tmp_path / "audit",
        pre_call_guard=lambda _: None,
    )
    record = json.loads(client.log_path.read_text(encoding="utf-8").splitlines()[0])
    assert record["client"] == "gemini"
    audit_paths = list((tmp_path / "audit").glob("*.json"))
    assert len(audit_paths) == 1
    audit = json.loads(audit_paths[0].read_text(encoding="utf-8"))
    assert audit["prompt_text"] == "prompt"
    assert audit["response_text"] == "ok"
    assert audit["prompt_version"] == config.PROMPT_VERSION
    assert audit["prompt_sha256"] == hashlib.sha256(b"prompt").hexdigest()
    assert audit["response_sha256"] == hashlib.sha256(b"ok").hexdigest()


def test_real_client_does_not_retry_daily_quota_429(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A daily quota 429 is logged and surfaced after one HTTP attempt."""
    client = GeminiClient(log_path=tmp_path / "daily.jsonl", max_retries=4)
    attempts: list[str] = []
    delays: list[float] = []

    def fail(prompt: str, model: str):
        attempts.append(model)
        raise TransientGeminiError(429, "GenerateRequestsPerDayPerProjectPerModel quota exhausted")

    monkeypatch.setattr(client, "_call_api", fail)
    monkeypatch.setattr(client, "_validate_model_catalog", lambda: None)
    client.sleep_fn = delays.append
    with pytest.raises(DailyQuotaExceeded):
        client.generate(
            "prompt",
            config.MODEL_MAIN,
            arm="A",
            module="CBACT04C",
            run_idx=1,
            step="translate",
            audit_dir=tmp_path / "audit",
            pre_call_guard=lambda _: None,
        )

    assert attempts == [config.MODEL_MAIN]
    assert delays == []
    record = json.loads((tmp_path / "daily.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["quota_exhausted"] == "daily"
    assert record["client"] == "gemini"
    assert client.api_attempts == 1


def test_real_retry_attempts_consume_run_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tracker = BudgetTracker(tmp_path / "budget.json", run_call_cap=1)
    client = GeminiClient(log_path=tmp_path / "calls.jsonl", max_retries=1)
    attempts: list[str] = []
    monkeypatch.setattr(client, "_validate_model_catalog", lambda: None)

    def fail_once(prompt: str, model: str):
        attempts.append(model)
        raise TransientGeminiError(503, "temporary unavailable")

    monkeypatch.setattr(client, "_call_api", fail_once)
    with pytest.raises(BudgetExceeded, match="Run call cap exceeded"):
        client.generate(
            "prompt",
            config.MODEL_MAIN,
            arm="A",
            module="TEST",
            run_idx=1,
            step="translate",
            budget_tracker=tracker,
            audit_dir=tmp_path / "audit",
            pre_call_guard=lambda _: None,
        )

    assert attempts == [config.MODEL_MAIN]
    assert client.api_attempts == 1
    assert tracker.used_calls == 1
    records = [json.loads(line) for line in client.log_path.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["client"] == "gemini"
    audit_records = list((tmp_path / "audit").glob("*.json"))
    assert len(audit_records) == 1
    assert json.loads(audit_records[0].read_text(encoding="utf-8"))["response_text"] == ""


def test_real_client_fails_loudly_on_todo_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Real GeminiClient refuses unset/TODO model IDs."""
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    client = GeminiClient(log_path=tmp_path / "calls.jsonl")
    with pytest.raises(ValueError, match="TODO"):
        client.generate("hello", "TODO_MODEL", arm="C", module="TEST", run_idx=1, step="extract")


def test_cli_adapter_executes_run_contract(tmp_path: Path) -> None:
    """append_cli_adapter wraps `def run(inputs)` into cobol/verify.py JSONL CLI format."""
    body = (
        "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
        "    return {'OUT': str(int(inputs['A']) + 1)}\n"
    )
    py_file = tmp_path / "cand.py"
    py_file.write_text(append_cli_adapter(body), encoding="utf-8")

    in_file = tmp_path / "in.jsonl"
    in_file.write_text('{"id": 1, "split": "repair", "fields": {"A": "41"}}\n', encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(py_file), str(in_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    row = json.loads(proc.stdout.strip())
    assert row == {"id": 1, "fields": {"OUT": "42"}, "error": None}


def test_carddemo_mock_bundle_derivation() -> None:
    """CardDemo mock bundle derives source, copybooks, and contract read-only."""
    bundle = build_carddemo_mock_bundle("CBACT04C")
    assert bundle.status == "supported"
    assert len(bundle.analysis_json.copybooks) > 0
    assert len(bundle.io_contract.inputs) == 2
    assert len(bundle.io_contract.outputs) == 1
