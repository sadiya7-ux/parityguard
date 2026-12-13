from datetime import datetime, timezone
import json
import pandas as pd
import streamlit as st

from ui.config import REPORTS_DIR
from ui.data_loader import load_mutant_study, load_oracle_risk, load_real_diffs
from ui.reports.pdf_generator import generate_pdf_report
from ui.review_store import load_decisions
from ui.theme import render_hero_banner
from ui.verification import compute_verification


def render(module: str, runs: list[dict], diffs: list[dict]) -> None:
    verification = compute_verification(module, runs, diffs)
    module_runs = [r for r in runs if str(r.get("module", "")).upper() == module]
    real_diffs = load_real_diffs(module, include_initial=False, max_runs_per_arm=1)
    effective_diffs = real_diffs if real_diffs else diffs
    render_hero_banner(module, verification, "REAL EVALUATION DATA" if verification["real"] else "SAMPLE — NOT REAL EVALUATION RESULTS")

    if not verification["real"]:
        st.warning("SAMPLE / INCOMPLETE DATA — Report will be clearly watermarked accordingly.")

    decisions = load_decisions()
    mod_decisions = [d for d in decisions if d.get("module") == module]
    mutants = load_mutant_study()
    oracle = load_oracle_risk()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Runs in report", len(module_runs))
    c2.metric("Real field rows", len(effective_diffs))
    c3.metric("Saved decisions", len(mod_decisions))
    c4.metric("Mutants caught", mutants.get("score_text", "n/a") if mutants else "n/a")

    if oracle:
        st.caption(f"Oracle risk validation: `{oracle.get('summary_text')}` (`{oracle.get('agrees_std_default')}/10` agree under `-std=default`).")

    if module_runs:
        with st.expander("Preview runs included in audit package", expanded=True):
            st.dataframe(
                pd.DataFrame([
                    {
                        "Arm": r.get("arm"),
                        "Run": r.get("run"),
                        "Status": r.get("status"),
                        "Repair Mismatches": r.get("repair_set_mismatches"),
                        "Held-Out Mismatches": r.get("heldout_mismatches"),
                        "Repairs": r.get("repair_attempts"),
                        "Cost (INR)": r.get("cost_inr"),
                        "Seconds": r.get("seconds"),
                    }
                    for r in module_runs
                ]),
                hide_index=True,
                width="stretch",
            )

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Generate PDF evidence report", icon=":material/picture_as_pdf:", type="primary", width="stretch"):
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            output = REPORTS_DIR / f"{module}_{timestamp}.pdf"
            generate_pdf_report(module, module_runs, effective_diffs, verification, decisions, output)
            data = output.read_bytes()
            st.download_button(
                "Download 1-page PDF report",
                data=data,
                file_name=output.name,
                mime="application/pdf",
                width="stretch",
            )
    with b2:
        bundle_payload = json.dumps(
            {
                "module": module,
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "verification": verification,
                "runs": module_runs,
                "mutant_study": mutants.get("summary_text") if mutants else None,
                "oracle_risk": oracle.get("summary_text") if oracle else None,
                "decisions": mod_decisions,
            },
            indent=2,
        )
        st.download_button(
            "Download audit JSON bundle",
            data=bundle_payload,
            file_name=f"{module}_audit_bundle.json",
            mime="application/json",
            width="stretch",
        )
