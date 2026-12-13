import pandas as pd
import plotly.express as px
import streamlit as st

from ui.data_loader import load_mutant_study, load_oracle_risk, load_real_diffs
from ui.verification import risk_category


def render(module: str, diffs: list[dict]) -> None:
    tab1, tab2, tab3 = st.tabs([
        "Translation Mismatch Risk",
        "Seeded-Fault Mutants (20/20)",
        "Oracle Risk: z/OS vs GnuCOBOL",
    ])

    with tab1:
        real_diffs = load_real_diffs(module, include_initial=True, max_runs_per_arm=1)
        active_diffs = real_diffs if real_diffs else diffs
        rows = []
        for d in active_diffs:
            if str(d.get("module", module)).upper() != module:
                continue
            match = d.get("match")
            if isinstance(match, str):
                match = match.lower() == "true"
            category, severity = risk_category(
                d.get("cobol", d.get("expected")),
                d.get("python", d.get("actual")),
                str(d.get("field", d.get("field_name", ""))),
                bool(match),
            )
            if not match:
                rows.append({
                    "Arm": d.get("arm", "Sample"),
                    "Stage": d.get("stage", "-"),
                    "Category": category,
                    "Severity": severity,
                    "Record ID": d.get("id", d.get("record_id")),
                    "Field": d.get("field", d.get("field_name")),
                    "COBOL": d.get("cobol", d.get("expected")),
                    "Python": d.get("python", d.get("actual")),
                })
        if not rows:
            st.success("No field-level mismatches are present in loaded evidence for this module.")
        else:
            df = pd.DataFrame(rows)
            if real_diffs:
                st.caption("Showing real mismatch taxonomy observed across evaluated Arm A, Arm B, and pre-repair Arm C artifacts.")
            c1, c2 = st.columns(2)
            with c1:
                counts = df.groupby(["Category", "Arm"]).size().reset_index(name="Count")
                fig = px.bar(counts, x="Category", y="Count", color="Arm", barmode="group")
                fig.update_layout(template="plotly_white", height=320, title="Mismatches by category & arm")
                st.plotly_chart(fig, width="stretch")
            with c2:
                counts = df.groupby(["Severity"]).size().reset_index(name="Count")
                fig = px.pie(
                    counts,
                    names="Severity",
                    values="Count",
                    hole=0.55,
                    color="Severity",
                    color_discrete_map={"High": "#DC2626", "Medium": "#D97706", "Low": "#059669"},
                )
                fig.update_layout(template="plotly_white", height=320, title="Severity breakdown")
                st.plotly_chart(fig, width="stretch")
            st.dataframe(df.head(500), hide_index=True, width="stretch")

    with tab2:
        mutants = load_mutant_study()
        if not mutants:
            st.warning("Seeded-fault study JSON is missing.")
        else:
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Total Caught", mutants.get("score_text", "n/a"))
            k2.metric("Catch Rate", f"{float(mutants.get('catch_rate', 0)) * 100:.0f}%")
            k3.metric("Target Met (>=18/20)", "YES" if mutants.get("target_met") else "NO")
            k4.metric("Compiler Oracle", "GnuCOBOL 3.2 (-std=ibm)")

            c1, c2 = st.columns(2)
            with c1:
                cat_rows = [
                    {"Category": k, "Caught": v["caught"], "Total": v["total"]}
                    for k, v in mutants.get("by_category", {}).items()
                ]
                fig_mc = px.bar(cat_rows, x="Category", y="Caught", color="Category", text_auto=True)
                fig_mc.update_layout(template="plotly_white", height=280, showlegend=False, title="Mutants caught by category")
                st.plotly_chart(fig_mc, width="stretch")
            with c2:
                mod_rows = [
                    {"Module": k, "Caught": v["caught"], "Total": v["total"]}
                    for k, v in mutants.get("by_module", {}).items()
                ]
                fig_mm = px.bar(mod_rows, x="Module", y="Caught", color="Module", text_auto=True)
                fig_mm.update_layout(template="plotly_white", height=280, showlegend=False, title="Mutants caught by module")
                st.plotly_chart(fig_mm, width="stretch")

            m_list = mutants.get("mutants", [])
            st.dataframe(
                pd.DataFrame([
                    {
                        "ID": m.get("mutant_id"),
                        "Module": m.get("module"),
                        "Category": m.get("category"),
                        "Caught": "CAUGHT" if m.get("caught") else "MISSED",
                        "Mismatches": m.get("field_mismatches"),
                        "Sample Diff": (
                            f"{m['sample_diff'].get('field')}: COBOL {m['sample_diff'].get('cobol')} vs Py {m['sample_diff'].get('python')}"
                            if m.get("sample_diff") else "-"
                        ),
                        "Injected Bug Description": m.get("description"),
                    }
                    for m in m_list
                ]),
                hide_index=True,
                width="stretch",
            )

    with tab3:
        oracle = load_oracle_risk()
        if not oracle:
            st.warning("Oracle-risk JSON is missing.")
        else:
            st.caption("Honest boundary validation comparing IBM Enterprise COBOL rules against host GnuCOBOL 3.2 (`cobol/harnesses/ORACLE_RISK.cbl`).")
            o1, o2, o3 = st.columns(3)
            o1.metric("Agree (`-std=ibm`)", f"{oracle.get('agrees_std_ibm')} / {oracle.get('total_cases')}")
            o2.metric("Agree (`-std=default`)", f"{oracle.get('agrees_std_default')} / {oracle.get('total_cases')}")
            o3.metric("Honest Disagreements (`-std=ibm`)", oracle.get("disagrees_std_ibm"))

            cases = oracle.get("cases", [])
            st.dataframe(
                pd.DataFrame([
                    {
                        "Case": c.get("case_id"),
                        "Category": c.get("category"),
                        "Status": c.get("status"),
                        "IBM Expected": c.get("ibm_expected"),
                        "GnuCOBOL (-std=ibm)": c.get("gnucobol_ibm"),
                        "GnuCOBOL (-std=default)": c.get("gnucobol_default"),
                        "Boundary Test": c.get("description"),
                        "Notes / Mitigation": c.get("disagreement_note") or c.get("ibm_rule"),
                    }
                    for c in cases
                ]),
                hide_index=True,
                width="stretch",
            )
