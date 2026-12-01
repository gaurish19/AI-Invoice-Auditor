"""Shared visual system: global CSS, badges, KPI cards, hero banner and headers.

Layout and palette are inspired by the Horizon UI admin template: a soft blue-grey
canvas, white rounded cards with diffuse shadows, indigo/blue brand accents and
bright status colours. Every tab uses these helpers so the look stays consistent.
"""

import streamlit as st

# Agent output is free-form (e.g. "approve", "manual review", "flagged", "clean").
# Keyword matching keeps badges correct even when new variants appear.
_GREEN_KEYWORDS = ("approve", "approved", "ok", "clean", "pass")
_RED_KEYWORDS = ("reject", "fail", "error", "critical")
_AMBER_KEYWORDS = ("review", "flag", "pending", "manual", "warn", "medium")

BRAND = "#4318FF"
BLUE = "#0075FF"
TEAL = "#05CD99"
GREEN = "#01B574"
ORANGE = "#FFB547"
RED = "#EE5D50"
NAVY = "#1B2559"
MUTED = "#8F9BBA"
CANVAS = "#F4F7FE"

PRIMARY = BRAND

# (text colour, background colour) on a white surface.
_PALETTE = {
    "green": ("#01815A", "#E6FAF3"),
    "red": ("#C23A2E", "#FFEFEE"),
    "amber": ("#B76E00", "#FFF4DE"),
    "gray": ("#4A5578", "#EEF2FA"),
    "blue": ("#3311DB", "#EDEBFF"),
}


def _classify(value: str | None) -> str:
    if not value:
        return "gray"
    v = str(value).lower()
    if any(k in v for k in _RED_KEYWORDS):
        return "red"
    if any(k in v for k in _AMBER_KEYWORDS):
        return "amber"
    if any(k in v for k in _GREEN_KEYWORDS):
        return "green"
    return "blue"


def badge_html(value: str | None, label: str | None = None) -> str:
    """Return an HTML pill badge, colour-coded by keyword classification."""
    display = label if label is not None else (value or "unknown")
    color, bg = _PALETTE[_classify(value)]
    return (
        f'<span style="background:{bg};color:{color};padding:4px 12px;'
        f'border-radius:999px;font-size:0.78rem;font-weight:600;'
        f'white-space:nowrap;display:inline-block;">{display}</span>'
    )


def severity_badge_html(severity: str | None) -> str:
    return badge_html(severity, (severity or "unknown").upper())


def render_badge(value: str | None, label: str | None = None) -> None:
    st.markdown(badge_html(value, label), unsafe_allow_html=True)


