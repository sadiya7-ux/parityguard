import pandas as pd
import streamlit as st

from ui.review_store import load_decisions


def render(module: str) -> None:
    decisions = [d for d in load_decisions() if d.get("module") == module]
    if not decisions:
        st.info("No persisted reviewer decisions exist for this module yet. Go to **Diff Reviewer** to save Accept / Edit / Reject sign-offs.")
        return

    df = pd.DataFrame(decisions)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Decisions", len(df))
    c2.metric("Accepted", int((df["decision"] == "ACCEPT").sum()) if "decision" in df else 0)
    c3.metric("Edited", int((df["decision"] == "EDIT").sum()) if "decision" in df else 0)
    c4.metric("Rejected", int((df["decision"] == "REJECT").sum()) if "decision" in df else 0)

    st.dataframe(df, hide_index=True, height=380, width="stretch")
    st.download_button(
        "Export Decisions CSV",
        data=df.to_csv(index=False),
        file_name=f"{module}_review_decisions.csv",
        mime="text/csv",
    )
