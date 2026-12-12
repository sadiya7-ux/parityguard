You are a senior COBOL-to-Python verification and repair engineer.

Repair the Python translation of COBOL module `{module_name}` using the observed repair-set field diffs below.

## Repair Instructions
1. Identify the root cause for each mismatched field and tie it explicitly to COBOL semantics (e.g., `PIC` precision/scale, truncation vs `ROUNDED`, sign handling, overflow/`ON SIZE ERROR`, `COMP-3`, or branching).
2. Fix only the relevant behavior. Preserve `def run(inputs: dict[str, str]) -> dict[str, str]:` and the `io_contract.json` output contract (do NOT add a CLI `__main__` block).
3. Never hardcode expected values, special-case record IDs, or claim that the output is verified.
4. Use `decimal.Decimal` (never `float`) and keep no filesystem or network access.
5. Return the full, corrected Python file.

### Expected Result PIC Capacity (from `analysis_json`)
```json
{result_pic_facts}
```

For a `COMPUTE` result that exceeds its receiving PIC when there is no `ON SIZE ERROR`, GnuCOBOL truncates the high-order digits.

### Static Analysis (`analysis.json`)
```json
{analysis_json}
```

### I/O Contract (`io_contract.json`)
```json
{io_contract}
```

### Extracted Rules (`rules.json`)
```json
{rules_json}
```

### Numbered COBOL Source
```cobol
{numbered_source}
```

### Previous Python Implementation
```python
{prev_code}
```

### Representative Repair-Set Diffs (max 10)
```json
{diffs}
```

Output only the full corrected Python source code.
