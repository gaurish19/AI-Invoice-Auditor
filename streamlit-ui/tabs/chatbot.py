import uuid

import streamlit as st

from lib import api_client, db
from lib.nav import SELECTED_INVOICE_KEY
from lib.styles import page_header


def _rehydrate_history(thread_id: str) -> list[dict]:
    result = api_client.get_chat_history(thread_id)
    if not result.get("ok"):
        # Surface this instead of silently returning [] - an empty list here
        # looks identical to "no prior conversation" even when the real cause
        # is the agent being unreachable or /chat/{id}/history not deployed.
        st.warning(f"Couldn't restore previous conversation: {result.get('error')}")
        return []
    messages = []
    for turn in (result.get("conversation_history") or []):
        messages.append({"role": "user", "content": turn["question"]})
        messages.append({"role": "assistant", "content": turn["answer"], "meta": "restored from previous session"})
    return messages


def render() -> None:
    page_header("Invoice assistant", "Ask questions grounded in processed invoice documents")

    if "thread_id" in st.query_params:
        thread_id = st.query_params["thread_id"]
    else:
        thread_id = str(uuid.uuid4())
        st.query_params["thread_id"] = thread_id
    st.session_state["chat_thread_id"] = thread_id

    invoices = db.list_invoices()
    scope_options = {"All invoices": None}
    scope_options.update({
        f"{inv['invoice_number'] or inv['invoice_id'][:8]} — {inv['vendor_name'] or 'unknown vendor'}": inv["invoice_id"]
        for inv in invoices
    })

    default_scope_label = "All invoices"
    preselected = st.session_state.get(SELECTED_INVOICE_KEY)
    if preselected:
        for label, iid in scope_options.items():
            if iid == preselected:
                default_scope_label = label
                break

    with st.container(border=True):
        bar = st.columns([3, 1], vertical_alignment="bottom")
        scope_label = bar[0].selectbox(
            "Scope", list(scope_options.keys()),
            index=list(scope_options.keys()).index(default_scope_label),
            key="chatbot_scope_select",
        )
        if "chat_history" in st.session_state and st.session_state["chat_history"]:
            if bar[1].button("Clear conversation", use_container_width=True):
                st.session_state["chat_history"] = []
                new_thread_id = str(uuid.uuid4())
                st.session_state["chat_thread_id"] = new_thread_id
                st.query_params["thread_id"] = new_thread_id
                st.rerun()
    scoped_invoice_id = scope_options[scope_label]

    if "chat_history" not in st.session_state:
        with st.spinner("Restoring conversation…"):
            st.session_state["chat_history"] = _rehydrate_history(thread_id)

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("meta"):
                st.caption(msg["meta"])

    question = st.chat_input("Ask a question about invoices…")
    if question:
        st.session_state["chat_history"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                result = api_client.ask_question(question, invoice_id=scoped_invoice_id, thread_id=thread_id)

            if not result.get("ok"):
                answer = f"⚠️ Request failed: {result.get('error')}"
                meta = None
            elif result.get("answer") is None:
                answer = result.get("message") or "I couldn't produce a grounded answer for that question."
                meta = f"mode: {result.get('mode', 'unknown')}"
            else:
                answer = result["answer"]
                meta_parts = [f"mode: {result.get('mode', 'unknown')}"]
                if result.get("score") is not None:
                    meta_parts.append(f"confidence: {float(result['score']) * 100:.0f}%")
                meta = " · ".join(meta_parts)

            st.markdown(answer)
            if meta:
                st.caption(meta)

        st.session_state["chat_history"].append({"role": "assistant", "content": answer, "meta": meta})
