"""Audit Trail — corrections, discrepancies, and revalidation history."""

import pandas as pd
import streamlit as st

from lib import db, reports
from lib.styles import badge_html


def render() -> None:
    st.header("Audit Trail")

    section = st.radio(
        "View",
        ["Corrections", "Discrepancies", "Revalidation Attempts", "Missing Fields"],
        horizontal=True,
        label_visibility="collapsed",
    )

    if section == "Corrections":
        _render_corrections()
    elif section == "Discrepancies":
        _render_discrepancies()
    elif section == "Revalidation Attempts":
        _render_revalidation()
    elif section == "Missing Fields":
        _render_missing()


def _render_corrections() -> None:
    st.subheader("Correction History")
    feedback = db.get_all_feedback(500)
    if not feedback:
        st.info("No corrections recorded yet.")
        return

    df = pd.DataFrame(feedback)

    # Simple filters
    f1, f2 = st.columns(2)
    search = f1.text_input("Search", placeholder="Invoice #, vendor, or field", key="audit_search")
    reviewer = f2.text_input("Filter by reviewer", key="audit_reviewer")

    if search:
        mask = (
            df["invoice_number"].fillna("").str.contains(search, case=False)
            | df["vendor_name"].fillna("").str.contains(search, case=False)
            | df["field_name"].fillna("").str.contains(search, case=False)
        )
        df = df[mask]
    if reviewer:
        df = df[df["corrected_by"].fillna("").str.contains(reviewer, case=False)]

    st.caption(f"{len(df)} record(s)")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "field_name": "Field",
        "original_value": "Before", "corrected_value": "After",
        "corrected_by": "Reviewer", "corrected_at": "When", "revalidated": "Revalidated",
    }).drop(columns=["id", "invoice_id"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)

    st.download_button(
        "📥 Download CSV", display.to_csv(index=False).encode("utf-8"),
        file_name="correction_history.csv", mime="text/csv",
    )


def _render_discrepancies() -> None:
    st.subheader("Discrepancy Log")
    discrepancies = db.get_all_discrepancies(500)
    if not discrepancies:
        st.info("No discrepancies recorded yet.")
        return

    df = pd.DataFrame(discrepancies)
    severity_opts = ["All"] + sorted(df["severity"].dropna().unique().tolist())
    severity = st.selectbox("Severity", severity_opts, key="audit_severity")
    if severity != "All":
        df = df[df["severity"] == severity]

    st.caption(f"{len(df)} record(s)")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "field_name": "Field",
        "invoice_value": "Invoice", "erp_value": "ERP",
        "deviation_pct": "Deviation %", "severity": "Severity", "detected_at": "When",
    }).drop(columns=["invoice_id"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)

    st.download_button(
        "📥 Download CSV", display.to_csv(index=False).encode("utf-8"),
        file_name="discrepancy_log.csv", mime="text/csv",
    )


def _render_revalidation() -> None:
    st.subheader("Revalidation Attempts")
    attempts = db.get_all_revalidation_attempts(500)
    if not attempts:
        st.info("No revalidation attempts recorded yet.")
        return

    df = pd.DataFrame(attempts)

    search = st.text_input("Search", placeholder="Invoice # or vendor", key="reval_search")
    if search:
        mask = (
            df["invoice_number"].fillna("").str.contains(search, case=False)
            | df["vendor_name"].fillna("").str.contains(search, case=False)
        )
        df = df[mask]

    st.caption(f"{len(df)} record(s)")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "iteration": "Iter.",
        "triggered_by": "Trigger", "previous_recommendation": "Before",
        "new_recommendation": "After", "reason_before": "Reason (before)",
        "reason_after": "Reason (after)", "auto_verified": "Auto-verified", "created_at": "When",
    }).drop(columns=["invoice_id", "run_id", "previous_validation_status", "new_validation_status"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)

    st.download_button(
        "📥 Download CSV", display.to_csv(index=False).encode("utf-8"),
        file_name="revalidation_attempts.csv", mime="text/csv",
    )


def _render_missing() -> None:
    st.subheader("Missing Fields & Summaries")
    invoices = db.list_invoices()
    rows = reports.list_reports(invoices)
    if not rows:
        st.info("No reports generated yet.")
        return

    df = pd.DataFrame(rows)
    df["missing_count"] = df["missing_fields"].apply(len)

    missing_only = st.checkbox("Only show invoices with missing fields", key="miss_only")
    if missing_only:
        df = df[df["missing_count"] > 0]

    st.caption(f"{len(df)} invoice(s)")
    for _, row in df.iterrows():
        label = f"{row['invoice_number'] or row['invoice_id'][:8]} — {row['vendor_name'] or 'unknown'}"
        if row["missing_count"]:
            label += f" · {row['missing_count']} missing"
        with st.expander(label):
            if row["missing_fields"]:
                st.markdown(" ".join(badge_html(f, label=f) for f in row["missing_fields"]), unsafe_allow_html=True)
            else:
                st.caption("No missing fields.")
            if row["summary"]:
                st.info(row["summary"])

    export_df = df.drop(columns=["invoice_id", "missing_count"]).rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor",
        "missing_fields": "Missing Fields", "summary": "Summary",
    })
    export_df["Missing Fields"] = export_df["Missing Fields"].apply(lambda v: ", ".join(v) or "None")
    st.download_button(
        "📥 Download CSV", export_df.to_csv(index=False).encode("utf-8"),
        file_name="missing_fields.csv", mime="text/csv",
    )
