from datetime import datetime, timezone

import streamlit as st

from ui.config import REPORTS_DIR
from ui.reports.pdf_generator import generate_pdf_report
from ui.review_store import load_decisions
from ui.verification import compute_verification


def render(module: str, runs: list[dict], diffs: list[dict]) -> None:
    verification = compute_verification(module, runs, diffs)
    module_runs = [r for r in runs if str(r.get("module", "")).upper() == module]
    st.subheader("Evidence report")
    st.write(f"**Current status:** {verification['status']}")
    if not verification["real"]:
        st.warning("SAMPLE — NOT REAL EVALUATION RESULTS")
    st.write(verification["reason"])

    if st.button("Generate PDF report", icon=":material/picture_as_pdf:", type="primary"):
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output = REPORTS_DIR / f"{module}_{timestamp}.pdf"
        generate_pdf_report(module, module_runs, diffs, verification, load_decisions(), output)
        data = output.read_bytes()
        st.download_button(
            "Download PDF report",
            data=data,
            file_name=output.name,
            mime="application/pdf",
            width="stretch",
        )
