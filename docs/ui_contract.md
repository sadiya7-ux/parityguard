# Proposed Phase 0 Backward-Compatible UI Integration Contract

**Status:** PROPOSED — not approved, not implemented, and not an instruction to change current code or JSON.

This document defines a backward-compatible integration contract for the Phase 0 UI and evidence-report work. It does not replace any existing contract and does not authorize changing function signatures or existing JSON fields.

## Compatibility rules

- Preserve all existing field names, JSON structures, value semantics, and function signatures.
- Do not rename or remove existing fields.
- Do not change existing JSON files or implement these additions in Python unless this proposal is approved.
- Existing JSON remains valid when proposed fields are absent.
- Proposed fields are optional unless explicitly marked as existing.
- Missing evidence must remain `null` or use an explicit missing/unevaluated status.
- Never silently convert missing evidence to `0`, `false`, `"AGREE"`, `"DISAGREE"`, an empty string, or a passing score.
- Missing data must not be inferred from repair attempts, mismatch counts, API calls, file counts, README claims, or reviewer decisions.
- Existing booleans and counts retain their historical semantics.
- Evidence coverage status is separate from evidence evaluation status.

## Existing and proposed fields

The terms below have the following meanings:

- **Existing:** already produced or consumed by the current implementation and preserved without change.
- **Proposed optional:** a proposed additive field; absent or `null` must not invalidate legacy JSON.
- **Status:** a proposed explicit state for coverage or evaluation; it must describe evidence, not assume it.

No existing field or function signature is changed by this proposal.

## 1. Run metadata

### Existing fields

The run-metadata artifact is currently produced by `ai_layer/run_arm.py`. Preserve:

- `DRY_RUN`
- `module`
- `arm`
- `run_idx`
- `model_ids`
- `temperature`
- `top_p`
- `max_output_tokens`
- `prompt_version`
- `tokens_in`
- `tokens_out`
- `tokens_total`
- `cost_inr`
- `wall_time_s`
- `repair_attempts`
- `invalid_citations`
- `verifier_mode`
- `status`
- `failure_details`
- `warnings`
- `unsupported_reasons`
- `hint_usage`

Legacy run summary fields remain valid where produced, including `run`, `seconds`, `repair_set_mismatches`, `heldout_mismatches`, `gemini_calls`, and `manual_fixes`.

### Proposed optional fields

| Field | Type | Producer | Semantics |
|---|---|---|---|
| `dry_run` | boolean or `null` | Task 1 / Sadiya | Prefer lowercase `dry_run` when present; otherwise consume existing `DRY_RUN`. |
| `manual_fixes` | non-negative integer or `null` | Task 1 / Sadiya | Count of independently auditable applied manual corrections; default `null`. |

### Manual-fix measurement

A manual fix means an actual modification applied to a persisted candidate or generated artifact.

Minimum audit evidence for one manual fix:

- `correction_id`
- `operator`
- `timestamp`
- `module`
- `arm`
- `run_idx`
- `artifact_path`
- `before_digest`
- `after_digest`
- `candidate_digest`
- `applied`

Rules:

- Count once per unique `correction_id`.
- Re-saving or re-explaining an edit does not create a second count.
- An `EDIT` reviewer decision does not create a manual fix unless an applied-correction record exists.
- `ACCEPT` and `REJECT` do not create manual fixes.
- Never derive manual fixes from `repair_attempts`, mismatch counts, failed runs, or API calls.
- Every count must identify the exact run and modified artifact.
- If required evidence is unavailable, keep `manual_fixes` as `null`.

### Existing run-metadata JSON

```json
{
  "DRY_RUN": false,
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "model_ids": {
    "main": "gemini-main",
    "extract": "gemini-extract"
  },
  "temperature": 0.2,
  "top_p": 0.9,
  "max_output_tokens": 4096,
  "prompt_version": "v1",
  "tokens_in": 41000,
  "tokens_out": 9000,
  "tokens_total": 50000,
  "cost_inr": 0.0,
  "wall_time_s": 312.4,
  "repair_attempts": 2,
  "invalid_citations": 0,
  "verifier_mode": "real",
  "status": "UNVERIFIED",
  "failure_details": null,
  "warnings": [],
  "unsupported_reasons": [],
  "hint_usage": {
    "enabled": false,
    "hint_file": null,
    "applied": false
  }
}
```

### Run metadata with proposed optional fields

