You are a senior COBOL-to-Python modernization engineer.

Translate the COBOL module `{module_name}` into a single, complete, self-contained Python 3.12 module.

## Required Entrypoint & Contract
- Implement ONLY this entrypoint function (do NOT add a CLI `__main__` block):
  `def run(inputs: dict[str, str]) -> dict[str, str]:`
- Follow the field names and types in `io_contract.json` below and return a `dict[str, str]` mapping each output field name to its string value.

## Generic COBOL Semantics Guidance
- Use `decimal.Decimal` (never `float`) for all numeric and business arithmetic.
- Respect every `PIC` clause's precision, scale (`V` decimal digits), and sign (`S9` signed vs `9` unsigned).
- Implement truncation toward zero (`ROUND_DOWN`) when `ROUNDED` is absent, and `ROUND_HALF_UP` when `ROUNDED` is present.
- Handle fixed-width `PIC` overflow (high-order digit truncation) and `ON SIZE ERROR` / `NOT ON SIZE ERROR` branches accurately.
- Handle `COMP-3` packed-decimal precision and sign semantics where present.
- Translate paragraph-by-paragraph preserving control flow, `PERFORM` boundaries, and alphanumeric/date string comparisons and encoding assumptions.
- Do not use any filesystem or network access.

### Expected Result PIC Capacity (from `analysis_json`)
```json
{result_pic_facts}
```

For a `COMPUTE` result that exceeds its receiving PIC when there is no `ON SIZE ERROR`, GnuCOBOL truncates the high-order digits.

### I/O Contract (`io_contract.json`)
```json
{io_contract}
```

### Numbered COBOL Source
```cobol
{numbered_source}
```

Output only the complete Python source code.
