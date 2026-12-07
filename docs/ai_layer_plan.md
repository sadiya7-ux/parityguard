# ParityGuard AI Layer Plan (Task 3 — Stage 0)

## 1. Repository Audit
- **CardDemo COBOL fixtures found**: `cobol/CBACT04C.cbl`, `cobol/CBTRN02C.cbl`, `cobol/CBTRN03C.cbl`, copybooks in `cobol/copybooks/`, harnesses in `cobol/harnesses/`, reference Python in `cobol/reference/`.
- **Existing AI / pipeline code**: `llm/`, `pipeline/`, `ui/`, `docker/` are empty (`.gitkeep` / `__init__.py` only). `.env.example` is empty.
- **Verification interface (exists)**: `cobol/verify.py:verify_python_file(module, py_file, ...)` runs `cobol/runner.py:run_cobol` + `cobol/diff.py:diff_outputs` and returns `{"summary": ..., "diffs": ...}`.
- **Missing upstream artifacts**: Generic ingestion, `analysis.json`, `io_contract.json`, and `source_line_map` do **not** exist.
- **Section 1 violations (teammate-owned)**: `cobol/schemas.py` (`MODULE_SPECS`), `cobol/compiler.py`, `cobol/runner.py`, `cobol/diff.py`, `cobol/verify.py`, and `generator/pic_parser.py` hardcode the 3 CardDemo modules.

## 2. Files to Reuse / Modify / Create
- **Reuse (read-only)**: `cobol/verify.py` (verifier), `cobol/diff.py` (diff format), `cobol/*.cbl` & `cobol/copybooks/*.cpy` (fixtures), `.gitignore` (already ignores `.env`).
- **Modify (Task 3 scope only)**: `README.md` (AI section in Stage 4), `requirements.txt`? *(Ask first: `pydantic`, `pytest` are not in `requirements.txt` yet; `google-genai` & `python-dotenv` are).*
- **Create**:
  - `ai_layer/`: `__init__.py`, `config.py`, `schemas.py`, `gemini_client.py`, `extract.py`, `translate.py`, `repair.py`, `baselines.py`, `run_arm.py`, `experiments.py`
  - `ai_layer/prompts/`: `extract.md`, `translate.md`, `repair.md`, `baseline_a.md`, `baseline_b.md`
  - `scripts/list_models.py`
  - `tests/`: `test_ai_layer_*.py`, `tests/fixtures/` (2+ small independent `.cbl` fixtures + zip/copybook cases)
  - `results/ai_layer/` (runtime artifacts & `call_log.jsonl`)

## 3. Proposed Work Package: Missing Upstream Pipeline (Needs Owner Agreement)
Because generic ingestion, static analysis (`analysis.json`), `io_contract.json`, and `source_line_map` do not exist, I have **not** built them. Proposed minimal package (to be owned by Sadiya/Tanu or delegated to me):
- **Ingestion & Compile Gate**: Accept `.cbl`/dir/zip; run `cobc -E` to expand copybooks into `numbered_source` + `source_line_map` (`expanded_line -> {file, orig_line}`); run `cobc -fsyntax-only` as compile gate; mark `EXEC SQL`/`EXEC CICS`/unresolved copybooks as `unsupported`/`incomplete`.
- **Static Analysis (`analysis.json`)**: Regex extraction of `PROGRAM-ID`, paragraphs/sections, `PIC` clauses (reusing `generator/pic_parser.py` logic), arithmetic statements (`COMPUTE`/`ADD`/`SUBTRACT`/`MULTIPLY`/`DIVIDE`), `ROUNDED`, `ON SIZE ERROR`, `COMP-3`, `REDEFINES`, and risk flags.
- **`io_contract.json`**: Derive input/output field names, `PIC` types, signedness, and scale from `LINKAGE SECTION` / `WORKING-STORAGE` / `FD` interfaces.

## 4. Integration Dependencies & Conflicts with Teammate Code
1. **Package path & signatures (`CONTRACT.md` §5 vs Task 3 spec)**: `CONTRACT.md` specifies `llm/gemini_client.py` with `extract_rules(cobol_src)`, `translate(cobol_src, rules, arm)`, `repair(cobol_src, python_src, diffs)`, and `data/results/<MODULE>_<ARM>_run<N>.json`. Task 3 specifies `ai_layer/` with `module_bundle`, `analysis`, `io_contract`, and `results/ai_layer/<module>/<arm>/run_<n>/`.
2. **Python entrypoint (`CONTRACT.md` §2 vs Task 3 §6)**: `cobol/verify.py` executes candidate Python as a CLI script (`python <py_file> <inputs.jsonl>` -> JSONL stdout), whereas Task 3 §6 specifies `def run(inputs: dict[str, str]) -> dict[str, str]`. Generated code can include a thin `if __name__ == "__main__":` JSONL adapter or `run_arm.py` can wrap `run()`.
3. **Dynamic verification**: `cobol/verify.py` rejects any module not in `SUPPORTED_MODULES` (`cobol/schemas.py`), blocking verification of new independent fixtures until `cobol/` supports dynamic `io_contract.json`.
4. **Environment**: `cobc` is not on `PATH` in the current shell; `google-genai`, `pydantic`, `pytest` need installation in a Python 3.12 `.venv`.

## 5. Open Questions
1. Who owns the minimal ingestion / `analysis.json` / `io_contract.json` / `source_line_map` work package in §3? Until built, should Stage 1–3 use clearly marked fixture/mock bundles in `tests/fixtures/`?
2. Should `ai_layer/` expose a thin compatibility shim in `llm/` (or update `CONTRACT.md` with Sadiya) to resolve the signature/path conflict?
3. For verification compatibility, should `translate.md` require `def run(inputs: dict[str, str]) -> dict[str, str]` **plus** a standard `if __name__ == "__main__":` JSONL CLI wrapper, or should the runner wrap `run()`?
4. Do you approve adding `pydantic` and `pytest` to `requirements.txt` (or dev-requirements) and creating a Python 3.12 `.venv`?
