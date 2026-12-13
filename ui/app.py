from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

st.set_page_config(
    page_title="ParityGuard — COBOL to Python Verification",
    page_icon=":material/verified:",
    layout="wide",
)

from ui.config import SUPPORTED_MODULES
from ui.data_loader import data_source_label, load_diffs, load_runs

st.session_state.setdefault("selected_module", "CBACT04C")

with st.sidebar:
    st.markdown("### PARITYGUARD")
    st.caption("COBOL to Python verification")
    module = st.selectbox(
        "Selected module",
        SUPPORTED_MODULES,
        key="selected_module",
    )
    runs = load_runs()
    diffs = load_diffs()
    source = data_source_label(runs, diffs)
    if source.startswith("SAMPLE"):
        st.warning(source)
    elif source.startswith("REAL"):
        st.success(source)
    else:
        st.info(source)

pages = [
    st.Page(str(ROOT / "ui" / "app_pages" / "overview.py"), title="Overview", icon=":material/dashboard:",
            help="Current module metrics, run status, and verification summary."),
    st.Page(str(ROOT / "ui" / "app_pages" / "module_explorer.py"), title="Module Explorer", icon=":material/folder_open:",
            help="Inspect module inputs, fields, source artifacts, and data availability."),
    st.Page(str(ROOT / "ui" / "app_pages" / "diff_reviewer.py"), title="Diff Reviewer", icon=":material/table_view:",
            help="Search field diffs and save Accept, Edit, or Reject decisions."),
    st.Page(str(ROOT / "ui" / "app_pages" / "risk_analysis.py"), title="Risk Analysis", icon=":material/priority_high:",
            help="Review evidence-backed mismatch categories and severity."),
    st.Page(str(ROOT / "ui" / "app_pages" / "comparison.py"), title="A/B/C Comparison", icon=":material/compare_arrows:",
            help="Compare parity, cost, tokens, repairs, and execution measurements."),
    st.Page(str(ROOT / "ui" / "app_pages" / "traceability.py"), title="Traceability", icon=":material/account_tree:",
            help="Trace source lines through tests, diffs, and reviewer decisions."),
    st.Page(str(ROOT / "ui" / "app_pages" / "evidence_report.py"), title="Evidence Reports", icon=":material/description:",
            help="Generate and download a one-page verification report."),
    st.Page(str(ROOT / "ui" / "app_pages" / "review_history.py"), title="Review History", icon=":material/history:",
            help="Inspect persisted reviewer decisions."),
]
page = st.navigation(pages, position="sidebar")
st.title(page.title, icon=page.icon)
page.run()
