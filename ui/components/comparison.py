import pandas as pd
import plotly.express as px
import streamlit as st

from ui.verification import parity_percentage


def render(module: str, runs: list[dict]) -> None:
    rows = []
    for r in runs:
        if str(r.get("module", "")).upper() != module:
            continue
        arm = str(r.get("arm", "Unknown"))
        run_number = r.get("run", "?")
        rows.append({
            "Arm": arm, "Run": run_number,
            "Parity": parity_percentage(r, module),
            "Execution time": r.get("seconds"),
            "Token usage": ((r.get("tokens_in") if isinstance(r.get("tokens_in"), (int, float)) else 0)
                            + (r.get("tokens_out") if isinstance(r.get("tokens_out"), (int, float)) else 0))
            if isinstance(r.get("tokens_in"), (int, float)) or isinstance(r.get("tokens_out"), (int, float)) else None,
            "API cost": r.get("cost_inr"),
            "Manual fixes": r.get("manual_fixes"),
            "Repair attempts": r.get("repair_attempts"),
            "Failures": 1 if str(r.get("status", "")).upper() != "VERIFIED" else 0,
            "Mismatches": r.get("heldout_mismatches"),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        st.info("No arm comparison measurements are available.")
        return

    metrics = [
        ("Parity", "Parity comparison", "Observed parity (%)"),
        ("Execution time", "Execution-time comparison", "Seconds"),
        ("Token usage", "Token usage comparison", "Total tokens"),
        ("API cost", "API cost comparison", "Cost"),
        ("Manual fixes", "Manual fixes comparison", "Count"),
        ("Repair attempts", "Repair attempts comparison", "Count"),
    ]
    for index, (column, title, y_label) in enumerate(metrics):
        if index % 2 == 0:
            left, right = st.columns(2)
        target = left if index % 2 == 0 else right
        with target:
            st.markdown(f"**{title}**")
            if df[column].dropna().empty:
                st.caption("Missing measurement")
                continue
            fig = px.bar(df, x="Arm", y=column, color="Arm", barmode="group",
                         hover_data=["Run"], text_auto=True)
            fig.update_layout(template="plotly_white", height=280, showlegend=False,
                              yaxis_title=y_label)
            st.plotly_chart(fig, alt=f"{title} across arms")

    st.subheader("Five-run statistics")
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
                records.append({"Arm": arm, "Measurement": column, "Median": round(float(values.median()), 3),
                                "Minimum": round(mn, 3), "Maximum": round(mx, 3), "Range": round(mx-mn, 3)})
    st.dataframe(pd.DataFrame(records), hide_index=True, alt="Arm statistics and missing measurements")
