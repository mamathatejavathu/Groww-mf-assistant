"""Streamlit entry point (Streamlit Cloud main file). Routes between the two apps:

  • Weekly Pulse   — Milestone 5: reviews → themes → weekly pulse → fee explainer → approval → MCP actions
  • FAQ Assistant  — Milestone 4: facts-only RAG assistant for HDFC MF schemes on Groww

Run: streamlit run streamlit_app.py
"""
import streamlit as st

st.set_page_config(page_title="Groww Review Pulse", page_icon="📈", layout="centered",
                   initial_sidebar_state="collapsed")

nav = st.navigation(
    [st.Page("app_pages/weekly_pulse.py", title="Weekly Pulse", icon="📈", default=True),
     st.Page("app_pages/faq_assistant.py", title="FAQ Assistant", icon="📘")],
    position="top",
)
nav.run()
