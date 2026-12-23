import streamlit as st

from frontend.api_client import ApiError
from frontend.state import get_client

st.title("My orders")
try:
    with st.spinner("Loading your orders…"):
        orders = get_client().my_orders()
    for o in orders:
        with st.container(border=True):
            st.text(f"{o['status'].upper()} | ₹{o['total']:g} | {o['items']}\n{o['name']}, {o['phone']}, {o['address']}")
    if not orders:
        st.info("No orders yet. Ask the shopping assistant to place one.")
    else:
        st.caption("To cancel a pending or approved order, ask in the chat.")
except ApiError as exc:
    st.error(exc.message)
