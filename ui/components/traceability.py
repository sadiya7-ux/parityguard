import pandas as pd
import streamlit as st

from ui.data_loader import cobol_paragraph_snippet, load_inputs, load_real_diffs, load_rules, source_line
from ui.review_store import load_decisions


def render(module: str, diffs: list[dict]) -> None:
    real_diffs = load_real_diffs(module, include_initial=True, max_runs_per_arm=1)
    module_diffs = real_diffs if real_diffs else [d for d in diffs if str(d.get("module", module)).upper() == module]
    if not module_diffs:
        st.info("No field-level diff rows are available for traceability on this module.")
        return

    arms_avail = sorted({str(d.get("arm", "Sample")) for d in module_diffs})
    c_arm, c_id = st.columns(2)
    selected_arm = c_arm.selectbox("Artifact Arm", arms_avail, index=len(arms_avail) - 1, key=f"tr_arm_{module}")
    arm_rows = [d for d in module_diffs if str(d.get("arm", "Sample")) == selected_arm]
    ids = sorted({str(d.get("id", d.get("record_id", "UNKNOWN"))) for d in arm_rows}, key=lambda s: int(s) if s.isdigit() else 999999)
    selected_id = c_id.selectbox("Record ID", ids, key=f"tr_id_{module}")

    matching_rows = [d for d in arm_rows if str(d.get("id", d.get("record_id"))) == selected_id]
    row = next((d for d in matching_rows if d.get("stage") == "Final"), matching_rows[0])
    field = str(row.get("field", row.get("field_name", "UNKNOWN")))

    inputs = load_inputs(module)
    test_row = next((r for r in inputs if str(r.get("id")) == selected_id), None)
    rules = load_rules(module)
    matched_rules = [
        r for r in rules
        if any(str(f.get("name", "")).upper() == field.upper() for f in r.get("fields", []))
    ] or rules
    lines = source_line(module, field)
    decision = next(
        (
            d for d in load_decisions()
            if str(d.get("record_id")) == selected_id and d.get("module") == module and d.get("field") == field
        ),
        None,
    )

    if matched_rules and isinstance(matched_rules[0].get("line_start"), int):
        snippet = cobol_paragraph_snippet(
            module,
            matched_rules[0].get("paragraph_or_section"),
            field,
            int(matched_rules[0]["line_start"]),
            int(matched_rules[0].get("line_end", matched_rules[0]["line_start"])),
        )
        cobol_text = "\n".join(f"{n:04d}: {txt}" for n, txt in snippet)
    elif lines:
        cobol_text = "\n".join(f"Line {n}: {text}" for n, text in lines[:12])
    else:
        cobol_text = "Missing source-line reference"

    rule_summary = (
        matched_rules[0]
        if matched_rules
        else "Missing extracted rule artifact (run Arm C extraction for this module)"
    )

    stages = [
        ("1. COBOL source lines", cobol_text, "code"),
        ("2. Extracted business rule (`rules.json`)", rule_summary, "json" if isinstance(rule_summary, dict) else "text"),
        ("3. Deterministic PIC test record", test_row if test_row else "Missing test case", "json" if isinstance(test_row, dict) else "text"),
        ("4. GnuCOBOL expected vs Python actual", {"COBOL Expected": row.get("cobol", row.get("expected", "Missing")), "Python Actual": row.get("python", row.get("actual", "Missing")), "Arm / Stage": f"{selected_arm} ({row.get('stage', '-')})"}, "json"),
        ("5. Typed field-level diff", "MATCH (0 drift)" if row.get("match") is True else ("MISMATCH" if row.get("match") is False else "Missing"), "text"),
        ("6. Persisted reviewer decision", decision if decision else "Pending — no persisted decision", "json" if isinstance(decision, dict) else "text"),
    ]
    for index, (title, detail, kind) in enumerate(stages):
        with st.expander(title, expanded=(index in (0, 1, 3))):
            if kind == "code":
                st.code(detail, language="cobol")
            elif kind == "json":
                st.json(detail)
            else:
                st.write(detail)
        if index < len(stages) - 1:
            st.caption("↓")