```json
{
  "DRY_RUN": false,
  "dry_run": false,
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "model_ids": {
    "main": "gemini-main",
    "extract": "gemini-extract"
  },
  "temperature": 0.2,
  "top_p": 0.9,
  "max_output_tokens": 4096,
  "prompt_version": "v1",
  "tokens_in": 41000,
  "tokens_out": 9000,
  "tokens_total": 50000,
  "cost_inr": 0.0,
  "wall_time_s": 312.4,
  "repair_attempts": 2,
  "invalid_citations": 0,
  "verifier_mode": "real",
  "status": "UNVERIFIED",
  "failure_details": null,
  "warnings": [],
  "unsupported_reasons": [],
  "hint_usage": {
    "enabled": false,
    "hint_file": null,
    "applied": false
  },
  "manual_fixes": null
}
```

## 2. Field-level diff

### Existing fields

The existing diff-row structure is:

- `module`
- `id`
- `field`
- `cobol`
- `python`
- `match`

Preserve `match` as a boolean:

- `true` means COBOL and Python match.
- `false` means COBOL and Python differ.
- Missing comparison evidence must use `null` or an explicit missing status, not `false`.

### Proposed optional fields

| Field | Type | Producer | Consumer |
|---|---|---|---|
| `arm` | string or `null` | Task 2 / Tanu | Traceability |
| `run_idx` | integer or `null` | Task 2 / Tanu | Traceability |
| `test_id` | string or `null` | Task 2 / Tanu | Traceability |
| `candidate_digest` | string or `null` | Task 1 / Sadiya | `diff_id` generation |
| `diff_id` | string or `null` | Task 2 / Tanu | UI, PDF, reviewer store |
| `rule_id` | string or `null` | Task 1 / Sadiya | Traceability |
| `cobol_line_ref` | string or `null` | Task 1 / Sadiya, validated by Task 2 | Traceability |

### Existing field-level diff JSON

```json
{
  "module": "CBACT04C",
  "id": 17,
  "field": "WS-MONTHLY-INT",
  "cobol": "0.07",
  "python": "0.08",
  "match": false
}
```

### Field-level diff with proposed optional fields

```json
{
  "module": "CBACT04C",
  "id": 17,
  "field": "WS-MONTHLY-INT",
  "cobol": "0.07",
  "python": "0.08",
  "match": false,
  "arm": "C",
  "run_idx": 1,
  "test_id": "17",
  "candidate_digest": "5fbbafc62fd8d1c7f1ae5b3d3a0000000000000000000000000000000000001",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd",
  "rule_id": "R001",
  "cobol_line_ref": "CBACT04C.cbl:123"
}
```

## 3. `candidate_digest` and `diff_id`

### `candidate_digest`

`candidate_digest` is the SHA-256 digest of the resulting candidate artifact bytes.

It is valid only when it is exactly 64 lowercase hexadecimal characters.

- Missing candidate identity: `candidate_digest = null`.
- Invalid candidate identity: `candidate_digest = null`.
- The UI must not treat a missing digest as an empty, zero, or synthetic digest.

### Canonical `diff_id` input

A new `diff_id` requires all of:

- `module`
- `arm`
- `run_idx`
- `test_id`
- `field`
- `candidate_digest`

```json
{
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "test_id": "17",
  "field": "WS-MONTHLY-INT",
  "candidate_digest": "5fbbafc62fd8d1c7f1ae5b3d3a0000000000000000000000000000000000001"
}
```

### Canonical serialization

- Use JSON key order exactly as listed above.
- Use `ensure_ascii=false`.
- Use `json.dumps(..., separators=(",", ":"))`.
- Serialize `run_idx` as a JSON integer.
- Serialize all string fields as JSON strings.
- Do not normalize or strip values.
- Do not include whitespace or additional fields.
- Encode the serialized text as UTF-8.
- If any required component is missing or invalid, `diff_id` must remain `null`.

Exact serialized input:

```text
{"module":"CBACT04C","arm":"C","run_idx":1,"test_id":"17","field":"WS-MONTHLY-INT","candidate_digest":"5fbbafc62fd8d1c7f1ae5b3d3a0000000000000000000000000000000000001"}
```

The exact SHA-256 result is:

```text
094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd
```

Do not infer `diff_id` from `id`, field name, COBOL/Python values, `match`, or reviewer decisions.

## 4. Rule-to-diff association

