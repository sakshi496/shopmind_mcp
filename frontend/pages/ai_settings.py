import streamlit as st

from frontend.api_client import ApiError
from frontend.state import get_client

NAMES = {"gemini": "Gemini API", "selfhosted": "Free Self-Hosted LLM"}

st.title("AI settings")
client = get_client()
try:
    saved = client.llm_settings()
    st.info(f"Active now: {NAMES[saved['provider']]}")
    provider = st.radio("Provider", list(NAMES), format_func=NAMES.get, index=list(NAMES).index(saved["provider"]))
    url = st.text_input("Model address (self-hosted only)", saved["base_url"],
                        placeholder="https://something.trycloudflare.com")
    choice = {"provider": provider, "base_url": url}
    test_col, save_col = st.columns(2)
    if test_col.button("Test connection"):
        with st.spinner("Please wait, asking the model…"):
            result = client.test_llm(choice)
        (st.success if result["ok"] else st.error)(result["message"])
    if save_col.button("Activate", type="primary"):
        client.activate_llm(choice)
        st.success(f"{NAMES[provider]} is now active.")
except ApiError as exc:
    st.error(exc.message)
