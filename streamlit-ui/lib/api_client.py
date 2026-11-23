"""Thin wrapper around the agent FastAPI service (agent/main.py).

Every call returns a plain dict with an added "ok" flag so tab modules can
branch on success/failure without repeating requests/try-except boilerplate.
"""

import os

import requests

AGENT_HOST = os.environ.get("AGENT_HOST", "agent")
AGENT_PORT = os.environ.get("AGENT_PORT", "8000")
AGENT_URL = f"http://{AGENT_HOST}:{AGENT_PORT}"


def _result(resp: requests.Response) -> dict:
    if resp.ok:
        try:
            data = resp.json()
        except ValueError:
            data = {}
        data["ok"] = True
        return data
    return {"ok": False, "error": resp.text, "status_code": resp.status_code}


def check_health() -> bool:
    try:
        resp = requests.get(f"{AGENT_URL}/health", timeout=3)
        return resp.ok
    except requests.RequestException:
        return False


def submit_feedback(
    invoice_id: str,
    field_name: str,
    corrected_value: str,
    corrected_by: str,
    original_value: str | None = None,
) -> dict:
    try:
        resp = requests.post(
            f"{AGENT_URL}/feedback",
            json={
                "invoice_id": invoice_id,
                "field_name": field_name,
                "original_value": original_value,
                "corrected_value": corrected_value,
                "corrected_by": corrected_by,
            },
            timeout=10,
        )
        return _result(resp)
    except requests.RequestException as exc:
        return {"ok": False, "error": str(exc)}


def revalidate(invoice_id: str, triggered_by: str = "manual_revalidate") -> dict:
    try:
        resp = requests.post(
            f"{AGENT_URL}/invoices/{invoice_id}/revalidate",
            params={"triggered_by": triggered_by},
            # The agent now loops the validation/report/reindex pipeline up to
            # MAX_REVALIDATION_ITERATIONS times per call, so allow more headroom
            # than a single pass would need.
            timeout=120,
        )
        return _result(resp)
    except requests.RequestException as exc:
        return {"ok": False, "error": str(exc)}


def ask_question(question: str, invoice_id: str | None = None, thread_id: str | None = None) -> dict:
    try:
        resp = requests.post(
            f"{AGENT_URL}/query",
            json={"question": question, "invoice_id": invoice_id, "thread_id": thread_id},
            timeout=60,
        )
        return _result(resp)
    except requests.RequestException as exc:
        return {"ok": False, "error": str(exc)}


def get_chat_history(thread_id: str) -> dict:
    """Fetches this thread's persisted conversation_history from the agent
    (Postgres-backed, survives agent restarts) so the UI can rebuild the
    visible transcript after a page refresh instead of appearing empty."""
    try:
        resp = requests.get(f"{AGENT_URL}/chat/{thread_id}/history", timeout=10)
        return _result(resp)
    except requests.RequestException as exc:
        return {"ok": False, "error": str(exc), "conversation_history": []}
