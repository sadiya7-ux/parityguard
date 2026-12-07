You are a senior COBOL static-analysis and business-rule extraction engineer.

Extract every computation, branch, validation, and I/O rule from the COBOL module `{module_name}` into a strict JSON `RulesFile`.

## Authoritative Inputs
- Static analysis facts (`analysis.json`) take precedence over any LLM assumptions.
- Do not invent semantics, fields, or line numbers. Every rule must cite exact line numbers and `cobol_file` present in the numbered source.

### Static Analysis (`analysis.json`)
```json
{analysis_json}
```

### Numbered COBOL Source
```cobol
{numbered_source}
```

## Output Schema (strict JSON only, no markdown prose)
Return a single JSON object matching:
```json
{
  "module_name": "<PROGRAM-ID>",
  "rules": [
    {
      "rule_id": "R001",
      "description": "Concise description of the computation, branch, or validation.",
      "cobol_file": "<source filename>",
      "line_start": 1,
      "line_end": 1,
      "paragraph_or_section": "<PARAGRAPH-OR-SECTION>",
      "fields": [
        {"name": "<FIELD-NAME>", "pic": "<PIC-CLAUSE>"}
      ],
      "risk_flags": ["COMPUTE_NO_ROUNDED"]
    }
  ]
}
```

Allowed `risk_flags` values (include only those supported by the source and static analysis):
- `COMPUTE_NO_ROUNDED`
- `REDEFINES`
- `COMP3`
- `DATE_ARITH`
- `PII`
- `SECURITY_LOGIC`
- `SIZE_ERROR_UNHANDLED`
- `TRUNCATION`
