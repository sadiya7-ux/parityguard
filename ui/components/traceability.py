from pathlib import Path

import streamlit as st

from ui.data_loader import load_inputs, source_line
from ui.review_store import load_decisions


def render(module: str, diffs: list[dict]) -> None:
    module_diffs = [d for d in diffs if str(d.get("module", module)).upper() == module]
    ids = sorted({str(d.get("id", d.get("record_id", "UNKNOWN"))) for d in module_diffs})
    if not ids:
        st.info("No field-level diff rows are available for traceability.")
        return
    selected = st.selectbox("Record ID", ids)
    row = next((d for d in module_diffs if str(d.get("id", d.get("record_id"))) == selected), None)
    if not row:
        return
    field = str(row.get("field", row.get("field_name", "UNKNOWN")))
    inputs = load_inputs(module)
    test_row = next((r for r in inputs if str(r.get("id")) == selected), None)
    lines = source_line(module, field)
    decision = next((d for d in load_decisions()
                     if d.get("record_id") == selected and d.get("module") == module and d.get("field") == field), None)

    stages = [
        ("COBOL source line", "\n".join(f"Line {n}: {text}" for n, text in lines) if lines else "Missing source-line reference"),
        ("Extracted business rule", "Missing extracted rule artifact (rules.json/rule extraction file unavailable)"),
        ("Generated test case", test_row if test_row else "Missing test case"),
        ("COBOL expected result", row.get("cobol", row.get("expected", "Missing"))),
        ("Python actual result", row.get("python", row.get("actual", "Missing"))),
        ("Field-level diff", "Mismatch" if row.get("match") is False else ("Match" if row.get("match") is True else "Missing")),
        ("Reviewer decision", decision if decision else "Pending — no persisted decision"),
    ]
    for index, (title, detail) in enumerate(stages):
        with st.expander(title, expanded=index == 0):
            if isinstance(detail, dict):
                st.json(detail)
            else:
                st.write(detail)
        if index < len(stages) - 1:
            st.caption("↓")
