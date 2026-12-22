"""
frontend/app.py  --  ShopMind AI (Phase 8)

Run from the project root:
    streamlit run frontend/app.py

Two pages: Shopping assistant (everyone: ask questions, or add, change and hide
products by chatting) and Product management (add, edit, delete and import products).
"""

import sys
from pathlib import Path

import streamlit as st

# `streamlit run frontend/app.py` only puts frontend/ on the path; the pages import `frontend.*`.
ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

st.set_page_config(page_title="ShopMind AI", page_icon="🛍️", layout="wide")

pages = st.navigation([
    st.Page("pages/shopping_assistant.py", title="Shopping assistant", icon=":material/chat:", default=True),
    st.Page("pages/product_management.py", title="Product management", icon=":material/inventory_2:"),
])
pages.run()
