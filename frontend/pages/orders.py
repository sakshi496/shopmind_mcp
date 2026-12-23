import streamlit as st

from frontend.api_client import ApiError
from frontend.state import get_client

st.title("Orders")
client = get_client()
ACTIONS = {"pending": ["approve", "reject"], "approved": ["deliver"]}

if done := st.session_state.pop("order_done", None):
    st.success(done)

try:
    orders = client.orders()
    for o in orders:
        with st.container(border=True):
            st.text(f"{o['status'].upper()} | ₹{o['total']:g} | {o['items']}\n{o['name']}, {o['phone']}, {o['address']}")
            for action in ACTIONS.get(o["status"], []):
                if st.button(action.capitalize(), key=f"{action}_{o['id']}"):
                    with st.spinner("Please wait, updating the order…"):
                        client.order_action(o["id"], action)
                    st.session_state["order_done"] = f"Order updated: {action} done."
                    st.rerun()
    if not orders:
        st.info("No orders yet.")
except ApiError as exc:
    st.error(exc.message)
