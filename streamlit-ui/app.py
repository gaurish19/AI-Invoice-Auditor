import streamlit as st

from lib import api_client
from lib.styles import inject_global_css

st.set_page_config(
    page_title="Invoice Auditor",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_global_css()

# ── Sidebar navigation ──────────────────────────────────────────────
_agent_healthy = api_client.check_health()

with st.sidebar:
    st.markdown("## 🧾 Invoice Auditor")
    if _agent_healthy:
        st.success("Agent online", icon="✅")
    else:
        st.error("Agent unreachable", icon="🔴")

    st.divider()

    page = st.radio(
        "Navigate",
        ["📊 Dashboard", "📄 Invoices", "🔍 Review", "🗂️ Audit Trail", "💬 Chat"],
        label_visibility="collapsed",
    )

    st.divider()
    st.caption("AI Invoice Auditor · v2.0")

# ── Page routing ─────────────────────────────────────────────────────
if page == "📊 Dashboard":
    from views import dashboard
    dashboard.render()
elif page == "📄 Invoices":
    from views import invoices
    invoices.render()
elif page == "🔍 Review":
    from views import review
    review.render()
elif page == "🗂️ Audit Trail":
    from views import audit_trail
    audit_trail.render()
elif page == "💬 Chat":
    from views import chatbot
    chatbot.render()
