"""
frontend/state.py  --  ShopMind AI (Phase 8)

Per-visitor state: the API client and the anonymous guest id.

  guest id    random, kept in the page address (?g=...) so a reload keeps the
              conversation list. Customers never log in.
"""

import re
import secrets

import streamlit as st

from frontend.api_client import ApiClient

GUEST_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def make_client() -> ApiClient:
    """One place that builds the client. Tests replace this function."""
    return ApiClient()


def get_client() -> ApiClient:
    client = st.session_state.get("_client")
    if client is None:
        client = make_client()
        st.session_state["_client"] = client
    return client


def guest_id() -> str:
    current = st.query_params.get("g")
    if not current or not GUEST_RE.match(current):
        current = secrets.token_urlsafe(24)           # 32 URL-safe characters
        st.query_params["g"] = current
    return current

