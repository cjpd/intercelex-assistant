"""Streamlit chat UI for the Intercelex assistant.

Run: streamlit run ui.py
"""
import streamlit as st
from agent import chat

st.set_page_config(page_title="Intercelex Assistant", page_icon="🌿", layout="centered")
st.title("🌿 Intercelex Assistant")
st.caption("Ask about products, send reminders, or request a report.")

# Persistent conversation history across reruns
if "messages" not in st.session_state:
    st.session_state.messages = []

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
user_input = st.chat_input("Type your message…")
if user_input:
    # Show user message immediately
    with st.chat_message("user"):
        st.markdown(user_input)
    st.session_state.messages.append({"role": "user", "content": user_input})

    # Run agent
    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            reply, updated_history = chat(st.session_state.messages)
        st.markdown(reply)

    st.session_state.messages = updated_history
