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

from frontend.state import get_client  # noqa: E402

st.set_page_config(page_title="ShopMind AI", page_icon="🛍️", layout="wide")

# keep the page sharp while it works, instead of fading it
st.html('<style>[data-stale="true"] {opacity: 1 !important;}</style>')


def log_out() -> None:
    for key in ("token", "full_name", "is_admin", "chat_session_id", "chat_messages", "chat_sessions",
                "sidebar_error", "waiting"):
        st.session_state.pop(key, None)
    if client := st.session_state.get("_client"):
        client.token = None


if st.session_state.get("token"):          # shown on every page, not only the chat
    client = get_client()
    client.token = st.session_state["token"]
    if st.session_state.get("is_admin") is None:
        st.session_state["is_admin"] = client.is_admin()
        if st.session_state["is_admin"] is None:
            st.sidebar.warning("Could not check admin access yet. Click any button to retry.")
    if welcome := st.session_state.pop("welcome", None):
        st.toast(welcome, icon="✅")
        st.sidebar.success(welcome)
    st.sidebar.caption(f"Logged in as {st.session_state.get('full_name') or 'your account'}")
    st.sidebar.button("Log out", on_click=log_out, use_container_width=True)

entries = [st.Page("pages/shopping_assistant.py", title="Shopping assistant", icon=":material/chat:", default=True)]
if st.session_state.get("token") and not st.session_state.get("is_admin"):
    entries.append(st.Page("pages/my_orders.py", title="My orders", icon=":material/local_shipping:"))
if st.session_state.get("is_admin"):       # hiding is convenience; the API enforces the rule
    entries.append(st.Page("pages/product_management.py", title="Product management", icon=":material/inventory_2:"))
    entries.append(st.Page("pages/orders.py", title="All orders", icon=":material/receipt_long:"))
    entries.append(st.Page("pages/ai_settings.py", title="AI settings", icon=":material/tune:"))
st.navigation(entries).run()
