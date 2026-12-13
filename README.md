# ParityGuard

Verified AI modernization of legacy COBOL code. Team **Latent Space**, CODERED'26 (Niveus Solutions, Track 01, PS 01).

ParityGuard translates COBOL to Python, runs both versions on the same test inputs, repairs mismatches, and reports `VERIFIED` only if the result also holds on held-out records. Otherwise the module is flagged `UNVERIFIED` for human review.


**Live Web App:** https://parityguard.onrender.com  
**Demo video:** <demo link> (pre-recorded)

## What it does
COBOL-to-Python verification: an LLM proposes the translation, and a GnuCOBOL oracle decides whether it is correct, field by field.

1. Extract business rules from a COBOL module, each linked to a COBOL line.
2. Translate to Python using `Decimal`.
3. Run the COBOL original and the Python on the same generated test records.
4. Produce a typed, field-level diff (field, COBOL value, Python value).
5. Repair from the diff, up to 3 attempts.
6. Check on 200 held-out records the model never sees, then label the module **VERIFIED** or **UNVERIFIED**.

Test records (500 per module: 300 repair, 200 held-out) are generated deterministically from the COBOL PIC clauses. The LLM never writes its own tests.

## Quickstart
```bash
# Offline demo, no API key (dry run, not a real result)
python3 run_eval.py --module CBACT04C --arm C

# Real Gemini run (needs GEMINI_API_KEY in .env, never commit it)
python3 run_eval.py --module CBACT04C --arm ALL --run 1 --live --max-calls 6

# Tests
python3 -m pytest -q

# Reviewer dashboard
python3 -m streamlit run ui/app.py

# Docker (GnuCOBOL 3.2.0 inside; runs the offline demo, no key in the image)
docker build -t parityguard -f docker/Dockerfile .
docker run --rm parityguard
```

## Results (CBACT04C, 5 live runs per arm)
Same model (`gemini-3.5-flash-lite`), same inputs, temperature 0.7, prompt version v2 for all three arms.

| Arm | Description | VERIFIED | Held-out mismatches (of 200) | Median time | Median tokens | Median cost |
|---|---|---|---|---|---|---|
| A | naive single-shot | 0 of 5 | 112 to 128 | 8.9 s | 11,168 | ₹0.0785 |
| B | single-shot, expert prompt | 0 of 5 | 2 (four runs), 37 (one run) | 9.1 s | 11,924 | ₹0.0916 |
| C | ParityGuard loop | 5 of 5 | 0 | 36.5 s | 75,425 | ₹0.5381 |

Source: `results/ai_layer/CBACT04C/summary.md`. C run 2 used 4 Gemini calls (one bounded retry after a transient error), the other C runs used 3. Calls used: 36 of the 120 budget.

## Failed and excluded attempts (kept, not hidden)
- B run 1, first attempt: API error (server disconnected); rerun succeeded. `results/ai_layer/CBACT04C/B/_failed_run_1_attempt1/`
- C run 3, first attempt: extraction failure before repair; rerun succeeded. `results/ai_layer/CBACT04C/C/_failed_run_3_attempt1/`
- A run 1 was first run on prompt v1 (`_old_prompt_v1_run_1`) and rerun on v2.
- `data/results/_excluded/` holds dry-run smoke files and one older run that are not part of the comparison.

## Prompts
Frozen at git tag `prompts-v2-frozen`. v2 was revised after inspecting v1 failures on CBACT04C, then frozen before the 15 comparison runs. Held-out records are never shown to the model.
## Team
- Sadiya: pipeline, Docker, integration
- Tanu Shree: GnuCOBOL runner, typed diff, seeded-fault tests
- Arbaaz Ahmed: Gemini prompts, baselines A and B
- Tauheed Salim Byakod: Streamlit UI, evidence report

## Folder map
- `cobol/` unmodified AWS CardDemo COBOL sources, `copybooks/`, `harnesses/`, `reference/` baselines, GnuCOBOL runner (`runner.py`), typed diff (`diff.py`), verifier CLI (`verify.py`), mutant study (`mutants.py`), and oracle risk check (`oracle_risk.py`)
- `generator/` PIC clause parser (`pic_parser.py`) and deterministic test input generator (`test_generator.py`)
- `llm/` Gemini prompts and client
- `pipeline/` repair loop and sandbox
- `ui/` Streamlit reviewer UI and dashboard
- `data/` inputs, samples, results
- `docker/` Dockerfiles
- `tests/` automated unit and integration tests

