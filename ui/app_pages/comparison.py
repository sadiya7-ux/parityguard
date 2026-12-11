import streamlit as st

from ui.components.comparison import render
from ui.data_loader import load_runs

render(st.session_state["selected_module"], load_runs())