The existing extracted-rule model contains:

- `rule_id`
- `cobol_file`
- `line_start`
- `line_end`

Required handoff:

1. Task 2 / Tanu generates field-level diff evidence.
2. Task 2 supplies Task 1 / Sadiya with `module`, `arm`, `run_idx`, `test_id`, `field`, `candidate_digest`, `diff_id`, COBOL/Python values, and `match`.
3. Task 1 explicitly associates an actual extracted `rule_id` with a specific `diff_id`.
4. Task 1 supplies `cobol_file`, `line_start`, and `line_end`.
5. Task 2 validates the association against the diff, candidate identity, test identity, module, arm, run, and field.

Example validated association:

```json
{
  "rule_id": "R001",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd",
  "cobol_line_ref": "CBACT04C.cbl:123",
  "association_status": "validated"
}
```

Do not infer associations from field-name text, source-description matching, values, record position, nearby rules/diffs, or reviewer decisions.

If no validated association exists:

- `rule_id` is `null`
- `cobol_line_ref` is `null`
- `association_status` is `"missing"`

## 5. Traceability

### Existing context fields

- `module`
- `arm`
- `run_idx`

### Proposed optional fields

- `test_id`
- `rule_id`
- `cobol_line_ref`
- `diff_id`
- `links`

### Complete traceability JSON

```json
{
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "test_id": "17",
  "rule_id": "R001",
  "cobol_line_ref": "CBACT04C.cbl:123",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd",
  "links": {
    "cobol_line": "explicit",
    "rule": "explicit",
    "test": "explicit",
    "diff": "explicit"
  }
}
```

### Incomplete traceability JSON

```json
{
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "test_id": "17",
  "rule_id": null,
  "cobol_line_ref": null,
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd",
  "links": {
    "cobol_line": "missing",
    "rule": "missing",
    "test": "explicit",
    "diff": "explicit"
  }
}
```

A complete chain exists only when every relationship is explicitly produced and validated.

## 6. Seeded-fault evidence

### Authoritative coverage source

The authoritative expected mutant set is the existing `MUTANTS` constant in `cobol/mutants.py`. It defines exactly 20 mutant IDs.

The authoritative total is `len(MUTANTS)`. It must not be derived from result counts, caught counts, PDFs, or README claims.

### Existing fields

Preserve:

- `mutant_id`
- `module`
- `category`
- `description`
- `caught`
- `field_mismatches`
- `repair_field_mismatches`
- `heldout_field_mismatches`
- `sample_diff`
- `total_mutants`
- `caught_count`
- `score_text`
- `by_category`
- `mutants`

### Existing `caught` boolean semantics

- `caught=true`: mutant was evaluated and parity was not achieved.
- `caught=false`: mutant was evaluated and parity was achieved.
- Missing unevaluated evidence must not be silently converted to `true` or `false`.

For a normalized unevaluated result:

```json
{
  "caught": null,
  "evaluation_status": "unevaluated"
}
```

This must not rewrite existing producer output.

### Coverage status

- `complete`: every expected mutant ID appears exactly once.
- `partial`: at least one expected mutant is missing or duplicated.
- `missing`: no seeded-fault report exists.

### Evaluation status

- `fully_evaluated`: every represented mutant has `caught=true` or `caught=false`.
- `partially_evaluated`: at least one mutant is definite and at least one is unevaluated.
- `unevaluated`: no mutant has a definite result.
- `missing`: no evaluation evidence exists.

Complete coverage does not imply full evaluation.

### Counts

For complete coverage:

```text
total_mutants = caught_count + not_caught_count + unevaluated_count
```

Do not calculate `unevaluated_count` as `total_mutants - caught_count`.

### Seeded-fault summary JSON

```json
{
  "total_mutants": 20,
  "caught_count": 20,
  "score_text": "20 of 20",
  "by_category": {
    "rounding_mode": {
      "caught": 7,
      "total": 7
    },
    "sign": {
      "caught": 6,
      "total": 6
    },
    "overflow": {
      "caught": 7,
      "total": 7
    }
  },
  "coverage_status": "complete",
  "evaluation_status": "partially_evaluated",
  "not_caught_count": 0,
  "unevaluated_count": 0,
  "mutants": [],
  "seeded_fault_results": [
    {
      "mutant_id": "ROUND-001",
      "module": "CBACT04C",
      "category": "rounding_mode",
      "description": "Omitted PIC truncation",
      "caught": true,
      "evaluation_status": "evaluated_caught",
      "field_mismatches": 1,
      "repair_field_mismatches": 0,
      "heldout_field_mismatches": 1,
      "sample_diff": null,
      "diff_id": null
    }
  ]
}
```