## Setup
1. Install **Python 3.12+** and **GnuCOBOL 3.2+** (`cobc` on `PATH`).
2. Clone the repo, then create a virtual environment: `python -m venv .venv`
3. Activate it (Git Bash): `source .venv/Scripts/activate`
4. Install: `python -m pip install -r requirements.txt`
5. Copy `.env.example` to `.env` and add your own Gemini API key. Never commit `.env`.

## Module Compilation Status (Hour 2 Gate)
All 3 unmodified AWS CardDemo batch modules compile cleanly in GnuCOBOL 3.2 (`-std=ibm`) using the copybooks in `cobol/copybooks/`, preprocess via `cobc -E` (`ai_layer.ingest.build_real_module_bundle`), and pass end-to-end through `cobol/verify.py`, `ai_layer.adapter.evaluate`, and `pipeline.orchestrator.run_pipeline` across `repair` (300), `heldout` (200), and full (500) splits with 0 mismatches:
- `cobol/CBACT04C.cbl` — Batch interest calculator (**PASS**, compiled as loadable module `-m` driven by `cobol/harnesses/CBACT04C_BATCH.cbl`)
- `cobol/CBTRN02C.cbl` — Daily transaction validation & posting (**PASS**)
- `cobol/CBTRN03C.cbl` — Transaction detail report (**PASS**)

## How to run (Oracle, Generator & Verifier)
Run all commands from the repository root:

1. **Compile all 3 CardDemo modules and harnesses in GnuCOBOL:**
   ```bash
   python -m cobol.compiler
   ```
2. **Generate deterministic PIC-driven test inputs (500 records/module: 300 `repair`, 200 `heldout`):**
   ```bash
   python -m generator.test_generator
   ```
   Writes `data/inputs/CBACT04C.jsonl`, `data/inputs/CBTRN02C.jsonl`, and `data/inputs/CBTRN03C.jsonl`.
3. **Verify any translated Python file against the GnuCOBOL oracle and print field-level diffs:**
   ```bash
   python -m cobol.verify CBACT04C cobol/reference/cbact04c_ref.py
   python -m cobol.verify CBTRN02C cobol/reference/cbtrn02c_ref.py
   python -m cobol.verify CBTRN03C cobol/reference/cbtrn03c_ref.py
   ```
   Pass any candidate Python script (reads `sys.argv[1]` JSONL and prints `{"id": ..., "fields": {...}, "error": null}` lines to stdout) and optionally `--json` or `--diff-out <path>`.
4. **Run the 20 seeded-fault mutant study (`rounding_mode`, `sign`, `overflow`):**
   ```bash
   python -m cobol.mutants
   ```
5. **Run the 10 IBM Enterprise COBOL vs GnuCOBOL oracle-risk boundary cases:**
   ```bash
   python -m cobol.oracle_risk
   ```
6. **Run the full automated verification test suite:**
   ```bash
   python -m unittest discover -s tests -v
   ```

## Module Input/Output Contracts (`CONTRACT.md` compliant)
All numeric JSON values are strings (never floats).
- **`CBACT04C`**:
  - Inputs: `TRAN-CAT-BAL` (`PIC S9(09)V99`), `DIS-INT-RATE` (`PIC S9(04)V99`, `RATE` also accepted by `run_cobol`)
  - Outputs: `WS-MONTHLY-INT` (`PIC S9(09)V99`)
- **`CBTRN02C`**:
  - Inputs: `DALYTRAN-AMT` (`PIC S9(09)V99`), `DALYTRAN-ORIG-TS` (`PIC X(26)`), `ACCT-CURR-BAL` (`PIC S9(10)V99`), `ACCT-CREDIT-LIMIT` (`PIC S9(10)V99`), `ACCT-CURR-CYC-CREDIT` (`PIC S9(10)V99`), `ACCT-CURR-CYC-DEBIT` (`PIC S9(10)V99`), `ACCT-EXPIRAION-DATE` (`PIC X(10)`), `TRAN-CAT-BAL` (`PIC S9(09)V99`), `CARD-EXISTS` (`Y`/`N`), `ACCT-EXISTS` (`Y`/`N`), `TCATBAL-EXISTS` (`Y`/`N`)
  - Outputs: `WS-VALIDATION-FAIL-REASON` (`PIC 9(04)`), `ACCT-CURR-BAL` (`PIC S9(10)V99`), `ACCT-CURR-CYC-CREDIT` (`PIC S9(10)V99`), `ACCT-CURR-CYC-DEBIT` (`PIC S9(10)V99`), `TRAN-CAT-BAL` (`PIC S9(09)V99`), `RETURN-CODE` (`PIC 9(04)`)
