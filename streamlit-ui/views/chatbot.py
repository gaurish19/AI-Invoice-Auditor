"""Chat — ask questions about invoices (RAG + structured queries)."""

import uuid

import streamlit as st

from lib import api_client, db


def render() -> None:
    st.header("💬 Invoice Assistant")
    st.caption("Ask about totals, dates, statuses, or anything else about your invoices.")

    # ── Thread management ────────────────────────────────────────────
    if "thread_id" in st.query_params:
        thread_id = st.query_params["thread_id"]
    else:
        thread_id = str(uuid.uuid4())
        st.query_params["thread_id"] = thread_id
    st.session_state["chat_thread_id"] = thread_id

    # ── Scope selector ───────────────────────────────────────────────
    invoices = db.list_invoices()
    scope_options = {"All invoices": None}
    scope_options.update({
        f"{inv['invoice_number'] or inv['invoice_id'][:8]} — {inv['vendor_name'] or 'unknown'}": inv["invoice_id"]
        for inv in invoices
    })

    preselected = st.session_state.get("selected_invoice_id")
    default_label = "All invoices"
    if preselected:
        for label, iid in scope_options.items():
            if iid == preselected:
                default_label = label
                break

    scope_label = st.selectbox(
        "Scope", list(scope_options.keys()),
        index=list(scope_options.keys()).index(default_label),
        key="chat_scope",
    )
    scoped_id = scope_options[scope_label]

    # ── Restore / display history ────────────────────────────────────
    if "chat_history" not in st.session_state:
        with st.spinner("Restoring conversation…"):
            st.session_state["chat_history"] = _rehydrate(thread_id)

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("meta"):
                st.caption(msg["meta"])

    # ── Chat input ───────────────────────────────────────────────────
    question = st.chat_input("Ask a question…")
    if question:
        st.session_state["chat_history"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                result = api_client.ask_question(question, invoice_id=scoped_id, thread_id=thread_id)

            if not result.get("ok"):
                answer = f"⚠️ Request failed: {result.get('error')}"
                meta = None
            elif result.get("answer") is None:
                answer = result.get("message") or "I couldn't produce a grounded answer."
                meta = f"mode: {result.get('mode', 'unknown')}"
            else:
                answer = result["answer"]
                parts = [f"mode: {result.get('mode', 'unknown')}"]
                if result.get("score") is not None:
                    parts.append(f"confidence: {float(result['score'])*100:.0f}%")
                meta = " · ".join(parts)

            st.markdown(answer)
            if meta:
                st.caption(meta)

        st.session_state["chat_history"].append({"role": "assistant", "content": answer, "meta": meta})

    # ── Clear button ─────────────────────────────────────────────────
    if st.session_state.get("chat_history") and st.button("🗑️ Clear conversation"):
        st.session_state["chat_history"] = []
        new_id = str(uuid.uuid4())
        st.session_state["chat_thread_id"] = new_id
        st.query_params["thread_id"] = new_id
        st.rerun()


def _rehydrate(thread_id: str) -> list[dict]:
    result = api_client.get_chat_history(thread_id)
    if not result.get("ok"):
        return []
    messages = []
    for turn in (result.get("conversation_history") or []):
        messages.append({"role": "user", "content": turn["question"]})
        messages.append({"role": "assistant", "content": turn["answer"], "meta": "restored"})
    return messages
