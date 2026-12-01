import streamlit as st

from lib import api_client
from lib.nav import (
    PAGE_ABOUT,
    PAGE_AUDIT,
    PAGE_CHAT,
    PAGE_HOME,
    PAGE_INVOICES,
    PAGE_KEY,
    PAGE_RAG_EVAL,
    PAGE_REVIEW,
    PAGES,
)
from lib.styles import inject_global_css
from tabs import about, audit_trail, chatbot, home, invoices, rag_eval, review

st.set_page_config(
    page_title="Invoice Auditor",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="collapsed",
)

inject_global_css()

PAGE_RENDERERS = {
    PAGE_HOME: home.render,
    PAGE_INVOICES: invoices.render,
    PAGE_REVIEW: review.render,
    PAGE_AUDIT: audit_trail.render,
    PAGE_CHAT: chatbot.render,
    PAGE_RAG_EVAL: rag_eval.render,
    PAGE_ABOUT: about.render,
}

online = api_client.check_health()
dot = "#01B574" if online else "#EE5D50"
label = "Agent online" if online else "Agent unreachable"

st.markdown('<span class="nav-anchor"></span>', unsafe_allow_html=True)
page = st.radio("Navigation", PAGES, key=PAGE_KEY, horizontal=True, label_visibility="collapsed")

st.markdown(
    f'<div class="strip"><span class="crumb">Invoice Auditor / <b>{page.split(" ", 1)[1]}</b></span>'
    f'<span class="agent-status"><span class="dot" style="background:{dot};"></span>{label}</span></div>',
    unsafe_allow_html=True,
)

PAGE_RENDERERS[page]()