- **`CBTRN03C`**:
  - Inputs: `WS-START-DATE` (`PIC X(10)`), `WS-END-DATE` (`PIC X(10)`), `TRAN-AMT-1` (`PIC S9(09)V99`), `TRAN-PROC-TS-1` (`PIC X(26)`), `TRAN-CARD-NUM-1` (`PIC X(16)`), `TRAN-AMT-2` (`PIC S9(09)V99`), `TRAN-PROC-TS-2` (`PIC X(26)`), `TRAN-CARD-NUM-2` (`PIC X(16)`)
  - Outputs: `DETAIL-COUNT`, `ACCOUNT-TOTAL-COUNT`, `WS-ACCOUNT-TOTAL` (`PIC S9(09)V99`), `WS-PAGE-TOTAL` (`PIC S9(09)V99`), `WS-GRAND-TOTAL` (`PIC S9(09)V99`), `REPT-GRAND-TOTAL` (`PIC +ZZZ,ZZZ,ZZZ.ZZ`)

## Seeded-Fault Mutant Study (`cobol/mutants.py`)
Saved JSON report for UI/evidence reporting: [`docs/evidence/mutant_study.json`](docs/evidence/mutant_study.json).

Verified against GnuCOBOL 3.2 (`-std=ibm`) across all 3 modules (`500` records per module, `300` repair + `200` held-out):
- **Total caught:** **20 of 20 caught**
  - `rounding_mode`: **7 of 7** (`ROUND_HALF_UP`, `ROUND_HALF_EVEN`, `ROUND_CEILING`, `ROUND_FLOOR`, `ROUND_UP`, float arithmetic, intermediate division quantization)
  - `sign`: **6 of 6** (unsigned output, `abs(bal)`, modulo-wrap sign flip on negative overflow, `abs(amt)` debit accumulation, inverted debit subtraction in `WS-TEMP-BAL`, floating sign placement in `PIC +ZZZ,ZZZ,ZZZ.ZZ`)
  - `overflow`: **7 of 7** (omitted `PIC S9(09)V99` truncation on `WS-MONTHLY-INT`, 8-digit/10-digit wrong PIC width, omitted `WS-TEMP-BAL` truncation, omitted `ACCT-CURR-BAL` truncation, omitted `WS-PAGE-TOTAL`/`WS-GRAND-TOTAL` truncation, 8-digit wrong report total PIC)

## Oracle Risk: IBM Enterprise COBOL vs. GnuCOBOL 3.2 (`cobol/oracle_risk.py`)
Saved report artifacts: [`docs/evidence/oracle_risk.json`](docs/evidence/oracle_risk.json) and [`docs/evidence/oracle_risk.md`](docs/evidence/oracle_risk.md).

GnuCOBOL is **not** IBM z/OS Enterprise COBOL. We evaluated 10 hand-derived boundary cases (`cobol/harnesses/ORACLE_RISK.cbl`) comparing IBM Enterprise COBOL rules against GnuCOBOL 3.2 (`-std=ibm` and `-std=default`). **6 of 10 agree; 4 disagree honestly under `-std=ibm`:**

