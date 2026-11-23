"""Review — inspect one invoice, correct fields, revalidate."""

from datetime import date, datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from lib import api_client, db, reports
from lib.styles import badge_html

EDITABLE_FIELDS = [
    ("invoice_number", "Invoice number"),
    ("vendor_name", "Vendor name"),
    ("po_number", "PO number"),
    ("invoice_date", "Invoice date"),
    ("currency", "Currency"),
    ("total_amount", "Total amount"),
]


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (Decimal, float)):
        return f"{float(value):,.2f}"
    return str(value)


def _snapshot(detail: dict) -> dict:
    return {key: detail.get(key) for key, _ in EDITABLE_FIELDS} | {
        "recommendation": detail.get("recommendation"),
        "validation_status": detail.get("validation_status"),
    }


def _is_auto_approved(recommendation: str | None) -> bool:
    return (recommendation or "").strip().lower() == "approve"


# ── Change confirmation banner ───────────────────────────────────────
def _render_changes(diff_key: str) -> None:
    snap = st.session_state.get(diff_key)
    if not snap:
        return

    st.success(f"✅ Changes applied by **{snap['corrected_by']}** at {snap['applied_at']}")

    for key, label in EDITABLE_FIELDS:
        before, after = snap["before"].get(key), snap["after"].get(key)
        if _fmt(before) != _fmt(after):
            st.markdown(f"- **{label}**: {_fmt(before)} → {_fmt(after)}")

    reval = snap.get("reval")
    if reval:
        tag = "✅ Auto-verified" if reval.get("auto_verified") else "⏳ Still needs review"
        st.markdown(f"**Revalidation:** {reval.get('iterations_run', 1)} iteration(s) — {tag}")

    if st.button("Dismiss", key=f"dismiss_{diff_key}"):
        del st.session_state[diff_key]
        st.rerun()


