"""
frontend/pages/shopping_assistant.py  --  ShopMind AI (Phase 8)

The customer chat. Users log in, and their conversations are saved to
their account.
"""

import os

import streamlit as st

from frontend import config
from frontend.api_client import ApiError
from frontend.components.ui import product_cards, show_error
from frontend.state import get_client, guest_id

client = get_client()
guest = guest_id()


def log_out() -> None:
    for key in ("token", "full_name", "is_admin", "chat_session_id", "chat_messages", "chat_sessions", "sidebar_error"):
        st.session_state.pop(key, None)
    client.token = None


def submit(action: str, data: dict) -> None:
    if not all(data.values()):
        st.error("Please fill in every field.")
        return
    try:
        with st.spinner("Please wait, this takes a few seconds. No need to click again."):
            reply = client.authenticate(action, data)
            # saved inside the spinner, so a second click cannot throw the login away
            if reply.get("access_token"):
                st.session_state["token"] = reply["access_token"]
                st.session_state["full_name"] = reply.get("full_name")
                st.session_state["welcome"] = ("Account created. You are logged in." if action == "signup"
                                               else "You are logged in.")
    except ApiError as exc:
        st.error(exc.message)
        return
    if not reply.get("access_token"):
        st.info("Account created. Confirm the email we sent you, then use the Log in tab.")
        return
    st.rerun()


if os.getenv("REQUIRE_LOGIN", "true").lower() != "false":
    client.token = st.session_state.get("token")       # the session, not the client, remembers the login
    if not client.token:
        st.title("Welcome to ShopMind")
        login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
        with login_tab, st.form("login"):
            email = st.text_input("Email", key="login_email")
            password = st.text_input("Password", type="password", key="login_password")
            if st.form_submit_button("Log in", type="primary"):
                submit("login", {"email": email.strip(), "password": password})
        with signup_tab, st.form("signup"):
            name = st.text_input("Full name", key="signup_name")
            new_email = st.text_input("Email", key="signup_email")
            new_password = st.text_input("Password (at least 6 characters)", type="password", key="signup_password")
            if st.form_submit_button("Sign up", type="primary"):
                submit("signup", {"full_name": name.strip(), "email": new_email.strip(), "password": new_password})
        st.stop()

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


def delete_session(session_id: str) -> None:
    try:
        client.delete_chat(guest, session_id)
    except ApiError as exc:
        st.session_state["sidebar_error"] = exc.message
        return
    if st.session_state["chat_session_id"] == session_id:
        start_new_chat()
    refresh_sessions()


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
    # hide the popover's arrow so only the three dots show
    st.html('<style>[data-testid="stSidebar"] [data-testid="stPopover"] button '
            '[data-testid="stIconMaterial"] {display: none;}</style>')
    for item in sessions:
        is_current = item["id"] == st.session_state["chat_session_id"]
        title_col, menu_col = st.columns([5, 1], vertical_alignment="center")
        title_col.button(item["title"], key=f"session_{item['id']}", on_click=open_session, args=(item["id"],),
                         use_container_width=True, type="secondary", disabled=is_current)
        with menu_col.popover("⋮"):
            st.button("Delete", key=f"delete_{item['id']}", icon=":material/delete:",
                      on_click=delete_session, args=(item["id"],))

# -------------------------------------------------------------------------- page
st.title("Shopping assistant")
st.caption("Ask about products, prices and stock, or about delivery, returns, warranty and payments. Admins can also add, change or hide a product by asking.")

messages = st.session_state["chat_messages"]
for message in messages:
    render_message(message)

def answer_proposal(action_id: str, decision: str) -> None:
    st.session_state["deciding"] = (action_id, decision)


if deciding := st.session_state.pop("deciding", None):
    confirming = deciding[1] == "confirm"
    with st.spinner("Please wait, your request is getting confirmed…" if confirming else "Discarding…"):
        try:
            text = client.decide(guest, *deciding)
        except ApiError as exc:
            text = exc.message
    st.session_state.pop("waiting", None)
    reply_message = {"role": "assistant", "content": text}
    messages.append(reply_message)
    render_message(reply_message)
    st.toast(text)

session_id = st.session_state["chat_session_id"]
if session_id:
    saved = st.session_state.get("waiting")
    if not saved or saved[0] != session_id:     # ask the server only when something may have changed
        try:
            saved = st.session_state["waiting"] = (session_id, client.approvals(guest, session_id))
        except ApiError as exc:
            saved = (session_id, [])
            show_error(exc)
    for item in saved[1]:
        with st.container(border=True):
            st.text(item["summary"])
            yes, no = st.columns(2)
            yes.button("Confirm", key=f"yes_{item['id']}", type="primary", on_click=answer_proposal,
                       args=(item["id"], "confirm"))
            no.button("Discard", key=f"no_{item['id']}", on_click=answer_proposal, args=(item["id"], "discard"))

pending = st.session_state.pop("pending_question", None)

if not messages:
    st.write("Try one of these:")
    columns = st.columns(2)
    for number, question in enumerate(config.STARTER_QUESTIONS[:None if st.session_state.get("is_admin") else 2]):
        if columns[number % 2].button(question, key=f"starter_{number}", use_container_width=True):
            st.session_state["pending_question"] = question
            st.rerun()

prompt = st.chat_input("Ask about a product or policy, or ask me to change a product", max_chars=2000) or pending

if prompt:
    user_message = {"role": "user", "content": prompt, "products": [], "changes": []}
    messages.append(user_message)
    render_message(user_message)
    with st.chat_message("assistant"):
        with st.spinner("Please wait, I am working on your message…"):
            try:
                reply = client.chat(prompt, guest, st.session_state["chat_session_id"])
            except ApiError as exc:
                reply = None
                error = exc
    if reply is None:
        if error.status_code == 401:                 # the login expired
            log_out()
            st.rerun()
        messages.append({"role": "error", "content": error.message})
        if error.status_code == 404:                 # the conversation no longer exists
            st.session_state["chat_session_id"] = None
    else:
        st.session_state["chat_session_id"] = reply["session_id"]
        messages.append({"role": "assistant", "content": reply["answer"], "products": reply["products"],
                         "changes": reply.get("changes") or []})
        st.session_state.pop("waiting", None)
        refresh_sessions()
    st.rerun()
