from pathlib import Path

import pandas as pd
import streamlit as st

from cobol.schemas import SUPPORTED_MODULES, get_module_spec
from ui.config import COBOL_DIR
from ui.data_loader import load_inputs

module = st.session_state["selected_module"]
spec = get_module_spec(module)
st.write(spec["description"])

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
    st.dataframe(pd.DataFrame(contract), hide_index=True, alt="Module input and output field contract")

with c2:
    st.subheader("Artifacts")
    cbl = COBOL_DIR / f"{module}.cbl"
    st.write({"COBOL source": str(cbl.relative_to(COBOL_DIR.parents[0])) if cbl.exists() else "Missing",
              "Reference translator": "Available" if (COBOL_DIR / "reference" / f"{module.lower()}_ref.py").exists() else "Missing",
              "Generated input file": "Available" if load_inputs(module) else "Missing",
              "Copybooks": len(spec["copybooks"])})
    if cbl.exists():
        st.caption(f"Source: {cbl.relative_to(COBOL_DIR.parents[0])}")

inputs = load_inputs(module)
if inputs:
    st.subheader("Generated test records")
    st.dataframe(pd.DataFrame(inputs), height=320, alt="Generated repair and held-out test input records")
else:
    st.warning("No generated test input file is available.")
