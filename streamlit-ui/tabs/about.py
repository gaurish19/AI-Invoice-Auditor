"""About page: what the project does and how the pipeline is structured."""

import streamlit as st

from lib.styles import page_header

PIPELINE = [
    ("01", "Ingest", "Watches data/incoming", "#4318FF"),
    ("02", "Extract", "OCR and field extraction", "#0075FF"),
    ("03", "Translate", "Normalises text, scores confidence", "#05CD99"),
    ("04", "Validate", "Checks required fields and rules", "#FFB547"),
    ("05", "Recommend", "Approve, review or reject", "#01B574"),
    ("06", "Review", "Human correction and revalidation", "#EE5D50"),
    ("07", "Audit", "Every step is logged", "#7551FF"),
]

FACTS = [
    ("Purpose", "Turns incoming vendor invoices into validated, audited records with a clear recommendation."),
    ("How it works", "Files are picked up automatically, processed by the agent, and archived to data/processed once handled."),
    ("Components", "FastAPI agent · PostgreSQL store · Streamlit dashboard · Chatbot over invoices · RAG evaluation with RAGAS."),
]


def render() -> None:
    page_header("About", "Overview of the project and its processing pipeline")

    steps = "".join(
        f'<div class="step" style="--c:{color};"><div class="n">STEP {n}</div><div class="t">{t}</div><div class="d">{d}</div></div>'
        for n, t, d, color in PIPELINE
    )
    facts = "".join(
        f'<div><div class="fact-title">{t}</div><div class="fact-body">{b}</div></div>' for t, b in FACTS
    )
    with st.container(border=True):
        st.markdown("**Processing pipeline**")
        st.markdown(f'<div class="pipeline">{steps}</div>', unsafe_allow_html=True)
    st.write("")
    with st.container(border=True):
        st.markdown("**About this project**")
        st.markdown(f'<div class="project-facts">{facts}</div>', unsafe_allow_html=True)
