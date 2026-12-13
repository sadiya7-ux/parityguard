import pandas as pd
import plotly.express as px
import streamlit as st

from ui.verification import risk_category


def render(module: str, diffs: list[dict]) -> None:
    rows = []
    for d in diffs:
        if str(d.get("module", module)).upper() != module:
            continue
        match = d.get("match")
        if isinstance(match, str):
            match = match.lower() == "true"
        category, severity = risk_category(d.get("cobol", d.get("expected")),
                                           d.get("python", d.get("actual")),
                                           str(d.get("field", d.get("field_name", ""))),
                                           bool(match))
        if not match:
            rows.append({"Category": category, "Severity": severity,
                         "Record ID": d.get("id", d.get("record_id")),
                         "Field": d.get("field", d.get("field_name"))})
    if not rows:
        st.success("No field-level mismatches are present in loaded evidence.")
        return
    df = pd.DataFrame(rows)
    c1, c2 = st.columns(2)
    with c1:
        counts = df.groupby(["Category"]).size().reset_index(name="Count")
        fig = px.bar(counts, x="Category", y="Count", color="Category")
        fig.update_layout(template="plotly_white", height=320, showlegend=False)
        st.plotly_chart(fig, alt="Mismatch counts by risk category")
    with c2:
        counts = df.groupby(["Severity"]).size().reset_index(name="Count")
        fig = px.pie(counts, names="Severity", values="Count", hole=0.55,
                     color_discrete_map={"High": "#DC2626", "Medium": "#D97706", "Low": "#059669"})
        fig.update_layout(template="plotly_white", height=320)
        st.plotly_chart(fig, alt="Mismatch counts by severity")
    st.dataframe(df, hide_index=True, alt="Risk evidence table")