def inject_global_css() -> None:
    st.markdown(
        """
        <style>
        html, body, [class*="css"] { font-family: "Plus Jakarta Sans", "Inter", "Segoe UI", system-ui, sans-serif; }
        .stApp { background: #F4F7FE; }
        #MainMenu, footer { visibility: hidden; }
        header[data-testid="stHeader"] { background: transparent; }
        [data-testid="stToolbar"], [data-testid="stDecoration"] { display: none; }
        [data-testid="stSidebar"], [data-testid="collapsedControl"] { display: none !important; }
        /* Style-only elements leave an empty row; hide their wrappers too. */
        div[data-testid="stElementContainer"]:has(> style),
        div.element-container:has(> div > style) { display: none !important; }

        .block-container { padding: 0.5rem 2.25rem 3rem 2.25rem; max-width: 100%; }
        [data-testid="stAppViewBlockContainer"] { max-width: 100% !important; }

        /* Top strip: breadcrumb on the left, agent status on the right */
        .strip {
            display: flex; justify-content: space-between; align-items: center; gap: 12px;
            padding: 6px 4px 0 4px; font-size: 0.85rem; color: #8F9BBA;
        }
        .strip .crumb b { color: #1B2559; font-weight: 700; }
        .agent-status {
            background: #ffffff; border-radius: 999px; padding: 6px 14px; color: #1B2559;
            font-weight: 600; box-shadow: 0 6px 16px rgba(112,144,176,0.14); white-space: nowrap;
        }
        .agent-status .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 7px; }

        /* Sticky navigation: the anchor marker is hidden, the radio that follows it is pinned.
           Only this radio is pinned, so radios deeper in a page stay where they are. */
        div[data-testid="stElementContainer"]:has(.nav-anchor),
        div.element-container:has(.nav-anchor) { display: none !important; }
        div[data-testid="stElementContainer"]:has(.nav-anchor) + div[data-testid="stElementContainer"],
        div.element-container:has(.nav-anchor) + div.element-container {
            position: sticky; top: 0; z-index: 1000; background: #F4F7FE; padding: 10px 0 14px 0; margin-top: 0 !important;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] {
            gap: 6px; flex-wrap: wrap; background: #ffffff; padding: 8px; border-radius: 18px;
            box-shadow: 14px 17px 40px 4px rgba(112,144,176,0.12);
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label {
            padding: 9px 16px; border-radius: 12px; margin: 0; cursor: pointer; background: transparent; border: none;
            transition: background 0.2s ease;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label:hover { background: #EEF2FA; }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {
            background: linear-gradient(90deg, #4318FF 0%, #0075FF 100%);
            box-shadow: 0 8px 18px rgba(67,24,255,0.28);
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label > div:first-child { display: none; }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label p { font-size: 0.92rem; font-weight: 600; color: #1B2559; }
        div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) p { color: #ffffff; }

        /* Page header */
        .page-header { margin: 4px 0 18px 0; }
        .page-header h2 { font-size: 1.7rem; font-weight: 800; color: #1B2559; margin: 0; letter-spacing: -0.01em; }
        .page-header p { color: #8F9BBA; margin: 4px 0 0 0; font-size: 0.95rem; }

        /* Hero banner (Home) */
        .hero {
            background: linear-gradient(115deg, #4318FF 0%, #0075FF 55%, #05CD99 130%);
            border-radius: 22px; padding: 26px 30px; color: #ffffff; position: relative; overflow: hidden;
            box-shadow: 0 20px 40px rgba(67,24,255,0.22); margin-bottom: 20px;
        }
        .hero::after {
            content: ""; position: absolute; right: -60px; top: -60px; width: 220px; height: 220px;
            border-radius: 50%; background: rgba(255,255,255,0.12);
        }
        .hero h1 { font-size: 1.6rem; font-weight: 800; margin: 0; color: #ffffff; }
        .hero p { margin: 6px 0 0 0; opacity: 0.92; font-size: 0.95rem; max-width: 640px; }
        .hero-chips { display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
        .hero-chip {
            background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.3);
            border-radius: 999px; padding: 5px 14px; font-size: 0.82rem; font-weight: 600;
        }

        /* Progress rows: mix bars and RAGAS scores */
        .prog-row { margin-bottom: 18px; }
        .prog-row:last-child { margin-bottom: 0; }
        .prog-head { display: flex; justify-content: space-between; font-size: 0.9rem; color: #1B2559; margin-bottom: 8px; font-weight: 500; }
        .prog-val { font-weight: 700; color: #1B2559; font-variant-numeric: tabular-nums; }
        .prog-track { height: 10px; background: #EEF2FA; border-radius: 999px; overflow: hidden; }
        .prog-fill { height: 100%; border-radius: 999px; }

        /* KPI cards */
        .kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 20px; }
        @media (max-width: 1200px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
        .kpi-card {
            background: #ffffff; border-radius: 20px; padding: 20px 22px; box-sizing: border-box;
            box-shadow: 14px 17px 40px 4px rgba(112,144,176,0.08);
            display: flex; align-items: center; gap: 16px; min-height: 112px;
        }
        .kpi-icon {
            width: 52px; height: 52px; border-radius: 16px; flex-shrink: 0;
            display: flex; align-items: center; justify-content: center; font-size: 1.4rem;
            background: var(--accent-soft, #EDEBFF);
        }
        .kpi-label { font-size: 0.85rem; color: #8F9BBA; font-weight: 600; }
        .kpi-value { font-size: 1.8rem; font-weight: 800; color: #1B2559; line-height: 1.15; }
        .kpi-sub { font-size: 0.8rem; color: #8F9BBA; margin-top: 2px; }

        /* Bordered containers act as white cards */
        div[data-testid="stVerticalBlockBorderWrapper"] > div > div > div[data-testid="stVerticalBlock"] { gap: 0.9rem; }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #ffffff; border: none !important; border-radius: 20px;
            box-shadow: 14px 17px 40px 4px rgba(112,144,176,0.08); padding: 4px 6px;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] h3, div[data-testid="stVerticalBlockBorderWrapper"] strong {
            color: #1B2559;
        }
        .card-title { font-size: 1.02rem; font-weight: 700; color: #1B2559; margin-bottom: 4px; }

        /* Tabs: underline style in brand colour */
        div[data-testid="stTabs"] [role="tablist"] { gap: 24px; border-bottom: 1px solid #E0E5F2; }
        div[data-testid="stTabs"] button[role="tab"] { font-weight: 600; font-size: 0.95rem; color: #8F9BBA; padding: 10px 0; }
        div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] { color: #4318FF; }
        div[data-testid="stTabs"] [role="tablist"] > div[data-baseweb="tab-highlight"] { background-color: #4318FF; }

        /* Form fields: visible outline so editable boxes read as inputs */
        div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="textarea"],
        div[data-baseweb="select"] > div {
            background: #ffffff !important; border: 1.5px solid #C9D3E6 !important; border-radius: 12px !important;
        }
        div[data-baseweb="input"]:focus-within, div[data-baseweb="textarea"]:focus-within,
        div[data-baseweb="select"] > div:focus-within {
            border-color: #4318FF !important; box-shadow: 0 0 0 3px rgba(67, 24, 255, 0.14);
        }

        /* Buttons */
        div.stButton > button, div[data-testid="stFormSubmitButton"] > button, div.stDownloadButton > button {
            border-radius: 12px; font-weight: 600; border: 1.5px solid #D5DCEE; color: #1B2559; background: #ffffff;
        }
        div.stButton > button:hover, div.stDownloadButton > button:hover { border-color: #4318FF; color: #4318FF; }
        div.stButton > button[kind="primary"], div[data-testid="stFormSubmitButton"] > button[kind="primary"] {
            background: linear-gradient(90deg, #4318FF, #0075FF); color: #ffffff; border: none;
            box-shadow: 0 8px 18px rgba(67,24,255,0.25);
        }

        div[data-testid="stDataFrame"] { border-radius: 16px; overflow: hidden; }
        div[data-testid="stAlert"] { border-radius: 14px; }

        /* Invoice cards */
        .inv-card-title { font-size: 1.05rem; font-weight: 700; color: #1B2559; }
        .inv-card-vendor { font-size: 0.85rem; color: #8F9BBA; margin-bottom: 6px; }
        .inv-card-amount { font-size: 1.4rem; font-weight: 800; color: #1B2559; margin: 6px 0 8px 0; }
        .inv-card-amount span { font-size: 0.85rem; color: #8F9BBA; font-weight: 500; }
        .muted { color: #8F9BBA; font-size: 0.85rem; }

        /* Source text and comparison panels on the Review page */
        .src-box {
            background: #F7F9FD; border: 1px solid #E0E5F2; border-radius: 14px; padding: 14px 16px;
            font-size: 0.85rem; color: #1B2559; white-space: pre-wrap; max-height: 420px; overflow-y: auto; line-height: 1.55;
        }
        .src-label { font-size: 0.75rem; font-weight: 700; color: #8F9BBA; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px; }
        .cmp-table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
        .cmp-table th { text-align: left; font-size: 0.75rem; color: #8F9BBA; text-transform: uppercase; letter-spacing: 0.05em; padding: 9px 10px; border-bottom: 1px solid #E0E5F2; }
        .cmp-table td { padding: 10px; border-bottom: 1px solid #F0F3FA; color: #1B2559; }

        /* About page: pipeline steps and project facts */
        .pipeline { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 12px; margin: 6px 0 2px 0; }
        .pipeline .step {
            background: #F7F9FD; border-radius: 16px; padding: 14px 12px; text-align: center;
            border-top: 4px solid var(--c, #4318FF);
        }
        .pipeline .step .n { font-size: 0.7rem; font-weight: 800; color: var(--c, #4318FF); letter-spacing: 0.06em; }
        .pipeline .step .t { font-size: 0.92rem; font-weight: 700; color: #1B2559; margin-top: 4px; }
        .pipeline .step .d { font-size: 0.75rem; color: #8F9BBA; margin-top: 4px; line-height: 1.4; }
        .project-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; padding-bottom: 6px; }
        .project-facts .fact-title { font-size: 0.8rem; font-weight: 700; color: #4318FF; text-transform: uppercase; letter-spacing: 0.05em; }
        .project-facts .fact-body { font-size: 0.92rem; color: #1B2559; margin-top: 6px; line-height: 1.55; }
        @media (max-width: 1200px) {
            .pipeline { grid-template-columns: repeat(4, minmax(0, 1fr)); }
            .project-facts { grid-template-columns: 1fr; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str = "") -> None:
    sub = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(f'<div class="page-header"><h2>{title}</h2>{sub}</div>', unsafe_allow_html=True)


def hero_banner(title: str, subtitle: str, chips: list[str] | None = None) -> None:
    chip_html = "".join(f'<span class="hero-chip">{c}</span>' for c in (chips or []))
    chips_block = f'<div class="hero-chips">{chip_html}</div>' if chip_html else ""
    st.markdown(
        f'<div class="hero"><h1>{title}</h1><p>{subtitle}</p>{chips_block}</div>',
        unsafe_allow_html=True,
    )


def progress_rows(rows: list[tuple[str, str, float, str]]) -> str:
    """HTML list of bars. Each row is (label, value text, fraction 0-1, colour)."""
    items = "".join(
        f'<div class="prog-row"><div class="prog-head"><span>{label}</span><span class="prog-val">{value}</span></div>'
        f'<div class="prog-track"><div class="prog-fill" style="width:{max(0.0, min(1.0, frac)) * 100:.1f}%;'
        f'background:{color};"></div></div></div>'
        for label, value, frac, color in rows
    )
    return f'<div>{items}</div>'


def kpi_card(label: str, value: str, sub: str = "", accent: str = PRIMARY, icon: str = "") -> str:
    # accent-soft is the accent colour at ~12% opacity, used as the icon tile background.
    icon_html = f'<div class="kpi-icon" style="--accent-soft:{accent}1F;">{icon}</div>' if icon else ""
    return (
        f'<div class="kpi-card">{icon_html}<div>'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'<div class="kpi-sub">{sub}</div></div></div>'
    )