# ── Main render ──────────────────────────────────────────────────────
def render() -> None:
    st.header("Review & Correct")

    invoices = db.list_invoices()
    if not invoices:
        st.info("No invoices have been processed yet.")
        return

    # Invoice selector
    options = {
        f"{inv['invoice_number'] or inv['invoice_id'][:8]} — {inv['vendor_name'] or 'unknown'}": inv["invoice_id"]
        for inv in invoices
    }
    ids = list(options.values())
    preselected = st.session_state.get("selected_invoice_id")
    default_idx = ids.index(preselected) if preselected in ids else 0

    selected_label = st.selectbox("Select invoice", list(options.keys()), index=default_idx)
    invoice_id = options[selected_label]
    st.session_state["selected_invoice_id"] = invoice_id

    detail = db.get_invoice_detail(invoice_id)
    if not detail:
        st.error("Invoice not found.")
        return

    diff_key = f"diff_{invoice_id}"
    _render_changes(diff_key)

    # ── Status bar ───────────────────────────────────────────────────
    s1, s2, s3, s4 = st.columns(4)
    s1.markdown(f"**Recommendation**")
    s1.markdown(badge_html(detail["recommendation"]), unsafe_allow_html=True)
    s2.markdown(f"**Status**")
    s2.markdown(badge_html(detail["validation_status"]), unsafe_allow_html=True)
    s3.markdown(f"**Method**")
    s3.write(detail.get("extraction_method") or "—")
    conf = detail.get("translation_confidence")
    s4.markdown(f"**Confidence**")
    s4.write(f"{float(conf) * 100:.1f}%" if conf is not None else "—")

    if _is_auto_approved(detail.get("recommendation")):
        st.success("✅ Auto-approved — no issues found.")
        _render_report(invoice_id)
        return

    # ── Audit report ─────────────────────────────────────────────────
    report = _render_report(invoice_id)

    # ── Two-column layout: edit form + details ───────────────────────
    left, right = st.columns(2)

    with left:
        st.subheader("Correct Fields")
        with st.form(f"correction_{invoice_id}"):
            new_values = {}
            for key, label in EDITABLE_FIELDS:
                current = detail.get(key)
                if key == "invoice_date":
                    val = st.date_input(label, value=current if isinstance(current, date) else None)
                elif key == "total_amount":
                    val = st.number_input(label, value=float(current) if current is not None else 0.0, format="%.2f")
                else:
                    val = st.text_input(label, value=_fmt(current) if current is not None else "")
                new_values[key] = val

            corrected_by = st.text_input("Your name", placeholder="Reviewer name")
            auto_reval = st.checkbox("Revalidate after saving", value=True)
            submitted = st.form_submit_button("💾 Save corrections", type="primary", use_container_width=True)

        if submitted:
            if not corrected_by:
                st.warning("Please enter your name.")
            else:
                before = _snapshot(detail)
                changes = [(k, detail.get(k), new_values[k]) for k, _ in EDITABLE_FIELDS if _fmt(detail.get(k)) != _fmt(new_values[k])]
                if not changes:
                    st.info("No changes detected.")
                else:
                    errors = []
                    for key, old, new in changes:
                        r = api_client.submit_feedback(
                            invoice_id=invoice_id, field_name=key,
                            corrected_value=_fmt(new), corrected_by=corrected_by,
                            original_value=_fmt(old) if old is not None else None,
                        )
                        if not r.get("ok"):
                            errors.append(f"{key}: {r.get('error')}")
                    if errors:
                        st.error("Some corrections failed:\n" + "\n".join(errors))
                    else:
                        reval = None
                        if auto_reval:
                            with st.spinner("Revalidating…"):
                                reval = api_client.revalidate(invoice_id, triggered_by="human_correction")
                            if not reval.get("ok"):
                                st.error(f"Revalidation failed: {reval.get('error')}")
                        db.clear_cache()
                        after_detail = db.get_invoice_detail(invoice_id)
                        st.session_state[diff_key] = {
                            "before": before,
                            "after": _snapshot(after_detail) if after_detail else before,
                            "corrected_by": corrected_by,
                            "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "reval": reval if reval and reval.get("ok") else None,
                        }
                        st.success(f"Saved {len(changes)} correction(s).")
                        st.rerun()

        # Manual revalidate button
        st.divider()
        if st.button("🔄 Revalidate now", use_container_width=True):
            before = _snapshot(detail)
            with st.spinner("Revalidating…"):
                reval = api_client.revalidate(invoice_id, triggered_by="manual_revalidate")
            if reval.get("ok"):
                db.clear_cache()
                after_detail = db.get_invoice_detail(invoice_id)
                st.session_state[diff_key] = {
                    "before": before,
                    "after": _snapshot(after_detail) if after_detail else before,
                    "corrected_by": "system (manual revalidate)",
                    "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "reval": reval,
                }
                st.rerun()
            else:
                st.error(f"Revalidation failed: {reval.get('error')}")

    with right:
        # Line items
        st.subheader("Line Items")
        line_items = db.get_line_items(invoice_id)
        if line_items:
            st.dataframe(pd.DataFrame(line_items), use_container_width=True, hide_index=True)
        else:
            st.caption("No line items parsed.")

        # Missing fields
        missing = reports.get_missing_values(report)
        if missing:
            st.subheader("Missing Fields")
            st.markdown(" ".join(badge_html(f, label=f) for f in missing), unsafe_allow_html=True)

        # Discrepancies
        st.subheader("Discrepancies")
        disc = db.get_discrepancies(invoice_id)
        if disc:
            st.dataframe(pd.DataFrame(disc), use_container_width=True, hide_index=True)
        else:
            st.caption("No discrepancies.")

    # ── History (full width) ─────────────────────────────────────────
    h1, h2 = st.columns(2)
    with h1:
        st.subheader("Correction History")
        history = db.get_feedback_history(invoice_id)
        if history:
            st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)
        else:
            st.caption("No corrections yet.")
    with h2:
        st.subheader("Revalidation History")
        reval_hist = db.get_revalidation_history(invoice_id)
        if reval_hist:
            df = pd.DataFrame(reval_hist).rename(columns={
                "iteration": "Iter.", "triggered_by": "Trigger",
                "previous_recommendation": "Before", "new_recommendation": "After",
                "reason_before": "Reason (before)", "reason_after": "Reason (after)",
                "auto_verified": "Auto-verified", "created_at": "When",
            })
            cols = ["Iter.", "Trigger", "Before", "After", "Reason (before)", "Reason (after)", "Auto-verified", "When"]
            st.dataframe(df[[c for c in cols if c in df.columns]], use_container_width=True, hide_index=True)
        else:
            st.caption("No revalidation attempts.")

    # ── Raw text (collapsed by default) ──────────────────────────────
    with st.expander("Raw extracted text"):
        st.text(detail.get("raw_extracted_text") or "(empty)")
    with st.expander("Translated text"):
        st.text(detail.get("translated_text") or "(empty / not translated)")


def _render_report(invoice_id: str) -> dict | None:
    report = reports.get_report(invoice_id)
    if report is None:
        st.caption("No audit report generated yet.")
        return report

    with st.expander("📋 Audit Report", expanded=True):
        r1, r2, r3 = st.columns(3)
        r1.write(f"**Invoice #:** {report.get('invoice_number') or '—'}")
        r2.write(f"**Vendor:** {report.get('vendor_name') or '—'}")
        conf = report.get("translation_confidence")
        r3.write(f"**Confidence:** {float(conf)*100:.1f}%" if conf is not None else "**Confidence:** —")

        if report.get("summary"):
            st.info(report["summary"])

        dl1, dl2 = st.columns(2)
        dl1.download_button(
            "⬇ JSON", reports.to_json_bytes(report),
            file_name=f"{invoice_id}.json", mime="application/json",
            key=f"rev_json_{invoice_id}", use_container_width=True,
        )
        html_bytes = reports.to_html_bytes(report)
        dl2.download_button(
            "⬇ HTML", html_bytes or b"", disabled=html_bytes is None,
            file_name=f"{invoice_id}.html", mime="text/html",
            key=f"rev_html_{invoice_id}", use_container_width=True,
        )

    return report
