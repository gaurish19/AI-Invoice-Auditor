"""Dashboard — high-level KPIs and charts at a glance."""

import pandas as pd
import plotly.express as px
import streamlit as st

from lib import db
from lib.styles import metric_card


def render() -> None:
    st.header("Dashboard")

    # ── KPI cards ────────────────────────────────────────────────────
    kpis = db.get_kpis()
    total = kpis.get("total") or 0
    auto_approved = kpis.get("auto_approved") or 0
    manually_approved = kpis.get("manually_approved") or 0
    needs_review = kpis.get("needs_review") or 0
    rejected = kpis.get("rejected") or 0
    failed = kpis.get("failed") or 0
    avg_conf = kpis.get("avg_confidence")
    avg_conf_str = f"{float(avg_conf) * 100:.1f}%" if avg_conf is not None else "—"

    pct = lambda n: f"{n / total * 100:.0f}%" if total else "—"

    c1, c2, c3 = st.columns(3)
    c1.markdown(metric_card("Total Invoices", f"{total:,}", "All-time processed"), unsafe_allow_html=True)
    c2.markdown(metric_card("Auto-Approved", f"{auto_approved:,}", pct(auto_approved)), unsafe_allow_html=True)
    c3.markdown(metric_card("Manually Approved", f"{manually_approved:,}", "After human correction"), unsafe_allow_html=True)

    c4, c5, c6 = st.columns(3)
    c4.markdown(metric_card("Needs Review", f"{needs_review:,}", pct(needs_review)), unsafe_allow_html=True)
    c5.markdown(metric_card("Rejected", f"{rejected:,}", pct(rejected)), unsafe_allow_html=True)
    c6.markdown(metric_card("Avg. Confidence", avg_conf_str, f"{failed} failed extractions"), unsafe_allow_html=True)

    st.write("")

    # ── Charts side by side ──────────────────────────────────────────
    left, right = st.columns(2)

    with left:
        st.subheader("Recommendation Breakdown")
        dist = db.get_recommendation_distribution()
        if dist:
            df = pd.DataFrame(dist)
            fig = px.pie(
                df, names="recommendation", values="count", hole=0.5,
                color_discrete_sequence=px.colors.qualitative.Set2,
            )
            fig.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=300,
                              legend=dict(orientation="h", yanchor="bottom", y=-0.2))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No invoices processed yet.")

    with right:
        st.subheader("Top Vendors")
        vendors = db.get_vendor_stats(8)
        if vendors:
            df = pd.DataFrame(vendors)
            df["total_spend"] = df["total_spend"].apply(
                lambda v: f"{float(v):,.2f}" if v is not None else "—"
            )
            df = df.rename(columns={
                "vendor_name": "Vendor", "invoice_count": "Invoices",
                "flagged_count": "Flagged", "total_spend": "Total Spend",
            })
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No vendor data yet.")

    # ── Recent activity ──────────────────────────────────────────────
    st.subheader("Recent Activity")
    recent = db.list_invoices()[:10]
    if recent:
        df = pd.DataFrame(recent)[
            ["invoice_number", "vendor_name", "recommendation", "validation_status", "processed_at"]
        ]
        df.columns = ["Invoice #", "Vendor", "Recommendation", "Status", "Processed"]
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No activity yet.")
