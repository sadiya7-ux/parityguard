# ParityGuard AI Layer — Integration Requirements for Teammates

This document specifies the exact interfaces and updates needed from **Sadiya**, **Tanu**, and **Touheed** to replace the Stage 1–3 mock fixtures with the full end-to-end pipeline.

## 1. Sadiya (Pipeline, Ingestion, `CONTRACT.md`)
- **Upstream Ingestion & Static Analysis Producer**:
  Implement the shared ingestion pipeline that accepts `.cbl` files, directories, or `.zip` archives and produces a `ModuleBundle` (`ai_layer/schemas.py`) containing:
  - `numbered_source: str` (via `cobc -E` copybook expansion)
  - `source_line_map: dict[int, SourceLineMapEntry]` (`expanded_line -> {cobol_file, orig_line}`)
  - `analysis_json: AnalysisJson` (paragraphs, sections, `PIC`s, arithmetic statements, risk flags, unsupported constructs)
  - `io_contract: IOContract` (`inputs`, `outputs`, `aliases`)
  - `status`: `"supported" | "incomplete" | "unsupported"`, `warnings`, `unsupported_reasons`
  Once available, replace `_discover_bundles_from_input` in `ai_layer/experiments.py` (currently marked `TODO`).
- **`CONTRACT.md` §5 Update**:
  - Document `ai_layer/` as the primary AI implementation and `llm/gemini_client.py` as the thin compatibility shim.
  - Align `run_eval.py` with `ai_layer.experiments.run_experiments(input_path, module=None, arm="C", runs=5, ...)`.
- **Call Logging Hook**:
  Pass `on_call` into `GeminiClient(on_call=...)` if shared pipeline logging is needed alongside `results/ai_layer/call_log.jsonl`.

## 2. Tanu (GnuCOBOL Runner, Diff, Verifier)
- **macOS (`Darwin`) Shared Library Extension Bug in `cobol/compiler.py`**:
  `cobol/compiler.py:module_ext()` returns `".dll" if platform.system() == "Windows" else ".so"`, producing `CBACT04C.so` and `CEE3ABD.so` on macOS. Homebrew GnuCOBOL (`libcob`) expects `.dylib` on macOS and fails with `libcob: error: module 'CBACT04C' not found` (`rc=1`), causing `cobol/runner.py:_run_batch()` to bisect 500 records and emit `error: "runtime_error"` for all 500 records. Fix: return `".dylib"` when `platform.system() == "Darwin"`.
- **Dynamic `io_contract.json` Support in `cobol/`**:
  `cobol/schemas.py` (`MODULE_SPECS`, `SUPPORTED_MODULES`), `cobol/compiler.py`, `cobol/runner.py`, `cobol/diff.py`, and `cobol/verify.py` currently accept only the 3 CardDemo modules. Update `verify_python_file` (or add a dynamic overload accepting `io_contract.json`) so arbitrary uploaded COBOL modules can be verified against `cobc` without editing `cobol/schemas.py`.
  Until then, `ai_layer.adapter.evaluate()` falls back to `verifier_mode="fixture"` and marks runs `UNVERIFIED` (never `PARITY`).
- **Held-Out Split Tagging in `cobol/diff.py`**:
  `diff_outputs()` currently omits `"split"` from diff rows (`ai_layer/run_arm.py` works around this by loading held-out IDs from `data/inputs/<MODULE>.jsonl`). Optionally include `"split"` or keep `data/inputs/<MODULE>.jsonl` as the canonical split source.

## 3. Touheed (Streamlit UI & Evidence Report)
- **Results & Summary Schema**:
  `ai_layer/experiments.py` writes per-run metadata to `results/ai_layer/<module>/<arm>/run_<n>/run_meta.json` and aggregated reports to `results/ai_layer/<module>/summary.{json,md}` and `results/ai_layer/summary.{json,md}`.
  Key fields for UI rendering:
  - `DRY_RUN` (`bool`) — must be surfaced as a banner if `true` (dry-run files live in `results/ai_layer_dryrun/`).
  - `verifier_mode`: `"real" | "fixture" | "none"` (`PARITY` is only possible when `verifier_mode == "real"`).
  - `status`: `"PARITY" | "MISMATCH" | "EXEC_ERROR" | "API_ERROR" | "BUDGET_STOP" | "UNSUPPORTED" | "UNVERIFIED"`.
  - Per-arm metrics: `parity_rate`, `modules_fully_verified`, `time_s` / `tokens_total` / `cost_inr` / `repair_attempts` (`median`, `min`, `max`), `status_counts`, `invalid_citations_count`, `failed_run_paths`.