### Evaluated and caught

```json
{
  "mutant_id": "ROUND-001",
  "module": "CBACT04C",
  "category": "rounding_mode",
  "description": "Omitted PIC truncation",
  "caught": true,
  "evaluation_status": "evaluated_caught",
  "field_mismatches": 1,
  "repair_field_mismatches": 0,
  "heldout_field_mismatches": 1,
  "sample_diff": null,
  "diff_id": null
}
```

### Evaluated and not caught

```json
{
  "mutant_id": "SIGN-002",
  "module": "CBTRN02C",
  "category": "sign",
  "description": "No sign mismatch was detected",
  "caught": false,
  "evaluation_status": "evaluated_not_caught",
  "field_mismatches": 0,
  "repair_field_mismatches": 0,
  "heldout_field_mismatches": 0,
  "sample_diff": null,
  "diff_id": null
}
```

### Unevaluated

```json
{
  "mutant_id": "SIGN-001",
  "module": "CBTRN02C",
  "category": "sign",
  "description": null,
  "caught": null,
  "evaluation_status": "unevaluated",
  "field_mismatches": null,
  "repair_field_mismatches": null,
  "heldout_field_mismatches": null,
  "sample_diff": null,
  "diff_id": null
}
```

## 7. Oracle-risk evidence

### Authoritative expected set

The authoritative expected-case set is the existing `CASES` constant in `cobol/oracle_risk.py`. It contains exactly 10 cases.

Existing `total_cases` is the number of returned/evaluated row objects. It does not independently verify coverage against the 10 authoritative IDs.

### Existing fields

Preserve:

- `total_cases`
- `agrees_std_ibm`
- `disagrees_std_ibm`
- `rc_by_std`
- `cases`
- `case_id`
- `category`
- `description`
- `ibm_expected`
- `ibm_rule`
- `gnucobol_ibm`
- `gnucobol_default`
- `agrees_std_ibm`
- `agrees_std_default`

### Existing historical disagreement count

The existing `disagrees_std_ibm` is historical. In the current implementation it means `len(rows) - agree_count` and may include missing or unevaluated rows.

Preserve this value and do not change or reinterpret it.

### Proposed missing-count field

`oracle_risk_missing_count` is the canonical proposed missing/unevaluated coverage count:

- Count a missing expected case once.
- Count a duplicate case ID as not valid coverage.
- Count a returned row with missing `gnucobol_ibm` or missing `agrees_std_ibm` as unevaluated.
- Do not subtract missing evidence from agreement counts.
- Do not convert missing evidence to agreement or disagreement.

### Proposed definite counts

- `definite_agreements_std_ibm`: count rows where `agrees_std_ibm=true`.
- `definite_disagreements_std_ibm`: count rows where `agrees_std_ibm=false`.
- Missing or null `agrees_std_ibm` values are excluded.

Optional proposed fields:

- `oracle_risk_evaluated_count`
- `coverage_status`
- `evaluation_status`

### Coverage status

- `complete`: all authoritative case IDs occur exactly once.
- `partial`: at least one expected case is missing or duplicated.
- `missing`: no oracle-risk report exists.

### Evaluation status

- `fully_evaluated`: every covered case has definite agreement or disagreement.
- `partially_evaluated`: at least one case is definite and at least one is missing or unevaluated.
- `unevaluated`: no case has definite agreement or disagreement.
- `missing`: no evaluation evidence exists.

Complete coverage does not imply full evaluation.

### Oracle-risk summary JSON

```json
{
  "total_cases": 10,
  "agrees_std_ibm": 6,
  "disagrees_std_ibm": 4,
  "definite_agreements_std_ibm": 6,
  "definite_disagreements_std_ibm": 4,
  "oracle_risk_missing_count": 0,
  "oracle_risk_evaluated_count": 10,
  "coverage_status": "complete",
  "evaluation_status": "fully_evaluated",
  "rc_by_std": {
    "ibm": 0,
    "default": 0
  },
  "cases": [
    {
      "case_id": "OR01",
      "category": "rounding",
      "description": "COMPUTE WS-MONTHLY-INT = (15.00 * 6.00) / 1200 without ROUNDED",
      "ibm_expected": "0.07",
      "ibm_rule": "IBM Enterprise COBOL truncates excess decimal digits toward zero.",
      "gnucobol_ibm": "0.07",
      "gnucobol_default": "0.07",
      "agrees_std_ibm": true,
      "agrees_std_default": true
    }
  ]
}
```

