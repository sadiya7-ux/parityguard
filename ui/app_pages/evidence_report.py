import streamlit as st

from ui.components.evidence_report import render
from ui.data_loader import load_diffs, load_runs

render(st.session_state["selected_module"], load_runs(), load_diffs())
