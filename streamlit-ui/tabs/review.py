import html
import os
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from lib import api_client, db, reports
from lib.documents import pdf_to_page_images
from lib.nav import SELECTED_INVOICE_KEY
from lib.styles import badge_html, page_header

# Container paths of the invoice folders. The agent records file_path using its own
# container paths, so previews are resolved by file name in these folders.
INVOICE_DIRS = ["/app/data/processed", "/app/data/incoming"]
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

EDITABLE_FIELDS = [
    ("invoice_number", "Invoice number"),
    ("vendor_name", "Vendor name"),
    ("po_number", "PO number"),
    ("invoice_date", "Invoice date"),
    ("currency", "Currency"),
    ("total_amount", "Total amount"),
]


def _is_auto_approved(recommendation: str | None) -> bool:
    """nodes/reporter.py's _recommend() returns exactly "approve", "manual
    review", or "reject" - "approve" can only happen when there are no
    discrepancies/missing fields and translation confidence cleared the
    auto_approve_confidence_threshold, i.e. nothing for a reviewer to do."""
    return (recommendation or "").strip().lower() == "approve"


def _conf_str(value) -> str:
    return f"{float(value) * 100:.1f}%" if value is not None else "—"


def _tile(label: str, value_html: str) -> str:
    return (
        '<div style="background:#f8fafc;border:1px solid #e3e8ef;border-radius:10px;padding:12px 14px;">'
        f'<div class="kpi-label" style="margin-bottom:6px;">{label}</div>{value_html}</div>'
    )


def _render_report_section(invoice_id: str) -> dict | None:
    """Renders the audit report natively from its structured JSON fields
    (nodes/reporter.py) rather than embedding the raw report.html, for a
    cleaner UI consistent with the rest of the app. The original JSON/HTML
    files remain available via the download buttons for the authoritative,
    unmodified record."""
    report = reports.get_report(invoice_id)
    with st.container(border=True):
        st.markdown("**Audit report**")
        if report is None:
            st.caption("No report has been generated for this invoice yet.")
            return report

        header_cols = st.columns(4)
        header_cols[0].markdown(_tile("Invoice #", f'<div class="inv-card-title">{report.get("invoice_number") or "—"}</div>'), unsafe_allow_html=True)
        header_cols[1].markdown(_tile("Vendor", f'<div class="inv-card-title">{report.get("vendor_name") or "—"}</div>'), unsafe_allow_html=True)
        header_cols[2].markdown(_tile("Recommendation", badge_html(report.get("recommendation"))), unsafe_allow_html=True)
        header_cols[3].markdown(_tile("Translation confidence", f'<div class="inv-card-title">{_conf_str(report.get("translation_confidence"))}</div>'), unsafe_allow_html=True)

        if report.get("summary"):
            st.info(report["summary"])
        else:
            st.caption("No summary available.")

        dl_cols = st.columns(2)
        dl_cols[0].download_button(
            "Download JSON", reports.to_json_bytes(report),
            file_name=f"{invoice_id}.json", mime="application/json",
            key=f"review_dl_json_{invoice_id}", use_container_width=True,
        )
        html_bytes = reports.to_html_bytes(report)
        dl_cols[1].download_button(
            "Download HTML", html_bytes or b"", disabled=html_bytes is None,
            file_name=f"{invoice_id}.html", mime="text/html",
            key=f"review_dl_html_{invoice_id}", use_container_width=True,
        )
    return report


def _find_invoice_file(file_path: str | None) -> str | None:
    if not file_path:
        return None
    name = os.path.basename(file_path)
    for folder in INVOICE_DIRS:
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def _render_invoice_preview(file_path: str | None, invoice_id: str) -> None:
    """Shows the original invoice so a reviewer can check scans or handwriting
    directly when extraction missed or mangled a value."""
    with st.container(border=True):
        st.markdown("**Original invoice file**")
        path = _find_invoice_file(file_path)
        if path is None:
            st.caption("The original file is not available in the processed or incoming folder.")
            return
        with open(path, "rb") as fh:
            data = fh.read()
        ext = os.path.splitext(path)[1].lower()
        if ext == ".pdf":
            pages, total = pdf_to_page_images(data)
            for page_no, png in enumerate(pages, start=1):
                st.image(png, caption=f"Page {page_no} of {total}", use_column_width=True)
            if total > len(pages):
                st.caption(f"Showing the first {len(pages)} pages. Download the file for the rest.")
        elif ext in IMAGE_EXTS:
            st.image(data, use_column_width=True)
        else:
            st.caption(f"Preview is not available for {ext or 'this file type'}.")
        st.download_button(
            "Download original", data, file_name=os.path.basename(path),
            key=f"review_dl_original_{invoice_id}", use_container_width=True,
        )


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (Decimal, float)):
        # Normalize Decimal (from Postgres) and float (from st.number_input) the
        # same way, otherwise an untouched total_amount looks "changed" purely
        # due to formatting (e.g. Decimal("1234.50") vs float 1234.5).
        return f"{float(value):,.2f}"
    return str(value)


