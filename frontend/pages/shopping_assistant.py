"""
frontend/pages/shopping_assistant.py  --  ShopMind AI (Phase 8)

The customer chat. Customers do not log in: a random guest id in the page
address keeps their conversations.
"""

import streamlit as st

from frontend import config
from frontend.api_client import ApiError
from frontend.components.ui import product_cards, show_error
from frontend.state import get_client, guest_id

client = get_client()
guest = guest_id()

st.session_state.setdefault("chat_session_id", None)
st.session_state.setdefault("chat_messages", [])      # {"role", "content", "products", "changes"}
st.session_state.setdefault("chat_sessions", None)    # None = not loaded yet


# ----------------------------------------------------------------------- helpers
def refresh_sessions() -> None:
    try:
        st.session_state["chat_sessions"] = client.chat_sessions(guest)
    except ApiError as exc:
        st.session_state["chat_sessions"] = []
        st.session_state["sidebar_error"] = exc.message
    else:
        st.session_state.pop("sidebar_error", None)


def start_new_chat() -> None:
    st.session_state["chat_session_id"] = None
    st.session_state["chat_messages"] = []


def open_session(session_id: str) -> None:
    try:
        rows = client.chat_messages(guest, session_id)
    except ApiError as exc:
        st.session_state["sidebar_error"] = exc.message
        return
    st.session_state["chat_session_id"] = session_id
    st.session_state["chat_messages"] = [
        {"role": m["role"], "content": m["content"], "products": [], "changes": []}
        for m in rows
    ]


def render_message(message: dict) -> None:
    role = "assistant" if message["role"] == "error" else message["role"]
    with st.chat_message(role):
        if message["role"] == "error":
            st.error(message["content"])
            return
        st.markdown(message["content"])
        for change in message.get("changes") or []:
            st.caption(f":material/check_circle: {change}")
        product_cards(message.get("products") or [])


# ----------------------------------------------------------------------- sidebar
if st.session_state["chat_sessions"] is None:
    refresh_sessions()

with st.sidebar:
    st.button("New conversation", on_click=start_new_chat, use_container_width=True, type="primary")
    if st.session_state.get("sidebar_error"):
        st.warning(st.session_state["sidebar_error"])
    sessions = st.session_state["chat_sessions"] or []
    if sessions:
        st.caption("Earlier conversations")
    for item in sessions:
        is_current = item["id"] == st.session_state["chat_session_id"]
        st.button(item["title"], key=f"session_{item['id']}", on_click=open_session, args=(item["id"],),
                  use_container_width=True, type="secondary", disabled=is_current)

# -------------------------------------------------------------------------- page
st.title("Shopping assistant")
st.caption("Ask about products, prices and stock, or about delivery, returns, warranty and payments. You can also add, change or hide a product just by asking.")

messages = st.session_state["chat_messages"]
for message in messages:
    render_message(message)

pending = st.session_state.pop("pending_question", None)

if not messages:
    st.write("Try one of these:")
    columns = st.columns(2)
    for number, question in enumerate(config.STARTER_QUESTIONS):
        if columns[number % 2].button(question, key=f"starter_{number}", use_container_width=True):
            st.session_state["pending_question"] = question
            st.rerun()

prompt = st.chat_input("Ask about a product or policy, or ask me to change a product", max_chars=2000) or pending

if prompt:
    user_message = {"role": "user", "content": prompt, "products": [], "changes": []}
    messages.append(user_message)
    render_message(user_message)
    with st.chat_message("assistant"):
        with st.spinner("Checking the store…"):
            try:
                reply = client.chat(prompt, guest, st.session_state["chat_session_id"])
            except ApiError as exc:
                reply = None
                error = exc
    if reply is None:
        messages.append({"role": "error", "content": error.message})
        if error.status_code == 404:                 # the conversation no longer exists
            st.session_state["chat_session_id"] = None
    else:
        st.session_state["chat_session_id"] = reply["session_id"]
        messages.append({"role": "assistant", "content": reply["answer"], "products": reply["products"],
                         "changes": reply.get("changes") or []})
        refresh_sessions()
    st.rerun()
