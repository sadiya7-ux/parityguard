from ui.data_loader import load_diffs, load_runs
from ui.components.overview import render

import streamlit as st

render(st.session_state["selected_module"], load_runs(), load_diffs())
