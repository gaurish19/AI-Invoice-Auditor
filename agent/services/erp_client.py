import os
import requests

_ERP_HOST = os.environ.get("MOCK_ERP_HOST", "mock-erp")
_ERP_PORT = os.environ.get("MOCK_ERP_PORT", "8000")
ERP_BASE_URL = f"http://{_ERP_HOST}:{_ERP_PORT}"

def get_purchase_order(po_number: str) -> dict | None:
    resp = requests.get(f"{ERP_BASE_URL}/po/{po_number}", timeout=5)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()

def get_vendor(vendor_id: str) -> dict | None:
    resp = requests.get(f"{ERP_BASE_URL}/vendor/{vendor_id}", timeout=5)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()

def get_sku(sku_code: str) -> dict | None:
    resp = requests.get(f"{ERP_BASE_URL}/sku/{sku_code}", timeout=5)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()