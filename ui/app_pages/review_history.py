import streamlit as st

from ui.components.review_history import render

render(st.session_state["selected_module"])
