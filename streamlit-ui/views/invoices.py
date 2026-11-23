"""Invoices — browse, filter, and inspect all processed invoices."""

import pandas as pd
import streamlit as st

from lib import db, reports
from lib.styles import badge_html


def render() -> None:
    st.header("Invoices")

    # ── Filters ──────────────────────────────────────────────────────
    with st.expander("🔎 Filters", expanded=False):
        f1, f2, f3 = st.columns(3)
        search = f1.text_input("Search", placeholder="Invoice #, vendor, or PO #")
        status = f2.selectbox("Status", ["All"] + db.get_distinct_statuses())
        vendor = f3.selectbox("Vendor", ["All"] + db.get_distinct_vendors())

        d1, d2 = st.columns(2)
        date_from = d1.date_input("From", value=None)
        date_to = d2.date_input("To", value=None)

    invoices = db.list_invoices(
        status=status, vendor=vendor, search=search or None,
        date_from=date_from or None, date_to=date_to or None,
    )

    st.caption(f"{len(invoices)} invoice(s)")

    if not invoices:
        st.info("No invoices found. Adjust the filters or wait for new files to be processed.")
        return

    # ── Invoice table ────────────────────────────────────────────────
    for inv in invoices:
        with st.container():
            c1, c2, c3, c4, c5 = st.columns([2.5, 2.5, 1.5, 2, 1.5])
            c1.write(f"**{inv['invoice_number'] or inv['invoice_id'][:8]}**")
            c2.write(inv["vendor_name"] or "—")
            c3.write(f"{inv['total_amount']:,.2f}" if inv["total_amount"] is not None else "—")
            c4.markdown(badge_html(inv["recommendation"]), unsafe_allow_html=True)

            if c5.button("Review →", key=f"go_{inv['invoice_id']}", use_container_width=True):
                st.session_state["selected_invoice_id"] = inv["invoice_id"]
                st.toast(f"Loaded {inv['invoice_number'] or inv['invoice_id'][:8]} — switch to Review.", icon="📝")

            # Expandable detail
            report = reports.get_report(inv["invoice_id"])
            missing = reports.get_missing_values(report)
            if report:
                with st.expander(f"Details · {len(missing)} missing field(s)" if missing else "Details"):
                    if missing:
                        st.markdown(" ".join(badge_html(f, label=f) for f in missing), unsafe_allow_html=True)
                    if report.get("summary"):
                        st.info(report["summary"])
                    dl1, dl2 = st.columns(2)
                    dl1.download_button(
                        "⬇ JSON", reports.to_json_bytes(report),
                        file_name=f"{inv['invoice_id']}.json", mime="application/json",
                        key=f"inv_json_{inv['invoice_id']}", use_container_width=True,
                    )
                    html_bytes = reports.to_html_bytes(report)
                    dl2.download_button(
                        "⬇ HTML", html_bytes or b"", disabled=html_bytes is None,
                        file_name=f"{inv['invoice_id']}.html", mime="text/html",
                        key=f"inv_html_{inv['invoice_id']}", use_container_width=True,
                    )

    # ── Export ────────────────────────────────────────────────────────
    with st.expander("📥 Export current view"):
        df = pd.DataFrame(invoices)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button(
            "Download CSV", df.to_csv(index=False).encode("utf-8"),
            file_name="invoices.csv", mime="text/csv",
        )