def _snapshot(detail: dict) -> dict:
    return {key: detail.get(key) for key, _ in EDITABLE_FIELDS} | {
        "recommendation": detail.get("recommendation"),
        "validation_status": detail.get("validation_status"),
    }


def _diff_row(label: str, before, after) -> str:
    return (
        '<div style="display:flex;align-items:center;gap:12px;padding:8px 0;border-bottom:1px solid #e3e8ef;">'
        f'<span style="min-width:160px;font-weight:600;color:#374151;">{label}</span>'
        f'<span style="color:#991b1b;text-decoration:line-through;">{_fmt(before)}</span>'
        '<span style="color:#6b7280;">→</span>'
        f'<span style="color:#166534;font-weight:600;">{_fmt(after)}</span></div>'
    )


def _render_change_panel(diff_key: str) -> None:
    snap = st.session_state.get(diff_key)
    if not snap:
        return

    with st.container(border=True):
        st.markdown("**✅ Changes applied**")
        st.caption(f"Submitted by {snap['corrected_by']} · {snap['applied_at']}")

        any_field_changed = False
        for key, label in EDITABLE_FIELDS:
            before, after = snap["before"].get(key), snap["after"].get(key)
            if _fmt(before) != _fmt(after):
                any_field_changed = True
                st.markdown(_diff_row(label, before, after), unsafe_allow_html=True)
        if not any_field_changed:
            st.caption("No field values changed.")

        rec_before, rec_after = snap["before"]["recommendation"], snap["after"].get("recommendation")
        status_before, status_after = snap["before"]["validation_status"], snap["after"].get("validation_status")

        outcome_cols = st.columns(2)
        with outcome_cols[0]:
            st.caption("Recommendation")
            st.markdown(
                f'{badge_html(rec_before)} &nbsp;→&nbsp; {badge_html(rec_after)}'
                if rec_before != rec_after else badge_html(rec_after) + " (unchanged)",
                unsafe_allow_html=True,
            )
        with outcome_cols[1]:
            st.caption("Validation status")
            st.markdown(
                f'{badge_html(status_before)} &nbsp;→&nbsp; {badge_html(status_after)}'
                if status_before != status_after else badge_html(status_after) + " (unchanged)",
                unsafe_allow_html=True,
            )

        reval = snap.get("reval")
        if reval:
            verified_chip = "✅ Auto-verified by LLM" if reval.get("auto_verified") else "⏳ Still needs manual review"
            st.markdown(
                f"**Pipeline loop:** ran **{reval.get('iterations_run', 1)}** iteration(s) "
                f"(validate → business-validate → report → rechunk/reindex) — {verified_chip}"
            )
            reason_cols = st.columns(2)
            with reason_cols[0]:
                st.caption("Why it was rejected/flagged initially")
                st.write(reval.get("reason_rejected_initially") or "—")
            with reason_cols[1]:
                st.caption("Why it stands as-is now")
                st.write(reval.get("reason_now") or "—")

        if st.button("Dismiss", key=f"dismiss_{diff_key}"):
            del st.session_state[diff_key]
            st.rerun()