### Definite agreement

```json
{
  "case_id": "OR01",
  "category": "rounding",
  "description": "COMPUTE WS-MONTHLY-INT = (15.00 * 6.00) / 1200 without ROUNDED",
  "ibm_expected": "0.07",
  "ibm_rule": "IBM Enterprise COBOL truncates excess decimal digits toward zero.",
  "gnucobol_ibm": "0.07",
  "gnucobol_default": "0.07",
  "agrees_std_ibm": true,
  "agrees_std_default": true
}
```

### Definite disagreement

```json
{
  "case_id": "OR09",
  "category": "collation",
  "description": "Alphanumeric comparison: IF 'A' < '1'",
  "ibm_expected": "TRUE",
  "ibm_rule": "IBM z/OS EBCDIC places 'A' before '1'.",
  "gnucobol_ibm": "FALSE",
  "gnucobol_default": "FALSE",
  "agrees_std_ibm": false,
  "agrees_std_default": false
}
```

### Missing or unevaluated

```json
{
  "case_id": "OR10",
  "category": "zoned_encoding",
  "description": "Raw byte encoding of -0.12 in PIC S9(09)V99 USAGE DISPLAY",
  "ibm_expected": "0000000001K",
  "ibm_rule": "IBM z/OS EBCDIC encodes trailing negative as 0xD2.",
  "gnucobol_ibm": null,
  "gnucobol_default": null,
  "agrees_std_ibm": null,
  "agrees_std_default": null
}
```

## 8. Reviewer decisions

### Existing fields

The existing review store stores:

- `timestamp`
- `record_id`
- `module`
- `field`
- `previous_value`
- `corrected_value`
- `decision`
- `explanation`

The existing `save_decision()` function signature and behavior must remain unchanged.

### Proposed optional field

`diff_id` is a proposed optional string or `null`. Task 4 / Touheed persists it; Task 2 / Tanu supplies it.

Do not require `diff_id` in `save_decision()`.

### Legacy linking

A reviewer decision without `diff_id` may be linked only when `(record_id, module, field)` matches exactly one diff in the current evidence context.

- Unique match: display-only link.
- Ambiguous match: remain unlinked.
- Missing tuple values: remain unlinked.
- Multiple arms or runs: remain ambiguous unless `diff_id` is supplied.

Legacy linking does not create a manual-fix count.

### ACCEPT JSON

Existing fields:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.07",
  "corrected_value": null,
  "decision": "ACCEPT",
  "explanation": ""
}
```

With proposed `diff_id`:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.07",
  "corrected_value": null,
  "decision": "ACCEPT",
  "explanation": "",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd"
}
```

### EDIT JSON

Existing fields:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.08",
  "corrected_value": "0.07",
  "decision": "EDIT",
  "explanation": "COBOL uses rounded cent precision"
}
```

With proposed `diff_id`:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.08",
  "corrected_value": "0.07",
  "decision": "EDIT",
  "explanation": "COBOL uses rounded cent precision",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd"
}
```

An `EDIT` reviewer decision alone does not modify `manual_fixes`.

### REJECT JSON

