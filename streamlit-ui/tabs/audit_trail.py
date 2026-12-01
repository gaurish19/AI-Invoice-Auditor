import pandas as pd
import streamlit as st

from lib import db, reports
from lib.styles import badge_html, page_header

SECTIONS = [
    "Correction history", "Discrepancy log", "Revalidation attempts", "Missing fields & summaries",
]


def _search_mask(df: pd.DataFrame, term: str, columns: list[str]) -> pd.Series:
    mask = pd.Series(False, index=df.index)
    for col in columns:
        mask |= df[col].fillna("").str.contains(term, case=False)
    return mask


def _render_corrections() -> None:
    feedback = db.get_all_feedback(500)
    if not feedback:
        st.info("No corrections have been recorded yet.")
        return
    df = pd.DataFrame(feedback)

    with st.container(border=True):
        filter_cols = st.columns([2, 2, 1])
        search = filter_cols[0].text_input(
            "Search by invoice #, vendor, or field", key="audit_search",
            placeholder="e.g. total_amount, ACME Corp",
        )
        reviewer = filter_cols[1].text_input("Filter by reviewer", key="audit_reviewer")
        revalidated_only = filter_cols[2].selectbox("Revalidated", ["All", "Yes", "No"], key="audit_revalidated")

    if search:
        df = df[_search_mask(df, search, ["invoice_number", "vendor_name", "field_name"])]
    if reviewer:
        df = df[df["corrected_by"].fillna("").str.contains(reviewer, case=False)]
    if revalidated_only != "All":
        df = df[df["revalidated"] == (revalidated_only == "Yes")]

    st.caption(f"{len(df)} correction record(s).")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "field_name": "Field",
        "original_value": "Before", "corrected_value": "After",
        "corrected_by": "Reviewer", "corrected_at": "Timestamp", "revalidated": "Revalidated",
    }).drop(columns=["id", "invoice_id"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.download_button(
        "Download correction history (CSV)", display.to_csv(index=False).encode("utf-8"),
        file_name="correction_history.csv", mime="text/csv",
    )


def _render_discrepancies() -> None:
    discrepancies = db.get_all_discrepancies(500)
    if not discrepancies:
        st.info("No discrepancies have been recorded yet.")
        return
    df = pd.DataFrame(discrepancies)

    with st.container(border=True):
        severity_options = ["All"] + sorted(df["severity"].dropna().unique().tolist())
        severity = st.selectbox("Filter by severity", severity_options, key="audit_severity")
    if severity != "All":
        df = df[df["severity"] == severity]

    st.caption(f"{len(df)} discrepancy record(s).")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "field_name": "Field",
        "invoice_value": "Invoice value", "erp_value": "ERP value",
        "deviation_pct": "Deviation %", "severity": "Severity", "detected_at": "Detected at",
    }).drop(columns=["invoice_id"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.download_button(
        "Download discrepancy log (CSV)", display.to_csv(index=False).encode("utf-8"),
        file_name="discrepancy_log.csv", mime="text/csv",
    )


def _render_revalidation() -> None:
    st.caption(
        "Every iteration of the bounded revalidation loop (validate → business-validate → "
        "report → rechunk/reindex), across all invoices — including why each attempt was "
        "rejected and why a later pass accepted it."
    )
    attempts = db.get_all_revalidation_attempts(500)
    if not attempts:
        st.info("No revalidation attempts have been recorded yet.")
        return
    df = pd.DataFrame(attempts)

    with st.container(border=True):
        filter_cols = st.columns([2, 1, 1])
        search = filter_cols[0].text_input(
            "Search by invoice # or vendor", key="reval_search", placeholder="e.g. INV-1001"
        )
        triggered_by = filter_cols[1].selectbox(
            "Triggered by", ["All"] + sorted(df["triggered_by"].dropna().unique().tolist()),
            key="reval_triggered_by",
        )
        verified_only = filter_cols[2].selectbox("Auto-verified", ["All", "Yes", "No"], key="reval_verified")

    if search:
        df = df[_search_mask(df, search, ["invoice_number", "vendor_name"])]
    if triggered_by != "All":
        df = df[df["triggered_by"] == triggered_by]
    if verified_only != "All":
        df = df[df["auto_verified"] == (verified_only == "Yes")]

    st.caption(f"{len(df)} attempt record(s).")
    display = df.rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor", "iteration": "Iter.",
        "triggered_by": "Triggered by", "previous_recommendation": "Before",
        "new_recommendation": "After", "reason_before": "Why rejected",
        "reason_after": "Why accepted now", "auto_verified": "Auto-verified",
        "created_at": "When",
    }).drop(columns=["invoice_id", "run_id", "previous_validation_status",
                      "new_validation_status"], errors="ignore")
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.download_button(
        "Download revalidation attempts (CSV)", display.to_csv(index=False).encode("utf-8"),
        file_name="revalidation_attempts.csv", mime="text/csv",
    )


def _render_missing_fields() -> None:
    st.caption(
        "Required fields missing at extraction time and the auditor summary generated for "
        "each invoice (from each invoice's audit report, written by nodes/reporter.py)."
    )
    invoices = db.list_invoices()
    report_rows = reports.list_reports(invoices)
    if not report_rows:
        st.info("No reports have been generated yet.")
        return
    df = pd.DataFrame(report_rows)
    df["missing_count"] = df["missing_fields"].apply(len)

    with st.container(border=True):
        filter_cols = st.columns([2, 1])
        search = filter_cols[0].text_input(
            "Search by invoice # or vendor", key="reports_search", placeholder="e.g. INV-1001"
        )
        missing_only = filter_cols[1].checkbox("Only invoices with missing fields", key="reports_missing_only")

    if search:
        df = df[_search_mask(df, search, ["invoice_number", "vendor_name"])]
    if missing_only:
        df = df[df["missing_count"] > 0]

    st.caption(f"{len(df)} invoice(s).")
    for _, row in df.iterrows():
        label = f"{row['invoice_number'] or row['invoice_id'][:8]} — {row['vendor_name'] or 'unknown vendor'}"
        if row["missing_count"]:
            label += f" · {row['missing_count']} missing field(s)"
        with st.expander(label):
            if row["missing_fields"]:
                st.markdown(
                    " ".join(badge_html(f, label=f) for f in row["missing_fields"]),
                    unsafe_allow_html=True,
                )
            else:
                st.caption("No required fields are missing.")
            if row["summary"]:
                st.info(row["summary"])

    export_df = df.drop(columns=["invoice_id", "missing_count"]).rename(columns={
        "invoice_number": "Invoice #", "vendor_name": "Vendor",
        "missing_fields": "Missing fields", "summary": "Summary",
    })
    export_df["Missing fields"] = export_df["Missing fields"].apply(lambda v: ", ".join(v) or "None")
    st.download_button(
        "Download missing fields & summaries (CSV)", export_df.to_csv(index=False).encode("utf-8"),
        file_name="missing_fields_summaries.csv", mime="text/csv",
    )


_SECTION_RENDERERS = {
    SECTIONS[0]: _render_corrections,
    SECTIONS[1]: _render_discrepancies,
    SECTIONS[2]: _render_revalidation,
    SECTIONS[3]: _render_missing_fields,
}


def render() -> None:
    page_header("Audit trail", "Corrections, discrepancies and revalidation history across all invoices")
    section = st.radio("Section", SECTIONS, key="audit_section", horizontal=True)
    _SECTION_RENDERERS[section]()