def render() -> None:
    page_header("Review & correct", "Check extracted fields, correct mistakes and re-run validation")

    invoices = db.list_invoices()
    if not invoices:
        st.info("No invoices have been processed yet.")
        return

    options = {
        f"{inv['invoice_number'] or inv['invoice_id'][:8]} — {inv['vendor_name'] or 'unknown vendor'}": inv["invoice_id"]
        for inv in invoices
    }
    ids_in_order = list(options.values())
    preselected = st.session_state.get(SELECTED_INVOICE_KEY)
    default_idx = ids_in_order.index(preselected) if preselected in ids_in_order else 0

    with st.container(border=True):
        selected_label = st.selectbox(
            "Select an invoice", list(options.keys()), index=default_idx, key="review_invoice_select",
        )
        invoice_id = options[selected_label]
        st.session_state[SELECTED_INVOICE_KEY] = invoice_id

        detail = db.get_invoice_detail(invoice_id)
        if not detail:
            st.error("Invoice not found.")
            return

        tiles = st.columns(4)
        tiles[0].markdown(_tile("Recommendation", badge_html(detail["recommendation"])), unsafe_allow_html=True)
        tiles[1].markdown(_tile("Validation status", badge_html(detail["validation_status"])), unsafe_allow_html=True)
        tiles[2].markdown(_tile("Extraction method", f'<div class="inv-card-title">{detail.get("extraction_method") or "—"}</div>'), unsafe_allow_html=True)
        tiles[3].markdown(_tile("Translation confidence", f'<div class="inv-card-title">{_conf_str(detail.get("translation_confidence"))}</div>'), unsafe_allow_html=True)

    st.write("")
    diff_key = f"diff_{invoice_id}"
    _render_change_panel(diff_key)

    if _is_auto_approved(detail.get("recommendation")):
        st.success(
            "✅ This invoice was auto-approved — no discrepancies, no missing required fields, "
            "and translation confidence cleared the approval threshold. Showing the audit report only."
        )
        _render_report_section(invoice_id)
        return

    tab_report, tab_edit, tab_findings, tab_history, tab_text = st.tabs(
        ["Report", "Edit & revalidate", "Findings", "History", "Source comparison"]
    )

    with tab_report:
        report = _render_report_section(invoice_id)

    with tab_edit:
        _render_invoice_preview(detail.get("file_path"), invoice_id)
        st.write("")
        with st.container(border=True):
            st.markdown("**Correct extracted fields**")
            with st.form(f"correction_form_{invoice_id}"):
                new_values = {}
                field_cols = st.columns(2, gap="medium")
                for i, (key, label) in enumerate(EDITABLE_FIELDS):
                    current = detail.get(key)
                    with field_cols[i % 2]:
                        if key == "invoice_date":
                            val = st.date_input(label, value=current if isinstance(current, date) else None)
                        elif key == "total_amount":
                            val = st.number_input(label, value=float(current) if current is not None else 0.0, format="%.2f")
                        else:
                            val = st.text_input(label, value=_fmt(current) if current is not None else "")
                    new_values[key] = val

                name_cols = st.columns(2, gap="medium")
                corrected_by = name_cols[0].text_input("Your name", placeholder="Reviewer name")
                auto_revalidate = name_cols[1].checkbox("Revalidate automatically after saving", value=True)
                submitted = st.form_submit_button("Save corrections", type="primary", use_container_width=True)

            if submitted:
                if not corrected_by:
                    st.warning("Please enter your name before submitting corrections.")
                else:
                    before_snapshot = _snapshot(detail)
                    changed_fields = []
                    for key, _ in EDITABLE_FIELDS:
                        old, new = detail.get(key), new_values[key]
                        if _fmt(old) != _fmt(new):
                            changed_fields.append((key, old, new))

                    if not changed_fields:
                        st.info("No changes detected — nothing to save.")
                    else:
                        errors = []
                        for key, old, new in changed_fields:
                            result = api_client.submit_feedback(
                                invoice_id=invoice_id, field_name=key,
                                corrected_value=_fmt(new), corrected_by=corrected_by,
                                original_value=_fmt(old) if old is not None else None,
                            )
                            if not result.get("ok"):
                                errors.append(f"{key}: {result.get('error')}")

                        if errors:
                            st.error("Some corrections failed to save:\n" + "\n".join(errors))
                        else:
                            reval = None
                            if auto_revalidate:
                                with st.spinner("Running revalidation pipeline…"):
                                    reval = api_client.revalidate(invoice_id, triggered_by="human_correction")
                                if not reval.get("ok"):
                                    st.error(f"Revalidation failed: {reval.get('error')}")
                            db.clear_cache()
                            after_detail = db.get_invoice_detail(invoice_id)
                            st.session_state[diff_key] = {
                                "before": before_snapshot,
                                "after": _snapshot(after_detail) if after_detail else before_snapshot,
                                "corrected_by": corrected_by,
                                "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "reval": reval if reval and reval.get("ok") else None,
                            }
                            st.success(f"Saved {len(changed_fields)} correction(s).")
                            st.rerun()

        with st.container(border=True):
            reval_cols = st.columns([4, 1], vertical_alignment="center")
            with reval_cols[0]:
                st.markdown("**Manual revalidation**")
                st.caption(
                    "Re-runs validation → business-validation → reporting → rechunk/reindex, "
                    "looping until the LLM auto-verifies the invoice or the iteration cap is hit."
                )
            if reval_cols[1].button("Revalidate now", use_container_width=True):
                before_snapshot = _snapshot(detail)
                with st.spinner("Running revalidation pipeline…"):
                    reval = api_client.revalidate(invoice_id, triggered_by="manual_revalidate")
                if reval.get("ok"):
                    db.clear_cache()
                    after_detail = db.get_invoice_detail(invoice_id)
                    st.session_state[diff_key] = {
                        "before": before_snapshot,
                        "after": _snapshot(after_detail) if after_detail else before_snapshot,
                        "corrected_by": "system (manual revalidate)",
                        "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "reval": reval,
                    }
                    st.rerun()
                else:
                    st.error(f"Revalidation failed: {reval.get('error')}")

    with tab_findings:
        with st.container(border=True):
            st.markdown("**Line items**")
            line_items = db.get_line_items(invoice_id)
            if line_items:
                st.dataframe(pd.DataFrame(line_items), use_container_width=True, hide_index=True)
            else:
                st.caption("No line items were parsed from this invoice.")

        with st.container(border=True):
            st.markdown("**Missing required fields**")
            missing_fields = reports.get_missing_values(report)
            if missing_fields:
                st.caption("Required by rules.yaml but not found during extraction.")
                st.markdown(
                    " ".join(badge_html(f, label=f) for f in missing_fields),
                    unsafe_allow_html=True,
                )
            else:
                st.caption("No required fields are missing.")

        with st.container(border=True):
            st.markdown("**Discrepancies**")
            discrepancies = db.get_discrepancies(invoice_id)
            if discrepancies:
                st.dataframe(pd.DataFrame(discrepancies), use_container_width=True, hide_index=True)
            else:
                st.caption("No discrepancies recorded.")

    with tab_history:
        with st.container(border=True):
            st.markdown("**Correction history for this invoice**")
            history = db.get_feedback_history(invoice_id)
            if history:
                st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)
            else:
                st.caption("No corrections have been made to this invoice yet.")

        with st.container(border=True):
            st.markdown("**Revalidation loop history**")
            st.caption("Every pipeline pass, with why it was rejected and why it was accepted.")
            reval_history = db.get_revalidation_history(invoice_id)
            if reval_history:
                df = pd.DataFrame(reval_history).rename(columns={
                    "run_id": "Run", "iteration": "Iter.", "triggered_by": "Triggered by",
                    "previous_recommendation": "Before", "new_recommendation": "After",
                    "reason_before": "Why rejected", "reason_after": "Why accepted now",
                    "auto_verified": "Auto-verified", "created_at": "When",
                })
                display_cols = ["Iter.", "Triggered by", "Before", "After", "Why rejected",
                                 "Why accepted now", "Auto-verified", "When"]
                st.dataframe(df[display_cols], use_container_width=True, hide_index=True)
            else:
                st.caption("No revalidation attempts recorded yet.")

    with tab_text:
        raw_col, translated_col = st.columns(2, gap="medium")
        with raw_col:
            with st.container(border=True):
                st.markdown("**Original extracted text**")
                st.caption("OCR output before translation, as read from the invoice.")
                st.markdown(
                    f'<div class="src-box">{html.escape(detail.get("raw_extracted_text") or "(empty)")}</div>',
                    unsafe_allow_html=True,
                )
        with translated_col:
            with st.container(border=True):
                st.markdown("**Translated text**")
                st.caption("Normalised text used for field extraction and validation.")
                st.markdown(
                    f'<div class="src-box">{html.escape(detail.get("translated_text") or "(empty / not translated)")}</div>',
                    unsafe_allow_html=True,
                )
