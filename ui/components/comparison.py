import pandas as pd
import plotly.express as px
import streamlit as st

from ui.data_loader import load_budget_and_failures
from ui.theme import ARM_COLORS
from ui.verification import parity_percentage


def render(module: str, runs: list[dict]) -> None:
    rows = []
    for r in runs:
        if str(r.get("module", "")).upper() != module:
            continue
        arm = str(r.get("arm", "Unknown"))
        run_number = r.get("run", "?")
        tok_in = r.get("tokens_in") if isinstance(r.get("tokens_in"), (int, float)) else None
        tok_out = r.get("tokens_out") if isinstance(r.get("tokens_out"), (int, float)) else None
        tokens_total = (tok_in or 0) + (tok_out or 0) if (tok_in is not None or tok_out is not None) else None
        rows.append({
            "Arm": arm,
            "Run": f"Run {run_number}",
            "RunNum": int(run_number) if str(run_number).isdigit() else 99,
            "Status": str(r.get("status", "UNKNOWN")),
            "Parity": parity_percentage(r, module),
            "Execution time": r.get("seconds"),
            "Token usage": tokens_total,
            "API cost": r.get("cost_inr"),
            "Manual fixes": r.get("manual_fixes"),
            "Repair attempts": r.get("repair_attempts"),
            "Failures": 1 if str(r.get("status", "")).upper() != "VERIFIED" else 0,
            "Mismatches": r.get("heldout_mismatches"),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        st.info("No arm comparison measurements are available for this module yet.")
        return
    df = df.sort_values(["RunNum", "Arm"])

    st.markdown("### Arm Median Headline Summary")
    cols = st.columns(3)
    titles = {
        "A": "Arm A · Zero-Shot Baseline",
        "B": "Arm B · Expert COBOL Prompt",
        "C": "Arm C · ParityGuard Closed-Loop",
    }
    for col, arm in zip(cols, ("A", "B", "C")):
        arm_df = df[df["Arm"] == arm]
        with col:
            with st.container(border=True):
                st.markdown(f"**{titles[arm]}**")
                if arm_df.empty:
                    st.caption("No runs available.")
                    continue
                verified_cnt = int((arm_df["Status"].str.upper() == "VERIFIED").sum())
                st.metric("Verified runs", f"{verified_cnt} / {len(arm_df)}")
                med_par = arm_df["Parity"].median()
                med_sec = arm_df["Execution time"].median()
                med_cost = arm_df["API cost"].median()
                med_ho = arm_df["Mismatches"].median()
                st.caption(
                    f"Median parity: **{med_par:.1f}%** · Held-out mismatches median: **{med_ho:.0f}**\n\n"
                    f"Median time: **{med_sec:.2f}s** · Median cost: **₹{med_cost:.4f}**"
                )

    metrics = [
        ("Parity", "Parity comparison (% per run)", "Observed parity (%)", [0, 112]),
        ("Execution time", "Execution-time comparison (s per run)", "Seconds", None),
        ("Token usage", "Token usage comparison (tokens per run)", "Total tokens", None),
        ("API cost", "API cost comparison (INR per run)", "Cost (₹)", None),
        ("Mismatches", "Held-out mismatches (of 200 per run)", "Held-out mismatches", None),
        ("Repair attempts", "Automated repair iterations per run", "Repairs", None),
    ]
    for index, (column, title, y_label, y_range) in enumerate(metrics):
        if index % 2 == 0:
            left, right = st.columns(2)
        target = left if index % 2 == 0 else right
        with target:
            st.markdown(f"**{title}**")
            if df[column].dropna().empty:
                st.caption("Missing measurement")
                continue
            fig = px.bar(
                df,
                x="Run",
                y=column,
                color="Arm",
                barmode="group",
                color_discrete_map=ARM_COLORS,
                hover_data=["Status", "Manual fixes"],
                text_auto=".2f" if column in ("Parity", "API cost") else True,
            )
            layout_kwargs = {"template": "plotly_white", "height": 290, "yaxis_title": y_label, "xaxis_title": ""}
            if y_range is not None:
                layout_kwargs["yaxis_range"] = y_range
            fig.update_layout(**layout_kwargs)
            st.plotly_chart(fig, width="stretch")

    st.subheader("Five-run statistics (Median / Min / Max)")
    records = []
    for arm in ("A", "B", "C"):
        arm_df = df[df["Arm"] == arm]
        if arm_df.empty:
            records.append({"Arm": arm, "Measurement": "All", "Median": "Missing", "Minimum": "Missing", "Maximum": "Missing", "Range": "Missing"})
            continue
        for column in ("Parity", "Execution time", "Token usage", "API cost", "Manual fixes", "Repair attempts", "Failures", "Mismatches"):
            values = pd.to_numeric(arm_df[column], errors="coerce").dropna()
            if values.empty:
                records.append({"Arm": arm, "Measurement": column, "Median": "Missing", "Minimum": "Missing", "Maximum": "Missing", "Range": "Missing"})
            else:
                mn, mx = float(values.min()), float(values.max())
                records.append({
                    "Arm": arm,
                    "Measurement": column,
                    "Median": round(float(values.median()), 4 if column == "API cost" else 2),
                    "Minimum": round(mn, 4 if column == "API cost" else 2),
                    "Maximum": round(mx, 4 if column == "API cost" else 2),
                    "Range": round(mx - mn, 4 if column == "API cost" else 2),
                })
    st.dataframe(pd.DataFrame(records), hide_index=True, width="stretch")

    audit = load_budget_and_failures()
    budget = audit.get("budget", {})
    failures = audit.get("failures", [])
    with st.expander("API Budget & Honest Failed/Archived Attempts Audit", expanded=False):
        if budget:
            c1, c2, c3 = st.columns(3)
            c1.metric("Calls Used", budget.get("used_calls", "n/a"))
            c2.metric("Configured Call Budget", budget.get("call_budget", "n/a"))
            c3.metric("Remaining Budget", (budget.get("call_budget", 0) or 0) - (budget.get("used_calls", 0) or 0))
        if failures:
            st.dataframe(pd.DataFrame(failures), hide_index=True, width="stretch")
        else:
            st.caption("No archived failed attempts recorded.")