| Case | Category | Description | IBM Enterprise COBOL Expected | GnuCOBOL `-std=ibm` Observed | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `OR01` | Rounding | `COMPUTE WS-INT = (15.00 * 6.00) / 1200` (no `ROUNDED`) | `0.07` | `0.07` | **AGREE** |
| `OR02` | Rounding + Sign | `COMPUTE WS-INT = (-15.00 * 6.00) / 1200` (no `ROUNDED`) | `-0.07` | `-0.07` | **AGREE** |
| `OR03` | Rounding | `COMPUTE WS-INT ROUNDED = (15.00 * 6.00) / 1200` | `0.08` | `0.08` | **AGREE** |
| `OR04` | Rounding + Sign | `COMPUTE WS-INT ROUNDED = (-15.00 * 6.00) / 1200` | `-0.08` | `-0.08` | **AGREE** |
| `OR05` | Overflow | `1234567890.55` into `PIC S9(09)V99` without `ON SIZE ERROR` | `234567890.55` | `234567890.55` | **AGREE** |
| `OR06` | Size Error | `ON SIZE ERROR` preserves prior target (`12.34`) and sets flag | `12.34\|Y` | `12.34\|Y` | **AGREE** |
| `OR07` | Compiler Option | `MOVE 12345 TO PIC S9(04) BINARY` (default `TRUNC(STD)`) | `2345` | `12345` (`-std=default` gives `2345`) | **DISAGREE** |
| `OR08` | `COMP-3` Nibble | Arithmetic on `SPACE`-filled `PIC S9(05) COMP-3` | `S0C7_ABEND` | `+20203\|N` (no abend) | **DISAGREE** |
| `OR09` | Collation | Alphanumeric `IF 'A' < '1'` (EBCDIC vs. ASCII) | `TRUE` | `FALSE` | **DISAGREE** |
| `OR10` | Zoned Encoding | Raw `PIC X(11)` bytes for `-0.12` in `PIC S9(09)V99` | `0000000001K` (EBCDIC `0xD2`) | `0000000001r` (ASCII `0x72`) | **DISAGREE** |

**Mitigation notes:** `OR07` (`COMP`/`BINARY` truncation) can be matched to IBM `TRUNC(STD)` using GnuCOBOL `-std=default` or `-fbinary-truncate` (none of the core arithmetic in `CBACT04C`/`CBTRN02C`/`CBTRN03C` overflows `BINARY` fields). `OR08` (`COMP-3` invalid-nibble `S0C7`) and `OR09` (EBCDIC vs. ASCII collation on alphanumeric keys) remain genuine z/OS semantic gaps when validating on an ASCII GnuCOBOL host.

## Credits
COBOL sources come from AWS CardDemo (Apache-2.0).

## AI Layer (Task 3 — `ai_layer/`)

### Architecture
- **`ai_layer/config.py`**: Uses `gemini-3.5-flash-lite` for extraction, translation, and repair across Arms A, B, and C with shared generation settings (`TEMPERATURE=0.7`, `TOP_P=0.95`, `MAX_OUTPUT_TOKENS=8192`, `MAX_INPUT_TOKENS=32768`). `gemini-3.1-flash-lite` is reserved as a fallback only. Both models' project quotas (15 RPM, 250,000 TPM, 500 RPD) were verified in AI Studio on 12 Dec 2026.
- **`ai_layer/schemas.py`**: Pydantic v2 contracts for `ModuleBundle`, `AnalysisJson`, `IOContract`, `RulesFile`, `DiffReport`, and `GenResult`.
- **`ai_layer/prompt_renderer.py` & `ai_layer/prompts/*.md`**: Strict Markdown templates (`extract.md`, `translate.md`, `repair.md`, `baseline_a.md`, `baseline_b.md`) allowing only the 7 approved placeholders and failing on missing or unresolved tokens.
- **`ai_layer/gemini_client.py`**: `GeminiClient` (exponential backoff + jitter on transient 429/5xx, `MAX_RETRIES=4`; daily-quota 429 stops without retry), `on_call` hook, and call-log rows tagged with `client: "gemini"` or `"fake"`. Offline fake-client logs default to a temporary directory.
- **`ai_layer/extract.py`, `translate.py`, `repair.py`, `baselines.py`**: Arm C (`extract_rules` with citation validation -> `translate` -> bounded `repair` on max 10 grouped repair-set diffs) and single-call Arms A/B.
- **`ai_layer/guards.py`**: `guard_outgoing_prompt` blocks held-out record IDs and `"split": "heldout"` markers on every outgoing prompt.
- **`ai_layer/adapter.py`**: Appends the fixed `if __name__ == "__main__":` JSONL CLI wrapper identically across Arms A, B, and C, and wraps `cobol/verify.py:verify_python_file` with `verifier_mode: "real" | "fixture"`.
- **`ai_layer/budget.py`, `run_arm.py`, `experiments.py`**: Pre-call atomic `budget.json` counter, per-run artifact persistence, `--resume`, `--dry-run`, `--smoke`, and median/(min, max) aggregation.
- **`llm/gemini_client.py`**: Thin compatibility shim exposing `CONTRACT.md` §5 signatures over `ai_layer/`.

