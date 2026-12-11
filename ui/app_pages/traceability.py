import streamlit as st

from ui.components.traceability import render
from ui.data_loader import load_diffs

render(st.session_state["selected_module"], load_diffs())
