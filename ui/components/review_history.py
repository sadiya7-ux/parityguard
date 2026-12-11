import pandas as pd
import streamlit as st

from ui.review_store import load_decisions


def render(module: str) -> None:
    decisions = [d for d in load_decisions() if d.get("module") == module]
    if not decisions:
        st.info("No persisted reviewer decisions exist for this module.")
        return
    df = pd.DataFrame(decisions)
    st.dataframe(df, hide_index=True, height=400, alt="Persisted reviewer decision history")