Existing fields:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.08",
  "corrected_value": null,
  "decision": "REJECT",
  "explanation": "Python value differs from the COBOL oracle."
}
```

With proposed `diff_id`:

```json
{
  "timestamp": "2026-12-12T17:32:18Z",
  "record_id": "17",
  "module": "CBACT04C",
  "field": "WS-MONTHLY-INT",
  "previous_value": "0.08",
  "corrected_value": null,
  "decision": "REJECT",
  "explanation": "Python value differs from the COBOL oracle.",
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd"
}
```

## 9. Manual-fix audit record

This structure is proposed for auditability only. It is not a reviewer-decision substitute.

```json
{
  "correction_id": "manual-CBACT04C-C-1-17-WS-MONTHLY-INT-001",
  "operator": "reviewer-001",
  "timestamp": "2026-12-12T17:32:18Z",
  "module": "CBACT04C",
  "arm": "C",
  "run_idx": 1,
  "diff_id": "094a44d07a6cc6559aa94a17fc50fa396b09f8a00193edd72ba7487f1bd289fd",
  "artifact_path": "results/ai_layer/CBACT04C/C/run_1/code_v1.py",
  "before_digest": "d2e3f1b0cb1a8e9c6b7d8f0a2c3e4b5d6f708192a3b4c5d6e7f8091a2b3c4d5",
  "after_digest": "a1b2c3d4e5f60718293a4b5c6d7e8f901234567890abcdef1234567890abcdef",
  "candidate_digest": "5fbbafc62fd8d1c7f1ae5b3d3a0000000000000000000000000000000000001",
  "applied": true
}
```

## 10. Function-signature preservation

No existing function signature is changed.

Relevant existing signatures include:

- `extract_rules(cobol_src: str) -> dict`
- `translate(cobol_src: str, rules: dict, arm: str) -> str`
- `repair(cobol_src: str, python_src: str, diffs: list) -> str`
- `generate_inputs(module: str) -> str`
- `run_cobol(module: str, inputs_path: str) -> str`
- `diff_outputs(cobol_out: str, python_out: str) -> list[dict]`
- `run_python(py_file, inputs_path, out_path)`
- `save_decision(*, record_id, module, field, previous_value, corrected_value=None, decision, explanation, path=REVIEW_STORE)`

The UI may add optional data fields and defensive readers, but no signature may be renamed or removed as part of this proposal.

## 11. Missing-data handling

| Situation | Required representation |
|---|---|
| Candidate digest unavailable | `null` |
| `diff_id` cannot be generated | `null` |
| Rule association not validated | `rule_id=null`, `cobol_line_ref=null`, status `missing` |
| Manual-fix evidence unavailable | `manual_fixes=null` |
| Manual correction not applied | No manual-fix count; audit record `applied=false` if a record exists |
| Seeded-fault row unevaluated | `caught=null`, status `unevaluated` |
| Oracle-risk case unevaluated | Observed values and agreement fields `null` |
| Reviewer decision has no stable identity | No `diff_id`; legacy tuple linking only if unique |
| Coverage status unknown | `missing` or `partial`, not implied complete |

Never use a zero count or false boolean for missing evidence. Explicit counts may be zero only when evidence proves that no case or result is missing.

## 12. Decisions requiring approval

### Sadiya / Task 1

- Approve optional lowercase `dry_run` alongside existing `DRY_RUN`.
- Approve manual-fix audit-record persistence and storage location.
- Approve publication of `candidate_digest`.
- Approve explicit rule-association production after receiving Task 2 diff evidence.
- Approve run, arm, module, artifact, and candidate identity fields.
- Approve whether legacy `manual_fixes` fields remain authoritative or become derived.

### Tanu / Task 2

- Approve exact canonical `diff_id` serialization.
- Approve supplying generated diff evidence to Task 1.
- Approve validation of rule-to-diff associations.
- Approve `MUTANTS` as the authoritative seeded-fault expected set.
- Approve separate coverage and evaluation status definitions.
- Approve `CASES` as the authoritative oracle-risk expected set.
- Approve preserving historical `disagrees_std_ibm` while adding definite-agreement and definite-disagreement counts.
- Approve `oracle_risk_missing_count` as the canonical missing/unevaluated count.
- Approve optional fields in diff rows and oracle/seeded-fault normalized structures.

### Team leader

- Approve the manual-fix counting and audit rules.
- Approve whether the proposed contract is accepted for implementation.
- Approve ownership and sequence for Tanu-to-Sadiya evidence handoff.
- Approve which proposed optional fields are required for Phase 0 release.
- Approve the final naming and persistence location of proposed status fields.

## 13. Unresolved implementation decisions

The following remain unresolved and require team approval:

1. Whether `candidate_digest` will be published per run, per candidate artifact, or per diff.
2. Where manual-fix audit records are persisted.
3. Whether `manual_fixes` is stored, derived at read time, or both.
4. Whether the review store accepts `diff_id` in a backward-compatible optional parameter.
5. Whether normalized seeded-fault and oracle-risk structures replace or augment existing report structures.
6. Whether coverage/evaluation statuses are producer fields or UI-derived fields.
7. Whether PDFs consume all proposed fields or only a Phase 0 subset.

No item in this section is approved or implemented by this document.
