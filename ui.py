"""Streamlit chat UI for the Intercelex assistant.

Run: streamlit run ui.py
"""
import os

import streamlit as st

st.set_page_config(page_title="Intercelex Assistant", page_icon="🌿", layout="centered")


def _secrets_to_env() -> None:
    """Copy top-level Streamlit secrets into environment variables for config.py.

    Streamlit Cloud usually does this itself; doing it here makes sure, and
    lets a local .streamlit/secrets.toml work too. Existing variables win.
    """
    try:
        items = dict(st.secrets)
    except Exception:  # no secrets file: local run with .env
        return
    for key, value in items.items():
        if isinstance(value, (str, int, float)) and not isinstance(value, bool):
            os.environ.setdefault(key.upper(), str(value))


_secrets_to_env()

# Import after the secrets are in the environment: config reads them at import.
import anthropic  # noqa: E402

from agent import chat  # noqa: E402
from config import settings  # noqa: E402
from knowledge.bootstrap import ensure_index  # noqa: E402


@st.cache_resource(
    ttl=settings.index_refresh_hours * 3600,
    show_spinner="Loading company documents. The first load can take a minute or two…",
)
def _prepare_index() -> str:
    # Shared by all visitors; runs again after the TTL so Drive changes come in.
    return ensure_index()


st.title("🌿 Intercelex Assistant")
st.caption("Ask about products, prices, programs and safety sheets, in English or Spanish."
           + (" I can also email reminders and reports." if settings.email_enabled else ""))

if not settings.anthropic_api_key:
    st.error("The assistant isn't configured yet: ANTHROPIC_API_KEY is missing.")
    st.stop()

try:
    if _prepare_index() == "stale":
        _prepare_index.clear()  # refresh failed: try again on the next visit, not in 24 h
except Exception as e:
    st.error(f"Couldn't load the company documents. {e}")
    st.stop()

# Persistent conversation history across reruns
if "messages" not in st.session_state:
    st.session_state.messages = []

if st.session_state.messages and st.button("New chat"):
    st.session_state.messages = []
    st.rerun()

# Render history
for msg in st.session_state.messages:
    role = msg["role"]
    content = msg["content"]
    if isinstance(content, str):
        with st.chat_message(role):
            st.markdown(content)
    elif isinstance(content, list):
        # Show only text blocks; tool calls are invisible to the user
        text_parts = [b.text for b in content if hasattr(b, "text")]
        if text_parts and role == "assistant":
            with st.chat_message("assistant"):
                st.markdown("".join(text_parts))

# Input
user_input = st.chat_input("Type your question…")
if user_input:
    with st.chat_message("user"):
        st.markdown(user_input)
    history = st.session_state.messages + [{"role": "user", "content": user_input}]

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking…"):
                reply, updated_history = chat(history)
        except anthropic.APIError as e:
            # Keep the history unchanged so the question can simply be asked again.
            st.error(f"The assistant couldn't answer right now ({type(e).__name__}). Please try again.")
            st.stop()
        st.markdown(reply or "_No answer. Please try asking again._")

    st.session_state.messages = updated_history
