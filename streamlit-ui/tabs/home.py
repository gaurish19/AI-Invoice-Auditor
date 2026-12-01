"""Home page (landing): hero banner, audit KPIs, recommendation mix, top vendors and recent activity."""

import pandas as pd
import streamlit as st

from lib import db
from lib.styles import BLUE, BRAND, GREEN, ORANGE, RED, TEAL, hero_banner, kpi_card, progress_rows

REC_STYLE = {
    "approve": ("Approve", GREEN),
    "manual review": ("Manual review", ORANGE),
    "reject": ("Reject", RED),
}


def _pct(part: int, total: int) -> str:
    return f"{part / total * 100:.0f}% of total" if total else "No invoices yet"


def render() -> None:
    hero_banner(
        "Invoice audit overview",
        "Automated extraction, validation and human-in-the-loop review of incoming vendor invoices.",
        ["Ingest", "Extract", "Translate", "Validate", "Recommend"],
    )

    kpis = db.get_kpis()
    total = kpis.get("total") or 0
    auto_approved = kpis.get("auto_approved") or 0
    manually_approved = kpis.get("manually_approved") or 0
    needs_review = kpis.get("needs_review") or 0
    failed = kpis.get("failed") or 0
    avg_conf = kpis.get("avg_confidence")
    avg_conf_str = f"{float(avg_conf) * 100:.1f}%" if avg_conf is not None else "—"

    cards = [
        kpi_card("Total invoices", f"{total:,}",
                 f"Avg. confidence {avg_conf_str} · {failed} failed", BRAND, "📄"),
        kpi_card("Auto-approved", f"{auto_approved:,}", _pct(auto_approved, total), GREEN, "✅"),
        kpi_card("Needs review", f"{needs_review:,}", _pct(needs_review, total), ORANGE, "🔍"),
        kpi_card("Manually approved", f"{manually_approved:,}",
                 "Approved after human correction", TEAL, "👍"),
    ]
    st.markdown(f'<div class="kpi-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    st.write("")

    mix_col, vendor_col = st.columns([2, 3], gap="medium")

    with mix_col:
        with st.container(border=True):
            st.markdown('<div class="card-title">Recommendation mix</div>', unsafe_allow_html=True)
            dist = db.get_recommendation_distribution()
            if dist:
                dist_total = sum(int(r["count"]) for r in dist) or 1
                rows = []
                for r in dist:
                    key = str(r["recommendation"]).lower()
                    label, color = REC_STYLE.get(key, (str(r["recommendation"]).title(), BLUE))
                    count = int(r["count"])
                    rows.append((label, f"{count:,} · {count / dist_total * 100:.0f}%", count / dist_total, color))
                st.markdown(progress_rows(rows), unsafe_allow_html=True)
            else:
                st.info("No invoices processed yet.")

    with vendor_col:
        with st.container(border=True):
            st.markdown('<div class="card-title">Top vendors</div>', unsafe_allow_html=True)
            vendors = db.get_vendor_stats(8)
            if vendors:
                df = pd.DataFrame(vendors)
                df["total_spend"] = df["total_spend"].apply(lambda v: f"{float(v):,.2f}" if v is not None else "—")
                df = df.rename(columns={
                    "vendor_name": "Vendor", "invoice_count": "Invoices",
                    "flagged_count": "Flagged", "total_spend": "Total spend",
                })
                st.dataframe(df, use_container_width=True, hide_index=True)
            else:
                st.info("No vendor data yet.")

    with st.container(border=True):
        st.markdown('<div class="card-title">Recent activity</div>', unsafe_allow_html=True)
        recent = db.list_invoices()[:8]
        if recent:
            df = pd.DataFrame(recent)[["invoice_number", "vendor_name", "recommendation",
                                        "validation_status", "processed_at"]]
            df = df.rename(columns={
                "invoice_number": "Invoice #", "vendor_name": "Vendor",
                "recommendation": "Recommendation", "validation_status": "Validation",
                "processed_at": "Processed at",
            })
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No activity yet.")
