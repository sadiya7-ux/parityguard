import pandas as pd
import plotly.express as px
import streamlit as st

from ui.verification import compute_verification, parity_percentage


def render(module: str, runs: list[dict], diffs: list[dict]) -> None:
    module_runs = [r for r in runs if str(r.get("module", "")).upper() == module]
    verification = compute_verification(module, runs, diffs)
    successful = sum(str(r.get("status", "")).upper() == "VERIFIED" for r in module_runs)
    failed = len(module_runs) - successful
    mismatches = sum(int(r.get("heldout_mismatches", 0)) for r in module_runs if isinstance(r.get("heldout_mismatches"), int))
    repairs = sum(int(r.get("repair_attempts", 0)) for r in module_runs if isinstance(r.get("repair_attempts"), int))
    heldout = [r for r in module_runs if isinstance(r.get("heldout_mismatches"), (int, float))]

    best = max(
        ((parity_percentage(r, module) or 0.0, r) for r in module_runs),
        key=lambda t: t[0],
        default=(None, None),
    )
    overall = best[0] if best[0] is not None else None

    cards = st.columns(4)
    cards[0].metric("Evaluation runs", len(module_runs))
    cards[1].metric("Successful runs", successful)
    cards[2].metric("Failed runs", failed)
    cards[3].metric("Best observed parity", "Missing" if overall is None else f"{overall:.2f}%")

    cards = st.columns(4)
    cards[0].metric("Held-out mismatches", "Missing" if not heldout else mismatches)
    cards[1].metric("Field mismatch rows", sum(d.get("match") is False for d in diffs))
    cards[2].metric("Repair attempts", repairs)
    cards[3].metric("Verification", verification["status"])

    st.caption(verification["reason"])
    if module_runs:
        chart_df = pd.DataFrame([
            {"Arm": str(r.get("arm", "Unknown")), "Run": r.get("run", "?"),
             "Parity": parity_percentage(r, module)}
            for r in module_runs
            if parity_percentage(r, module) is not None
        ])
        if not chart_df.empty:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Parity by run**")
                fig = px.bar(chart_df, x="Arm", y="Parity", color="Arm", barmode="group",
                             text_auto=".2f", labels={"Parity": "Parity (%)"})
                fig.update_layout(template="plotly_white", height=300, showlegend=False)
                st.plotly_chart(fig, alt="Observed parity by arm and run")
            with c2:
                st.markdown("**Run status**")
                status_df = pd.DataFrame([
                    {"Arm": str(r.get("arm", "Unknown")), "Status": str(r.get("status", "UNKNOWN"))}
                    for r in module_runs
                ])
                fig = px.histogram(status_df, x="Arm", color="Status", barmode="group")
                fig.update_layout(template="plotly_white", height=300)
                st.plotly_chart(fig, alt="Evaluation status by arm")
    else:
        st.info("No evaluation runs are available for this module.")
