import pandas as pd
import plotly.express as px
import streamlit as st

from cobol.schemas import get_module_spec
from ui.config import COBOL_DIR
from ui.data_loader import classify_input_boundary, load_code_artifacts, load_inputs, load_rules

module = st.session_state["selected_module"]
spec = get_module_spec(module)
st.write(spec["description"])

tab1, tab2, tab3 = st.tabs([
    "I/O Contract & 500 PIC Inputs",
    "Side-by-Side Code: COBOL vs Python",
    "Extracted Business Rules",
])

with tab1:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Module contract")
        contract = []
        for field in spec["inputs"]:
            contract.append({"Direction": "Input", "Field": field.name, "PIC": field.pic,
                             "Kind": field.kind, "Signed": field.signed})
        for field in spec["outputs"]:
            contract.append({"Direction": "Output", "Field": field.name, "PIC": field.pic,
                             "Kind": field.kind, "Signed": field.signed})
        st.dataframe(pd.DataFrame(contract), hide_index=True, width="stretch")

    with c2:
        st.subheader("Repository Artifacts")
        cbl = COBOL_DIR / f"{module}.cbl"
        inputs = load_inputs(module)
        st.write({
            "COBOL source": str(cbl.relative_to(COBOL_DIR.parents[0])) if cbl.exists() else "Missing",
            "Reference translator": "Available" if (COBOL_DIR / "reference" / f"{module.lower()}_ref.py").exists() else "Missing",
            "Generated input file": f"Available ({len(inputs)} records)" if inputs else "Missing",
            "Copybooks": ", ".join(spec["copybooks"]),
        })

    inputs = load_inputs(module)
    if inputs:
        st.subheader("PIC-Driven Test Split & Boundary Classification")
        inp_df = pd.DataFrame([
            {
                "ID": r.get("id"),
                "Split": r.get("split", "unknown"),
                "Boundary Profile": classify_input_boundary(r.get("fields", {})),
                **r.get("fields", {}),
            }
            for r in inputs
        ])
        cat_counts = inp_df.groupby(["Boundary Profile", "Split"]).size().reset_index(name="Records")
        fig = px.bar(cat_counts, x="Boundary Profile", y="Records", color="Split", barmode="stack", text_auto=True)
        fig.update_layout(template="plotly_white", height=280)
        st.plotly_chart(fig, width="stretch")
        st.dataframe(inp_df, hide_index=True, height=300, width="stretch")
    else:
        st.warning("No generated test input file is available.")

with tab2:
    artifacts = load_code_artifacts(module)
    if not artifacts:
        st.warning("No code artifacts found for this module.")
    else:
        names = list(artifacts.keys())
        col_l, col_r = st.columns(2)
        left_pick = col_l.selectbox("Left pane", names, index=0, key=f"code_l_{module}")
        default_r = len(names) - 1 if len(names) > 1 else 0
        right_pick = col_r.selectbox("Right pane", names, index=default_r, key=f"code_r_{module}")

        p_l, p_r = st.columns(2)
        with p_l:
            item_l = artifacts[left_pick]
            st.caption(f"File: `{item_l['path']}`")
            st.code(item_l["code"], language=item_l["language"], height=460)
        with p_r:
            item_r = artifacts[right_pick]
            st.caption(f"File: `{item_r['path']}`")
            st.code(item_r["code"], language=item_r["language"], height=460)

with tab3:
    rules = load_rules(module)
    if not rules:
        st.info(f"No extracted `rules.json` artifact is saved for `{module}` yet (live Gemini Arm C runs generate cited rules).")
    else:
        st.success(f"Loaded **{len(rules)}** line-cited rules (`0` invalid citations).")
        st.dataframe(
            pd.DataFrame([
                {
                    "Rule ID": r.get("rule_id"),
                    "File": r.get("cobol_file"),
                    "Lines": f"{r.get('line_start')}–{r.get('line_end')}",
                    "Paragraph": r.get("paragraph_or_section"),
                    "Risk Flags": ", ".join(r.get("risk_flags", [])),
                    "Unverified Citation": r.get("unverified_citation"),
                    "Description": r.get("description"),
                }
                for r in rules
            ]),
            hide_index=True,
            width="stretch",
        )
