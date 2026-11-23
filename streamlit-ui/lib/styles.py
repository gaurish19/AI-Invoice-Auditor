"""Shared visual styling — global CSS injection and small HTML helpers.

Dark gray / black / white theme.
"""

import streamlit as st

# ── Status badge colour mapping ──────────────────────────────────────
_GREEN_KW = ("approve", "approved", "ok", "clean", "pass")
_RED_KW = ("reject", "fail", "error", "critical")
_AMBER_KW = ("review", "flag", "pending", "manual", "warn", "medium")

_PALETTE = {
    "green": ("#22c55e", "#052e16"),
    "red": ("#ef4444", "#350a0a"),
    "amber": ("#f59e0b", "#2a1f04"),
    "gray": ("#9ca3af", "#1f2937"),
    "blue": ("#60a5fa", "#0c1a2e"),
}


def _classify(value: str | None) -> str:
    if not value:
        return "gray"
    v = str(value).lower()
    if any(k in v for k in _RED_KW):
        return "red"
    if any(k in v for k in _AMBER_KW):
        return "amber"
    if any(k in v for k in _GREEN_KW):
        return "green"
    return "blue"


def badge_html(value: str | None, label: str | None = None) -> str:
    """HTML pill badge, colour-coded by keyword classification."""
    display = label if label is not None else (value or "unknown")
    color, bg = _PALETTE[_classify(value)]
    return (
        f'<span style="background:{bg};color:{color};padding:4px 12px;'
        f'border-radius:999px;font-size:.8rem;font-weight:600;'
        f'white-space:nowrap;display:inline-block;border:1px solid {color}33;">{display}</span>'
    )


def render_badge(value: str | None, label: str | None = None) -> None:
    st.markdown(badge_html(value, label), unsafe_allow_html=True)


def inject_global_css() -> None:
    st.markdown(
        """
        <style>
        /* ── Base ─────────────────────────────────────── */
        #MainMenu, footer, header { visibility: hidden; }

        .stApp {
            background: #0f0f0f;
            color: #e5e5e5;
        }

        .block-container {
            max-width: 1280px;
            padding: 1.5rem 2rem 4rem 2rem;
        }

        /* ── Typography ───────────────────────────────── */
        h1, h2, h3, h4, h5, h6 { color: #ffffff !important; }
        p, span, label, .stMarkdown { color: #d1d5db; }

        /* ── Sidebar ──────────────────────────────────── */
        section[data-testid="stSidebar"] {
            background: #111111;
            border-right: 1px solid #2a2a2a;
        }
        section[data-testid="stSidebar"] .stMarkdown,
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] label {
            color: #d1d5db;
        }
        section[data-testid="stSidebar"] .stRadio label span {
            color: #e5e5e5 !important;
        }

        /* ── Cards ────────────────────────────────────── */
        .metric-card {
            background: #1a1a1a;
            border: 1px solid #2a2a2a;
            border-radius: 10px;
            padding: 1.1rem 1.2rem;
        }
        .metric-card .label { color: #9ca3af; font-size: .82rem; margin-bottom: .3rem; }
        .metric-card .value { font-size: 1.6rem; font-weight: 700; color: #ffffff; }
        .metric-card .sub   { font-size: .78rem; color: #6b7280; margin-top: .2rem; }

        .card {
            background: #1a1a1a;
            border: 1px solid #2a2a2a;
            border-radius: 10px;
            padding: 1.1rem 1.2rem;
            margin-bottom: .9rem;
        }

        /* ── Metric widget ────────────────────────────── */
        [data-testid="stMetric"] {
            background: #1a1a1a;
            border: 1px solid #2a2a2a;
            border-radius: 10px;
            padding: .8rem 1rem;
        }
        [data-testid="stMetric"] label { color: #9ca3af !important; }
        [data-testid="stMetric"] [data-testid="stMetricValue"] { color: #ffffff !important; }

        /* ── Buttons ──────────────────────────────────── */
        .stButton > button, .stDownloadButton > button {
            border-radius: 8px;
            font-weight: 600;
            background: #1a1a1a;
            color: #e5e5e5;
            border: 1px solid #3a3a3a;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            background: #2a2a2a;
            border-color: #4a4a4a;
            color: #ffffff;
        }

        /* ── Inputs ───────────────────────────────────── */
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-testid="stSelectbox"] > div > div,
        [data-testid="stTextArea"] textarea {
            border-radius: 8px;
            background: #1a1a1a !important;
            color: #e5e5e5 !important;
            border-color: #3a3a3a !important;
        }

        /* ── Chat ─────────────────────────────────────── */
        [data-testid="stChatMessage"] {
            border: 1px solid #2a2a2a;
            border-radius: 10px;
            background: #1a1a1a;
            margin: .4rem 0;
        }
        [data-testid="stChatInput"] textarea {
            background: #1a1a1a !important;
            color: #e5e5e5 !important;
            border-color: #3a3a3a !important;
            border-radius: 10px;
        }

        /* ── DataFrames ───────────────────────────────── */
        [data-testid="stDataFrame"] {
            border: 1px solid #2a2a2a;
            border-radius: 8px;
            overflow: hidden;
        }

        /* ── Expanders ────────────────────────────────── */
        [data-testid="stExpander"] {
            border: 1px solid #2a2a2a;
            border-radius: 8px;
            background: #1a1a1a;
        }
        [data-testid="stExpander"] summary span { color: #d1d5db !important; }

        /* ── Tabs (audit trail radio) ─────────────────── */
        .stRadio > div { gap: 0.5rem; }
        .stRadio > div label {
            background: #1a1a1a;
            border: 1px solid #2a2a2a;
            border-radius: 8px;
            padding: 0.4rem 0.8rem;
        }

        /* ── Alerts / info / success / warning / error ── */
        [data-testid="stAlert"] {
            background: #1a1a1a;
            border: 1px solid #2a2a2a;
            border-radius: 8px;
        }

        /* ── Dividers ─────────────────────────────────── */
        hr { border-color: #2a2a2a !important; }

        /* ── Captions ─────────────────────────────────── */
        .stCaption, small { color: #6b7280 !important; }

        /* ── Responsive ───────────────────────────────── */
        @media (max-width: 768px) {
            .block-container { padding: .75rem 1rem 3rem 1rem; }
        }

        [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
        [data-testid="stHorizontalBlock"] [data-testid="column"] {
            flex: 1 1 220px !important;
            width: auto !important;
            min-width: 200px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def metric_card(label: str, value: str, sub: str = "") -> str:
    """HTML metric card for KPI display."""
    return (
        f'<div class="metric-card">'
        f'<div class="label">{label}</div>'
        f'<div class="value">{value}</div>'
        f'<div class="sub">{sub}</div>'
        f'</div>'
    )