### Setup & Model Pinning
1. Create a Python 3.12 virtual environment and install AI-layer dependencies:
   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements-dev.txt
   ```
2. Set `GEMINI_API_KEY` in `.env` (never commit `.env`; `.gitignore` excludes both `.env` and `results/`).
3. Check current `generateContent` model availability with `scripts/list_models.py`. `gemini-3.5-flash-lite` is used for all calls; `gemini-3.1-flash-lite` is reserved as a fallback. Model-specific RPM, TPM, and RPD in `ai_layer/config.py` are verified from AI Studio for the Default Gemini Project (12 Dec 2026). `BudgetTracker` enforces per-model daily RPD:
   ```bash
   .venv/bin/python scripts/list_models.py
   ```

### Running Experiments
- **Offline dry-run** (no API key required; writes only to `results/ai_layer_dryrun/` with `DRY_RUN: true`):
  ```bash
  .venv/bin/python -m ai_layer.experiments --input tests/fixtures/ROUNDTEST.cbl --arm ALL --runs 1 --dry-run
  ```
- **Single-call smoke check** (1 real call: Arm A, 1 module, 1 run; requires typed `SMOKE` confirmation):
  ```bash
  .venv/bin/python -m ai_layer.experiments --input cobol/CBACT04C.cbl --module CBACT04C --arm A --runs 1 --smoke
  ```
- **Live pipeline run with a per-invocation API-attempt cap**:
  ```bash
  .venv/bin/python run_eval.py --module CBACT04C --arm C --live --max-calls 8
  ```
- **Full run & two-day resume** (sleeps `REQUEST_INTERVAL` between calls; skips `PARITY`/`MISMATCH`/`EXEC_ERROR`/`UNVERIFIED`/`UNSUPPORTED`, reruns `API_ERROR`/`BUDGET_STOP`):
  ```bash
  .venv/bin/python -m ai_layer.experiments --input cobol/ --all --arm ALL --runs 5 --yes
  .venv/bin/python -m ai_layer.experiments --input cobol/ --all --arm ALL --runs 5 --resume --yes
  ```

### Budget, Results Layout, Statuses & `verifier_mode`
- **Budget**: `estimate_calls` prints the max call count before execution; exceeding `CALL_BUDGET` (120) requires `--yes`. `BudgetTracker` reserves only real Gemini calls in `results/ai_layer/budget.json` and enforces per-model daily RPD. Fake/fixture calls do not consume the real-call budget. A daily-quota 429 stops the experiment and persists a `BUDGET_STOP` run for `--resume`. Inputs exceeding `MAX_INPUT_TOKENS` return `BUDGET_STOP` without truncation.
- **Results layout**: `results/ai_layer/<module>/<arm>/run_<n>/<prompt_version>/` stores one JSON prompt/response audit per generation attempt (with SHA-256 hashes), Arm C candidate snapshots and repair-split mismatch counts, verifier reports, and `run_meta.json`. `data/results/<module>_<arm>_<prompt_version>_run<n>.json` labels each summary by prompt version and preserves older-version results. Module and overall reports are written to `summary.json` and `summary.md`.
- **Statuses**: `PARITY`, `MISMATCH`, `EXEC_ERROR`, `API_ERROR`, `BUDGET_STOP`, `UNSUPPORTED`, `UNVERIFIED`.
- **`verifier_mode`**: `"real"` when verified against `cobol/verify.py` (`PARITY` is only granted in `"real"` mode); `"fixture"` when falling back to fixture reports (recorded as `UNVERIFIED`, never `PARITY`).

### Known Limitations
- Live runs read the real COBOL sources in `cobol/`; mock bundles (`tests/fixtures/mock_bundles.py`) are not part of the live path.
- Real GnuCOBOL verification (`cobol/verify.py`) currently supports only the 3 CardDemo modules (`CBACT04C`, `CBTRN02C`, `CBTRN03C`) and requires `cobc` on `PATH`.
- MVP enforces `MAX_INPUT_TOKENS` via `BUDGET_STOP` without paragraph-level chunking.

