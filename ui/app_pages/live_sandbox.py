import json
import pandas as pd
import streamlit as st

from cobol.schemas import get_module_spec
from ui.config import SUPPORTED_MODULES
from ui.data_loader import load_inputs, load_real_diffs, load_rules
from ui.live_sandbox import cobc_available, run_module_comparison

module = st.session_state["selected_module"]
spec = get_module_spec(module)
st.caption(f"Interactive testbed for `{module}` — compare the GnuCOBOL-verified baseline against actual Gemini-generated translators in real time.")

if not cobc_available():
    st.info("Cloud mode (`cobc` binary absent): Oracle outputs use the verified GnuCOBOL 3.2 baseline (`0/500` mismatches) plus recorded oracle results for the 500 generated records.")
else:
    st.success("GnuCOBOL 3.2 (`cobc`) detected locally: live COBOL compilation/execution is active.")

inputs_data = load_inputs(module)
real_diffs = load_real_diffs(module, include_initial=False, max_runs_per_arm=1)
oracle_by_id: dict[str, dict[str, str]] = {}
for row in real_diffs:
    if row.get("arm") == "C" and row.get("field") is not None:
        rid = str(row.get("id"))
        oracle_by_id.setdefault(rid, {})[str(row["field"])] = str(row.get("cobol", ""))

PRESETS: dict[str, dict[str, dict[str, str]]] = {
    "CBACT04C": {
        "Half-cent rounding trap (15.00 @ 6.00% → COBOL 0.07 vs HALF_UP 0.08)": {"TRAN-CAT-BAL": "15.00", "DIS-INT-RATE": "6.00"},
        "Signed negative zero trap (-0.01 @ 0.50% → COBOL 0.00 vs Py -0.00)": {"TRAN-CAT-BAL": "-0.01", "DIS-INT-RATE": "0.50"},
        "PIC S9(09)V99 overflow trap (740,740,734.33 @ 2000% → 234567890.55)": {"TRAN-CAT-BAL": "740740734.33", "DIS-INT-RATE": "2000.00"},
    },
    "CBTRN02C": {
        "Valid posting within credit limit": {
            "DALYTRAN-AMT": "125.50", "DALYTRAN-ORIG-TS": "2026-06-15-10.00.00.000000",
            "ACCT-CURR-BAL": "1000.00", "ACCT-CREDIT-LIMIT": "5000.00",
            "ACCT-CURR-CYC-CREDIT": "0.00", "ACCT-CURR-CYC-DEBIT": "0.00",
            "ACCT-EXPIRAION-DATE": "2028-12-31", "TRAN-CAT-BAL": "400.00",
            "CARD-EXISTS": "Y", "ACCT-EXISTS": "Y", "TCATBAL-EXISTS": "Y",
        },
        "Over-limit decline (fail reason 102)": {
            "DALYTRAN-AMT": "2500.00", "DALYTRAN-ORIG-TS": "2026-06-15-10.00.00.000000",
            "ACCT-CURR-BAL": "4500.00", "ACCT-CREDIT-LIMIT": "5000.00",
            "ACCT-CURR-CYC-CREDIT": "6000.00", "ACCT-CURR-CYC-DEBIT": "0.00",
            "ACCT-EXPIRAION-DATE": "2028-12-31", "TRAN-CAT-BAL": "1200.00",
            "CARD-EXISTS": "Y", "ACCT-EXISTS": "Y", "TCATBAL-EXISTS": "Y",
        },
    },
    "CBTRN03C": {
        "Two-card report accumulation + PIC +ZZZ,ZZZ,ZZZ.ZZ formatting": {
            "WS-START-DATE": "2026-01-01", "WS-END-DATE": "2026-12-31",
            "TRAN-AMT-1": "1250.75", "TRAN-PROC-TS-1": "2026-05-01-12.00.00.000000", "TRAN-CARD-NUM-1": "4000123456789001",
            "TRAN-AMT-2": "-250.25", "TRAN-PROC-TS-2": "2026-05-02-14.30.00.000000", "TRAN-CARD-NUM-2": "4000123456789002",
        },
    },
}

mode = st.radio(
    "Input source",
    ["Boundary Presets", "Generated Dataset Record (1–500)", "Custom Field Inputs"],
    horizontal=True,
)

chosen_fields: dict[str, str] = {}
recorded_cobol: dict[str, str] | None = None

if mode == "Boundary Presets":
    mod_presets = PRESETS.get(module, {})
    preset_name = st.selectbox("Choose a famous COBOL boundary scenario", list(mod_presets.keys()))
    chosen_fields = dict(mod_presets[preset_name])
elif mode == "Generated Dataset Record (1–500)":
    if not inputs_data:
        st.warning("No generated input records found.")
    else:
        split_choice = st.segmented_control("Dataset split", ["All", "repair", "heldout"], default="All")
        pool = [r for r in inputs_data if split_choice == "All" or r.get("split") == split_choice]
        idx_map = {f"ID {r['id']} ({r.get('split', '?')} · {r.get('category', '-')})": r for r in pool}
        sel = st.selectbox("Record", list(idx_map.keys()))
        rec = idx_map[sel]
        chosen_fields = {k: str(v) for k, v in rec.get("fields", {}).items()}
        recorded_cobol = oracle_by_id.get(str(rec["id"]))
else:
    defaults = next(iter(PRESETS.get(module, {}).values()), {})
    cols = st.columns(2)
    for idx, field in enumerate(spec["inputs"]):
        target_col = cols[idx % 2]
        val = target_col.text_input(
            f"{field.name} ({field.pic})",
            value=str(defaults.get(field.name, "0.00" if field.kind == "decimal" else "")),
            key=f"sandbox_inp_{module}_{field.name}",
        )
        chosen_fields[field.name] = val

if chosen_fields:
    with st.expander("Input payload JSON", expanded=False):
        st.json(chosen_fields)

    results = run_module_comparison(module, chosen_fields, recorded_cobol=recorded_cobol)
    st.subheader("Live Execution Comparison")

    cols = st.columns(len(results))
    for col, res in zip(cols, results):
        with col:
            with st.container(border=True):
                st.markdown(f"**{res['Runner']}**")
                if res["Match"] is True:
                    st.success("MATCHES ORACLE" if res["Arm"] != "Oracle" else "REFERENCE ORACLE")
                elif res["Match"] is False:
                    st.error("MISMATCH")
                else:
                    st.warning("PENDING LIVE RUN")
                if res["Outputs"]:
                    for k, v in res["Outputs"].items():
                        st.markdown(f"**`{k}`**  \n`{repr(v)}`")
                elif res["Error"]:
                    st.caption(res["Error"])
                st.caption(res["Notes"])

    rules = load_rules(module)
    if rules:
        with st.expander("Cited COBOL Business Rules Active for This Module", expanded=True):
            st.dataframe(
                pd.DataFrame([
                    {
                        "Rule ID": r.get("rule_id"),
                        "Lines": f"{r.get('line_start')}–{r.get('line_end')}",
                        "Paragraph": r.get("paragraph_or_section"),
                        "Description": r.get("description"),
                        "Risk Flags": ", ".join(r.get("risk_flags", [])),
                    }
                    for r in rules
                ]),
                hide_index=True,
                width="stretch",
            )
