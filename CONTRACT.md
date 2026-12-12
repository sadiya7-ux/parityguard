# ParityGuard data contract

Do not change this file without telling Sadiya in the group chat first.

## Rules for everyone
- All numeric values in JSON are **strings** ("0.075"), never floats. This avoids precision loss.
- All data files are JSON Lines (.jsonl: one JSON object per line) or JSON (.json).
- Run everything from the repo root.

## 1. Test inputs: `data/inputs/<MODULE>.jsonl` (written by Tanu's generator)
One record per line:
```json
{"id": 17, "split": "repair", "fields": {"TRAN-CAT-BAL": "15.00", "RATE": "6.00"}}
```
- `split` is `"repair"` (300 records) or `"heldout"` (200 records).
- `fields` holds the input fields of that module.

## 2. Program outputs (both the COBOL runner and the translated Python produce this)
Files: `data/work/<MODULE>_cobol_out.jsonl` and `data/work/<MODULE>_python_out.jsonl`
```json
{"id": 17, "fields": {"WS-MONTHLY-INT": "0.07"}, "error": null}
```
- `error` is `null`, or a short string such as `"overflow"` or `"runtime_error"`.
- The translated Python reads the input path from `sys.argv[1]` and prints one output line per record to stdout.

## 3. Diff row (output of Tanu's `diff_outputs`)
```json
{"module": "CBACT04C", "id": 17, "field": "WS-MONTHLY-INT", "cobol": "0.07", "python": "0.08", "match": false}
```

## 4. Run summary: `data/results/<MODULE>_<ARM>_<PROMPT_VERSION>_run<N>.json` (written by Sadiya's pipeline)
```json
{
  "module": "CBACT04C",
  "arm": "C",
  "run": 1,
  "prompt_version": "v2",
  "status": "VERIFIED",
  "reason": "heldout_pass",
  "dry_run": false,
  "client": "gemini",
  "model_id": "model-id",
  "verifier_mode": "real",
  "repair_attempts": 2,
  "repair_set_mismatches": 0,
  "heldout_mismatches": 0,
  "field_diffs": {
    "total_fields_checked": 0,
    "field_mismatches": 0,
    "repair_field_mismatches": 0,
    "heldout_field_mismatches": 0
  },
  "seconds": 312.4,
  "model_time_s": 280.1,
  "tokens_in": 41000,
  "tokens_out": 9000,
  "cost_inr": 0.0,
  "gemini_calls": 6,
  "manual_fixes": 0
}
```
Allowed values:
- `arm`: `"A"`, `"B"` or `"C"`
- `status`: `"VERIFIED"`, `"UNVERIFIED"`, `"DRY_RUN_PARITY"`, `"DRY_RUN_UNVERIFIED"`, `"API_ERROR"`, `"BUDGET_STOP"`, `"EXEC_ERROR"` or `"UNSUPPORTED"`
- `dry_run`: `true` for fake-client or fixture runs; `false` only for real Gemini runs
- `client`: `"fake"` or `"gemini"`
- `prompt_version`: prompt/template version used for the run; included in result filenames
- `model_id`: Gemini model ID, or `""` for dry-run/fixture runs
- `verifier_mode`: `"real"` or `"fixture"`
- `reason`: `heldout_pass`, `repair_exhausted`, `heldout_fail`, `compile_error`, `api_error`, `budget_stop`, `daily_quota_exceeded` or `unsupported`
- `gemini_calls`: actual generation API attempts, including bounded retries

## 5. Function signatures
Arbaaz, `llm/gemini_client.py`:
- `extract_rules(cobol_src: str) -> dict`
- `translate(cobol_src: str, rules: dict, arm: str) -> str` (returns Python source)
- `repair(cobol_src: str, python_src: str, diffs: list) -> str` (returns new Python source)

Tanu, `generator/` and `cobol/`:
- `generate_inputs(module: str) -> str` (writes `data/inputs/<MODULE>.jsonl`, returns the path)
- `run_cobol(module: str, inputs_path: str, output_path: str | Path | None = None) -> str`
  (returns the output path; defaults to `data/work/<MODULE>_cobol_out.jsonl`)
- `diff_outputs(cobol_out: str, python_out: str) -> list[dict]` (diff rows)

Sadiya, `pipeline/`:
- `run_python(py_file, inputs_path, out_path)` runs translated code in the sandbox.

Touheed, `ui/`: reads **only** `data/results/*.json` (and `data/samples/*` for fake data).

## 6. Held-out rule (our key claim)
Gemini sees only `split = "repair"` records and their diffs. **Held-out records and their COBOL outputs must never be sent to Gemini.**

Before every generation attempt, including retries, the outgoing prompt is checked for held-out
record IDs, input values, and COBOL outputs. A failed check blocks the call. Each prompt version
has an isolated run directory under `results/ai_layer/<MODULE>/<ARM>/run_<N>/<PROMPT_VERSION>/`;
`calls/` stores one JSON audit record per generation attempt with prompt/response text and SHA-256
hashes. Arm C verifies repair-split records after each candidate and performs the held-out
verification only once, on the final candidate.