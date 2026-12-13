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

from ui.config import LIVE_URL, REPO_URL, SUPPORTED_MODULES
from ui.data_loader import data_source_label, load_diffs, load_mutant_study, load_oracle_risk, load_runs
from ui.theme import inject_theme_css

inject_theme_css()
st.session_state.setdefault("selected_module", "CBACT04C")

with st.sidebar:
    st.markdown("### :material/verified_user: PARITYGUARD")
    st.caption("Verified AI COBOL-to-Python Modernization")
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

    mutants = load_mutant_study()
    oracle = load_oracle_risk()
    with st.container(border=True):
        if mutants:
            st.caption(f"Seeded faults: **{mutants.get('summary_text', 'n/a')}**")
        if oracle:
            st.caption(f"Oracle check (`-std=ibm`): **{oracle.get('agrees_std_ibm', '?')}/{oracle.get('total_cases', 10)} agree**")
        st.caption(f"[GitHub]({REPO_URL}) · [Live App]({LIVE_URL})")

pages = {
    "Verification": [
        st.Page(str(ROOT / "ui" / "app_pages" / "overview.py"), title="Overview", icon=":material/dashboard:",
                help="Module verification KPIs, 0-100% parity charts, and repair convergence."),
        st.Page(str(ROOT / "ui" / "app_pages" / "live_sandbox.py"), title="Live Sandbox", icon=":material/play_circle:",
                help="Run live edge-case inputs through Oracle vs Arm A / B / C translators."),
        st.Page(str(ROOT / "ui" / "app_pages" / "comparison.py"), title="A/B/C Comparison", icon=":material/compare_arrows:",
                help="Compare per-run parity, latency, tokens, cost, and audit logs."),
    ],
    "Code & Forensics": [
        st.Page(str(ROOT / "ui" / "app_pages" / "diff_reviewer.py"), title="Diff Reviewer", icon=":material/table_view:",
                help="Inspect real typed COBOL vs Python diffs and persist reviewer decisions."),
        st.Page(str(ROOT / "ui" / "app_pages" / "risk_analysis.py"), title="Risk, Mutants & Oracle", icon=":material/priority_high:",
                help="Review mismatch risks, 20 seeded-fault mutants, and z/OS vs GnuCOBOL checks."),
        st.Page(str(ROOT / "ui" / "app_pages" / "traceability.py"), title="Traceability", icon=":material/account_tree:",
                help="Trace COBOL lines -> cited rules -> test cases -> diffs -> decisions."),
        st.Page(str(ROOT / "ui" / "app_pages" / "module_explorer.py"), title="Module Explorer", icon=":material/folder_open:",
                help="Compare COBOL vs Python code, I/O contracts, rules, and 500 PIC inputs."),
    ],
    "Governance": [
        st.Page(str(ROOT / "ui" / "app_pages" / "evidence_report.py"), title="Evidence Reports", icon=":material/description:",
                help="Preview and export signed/watermarked 1-page ReportLab PDF evidence reports."),
        st.Page(str(ROOT / "ui" / "app_pages" / "review_history.py"), title="Review History", icon=":material/history:",
                help="Audit persisted human reviewer decisions and export CSV."),
    ],
}

page = st.navigation(pages, position="sidebar")
st.title(page.title, icon=page.icon)
page.run()
