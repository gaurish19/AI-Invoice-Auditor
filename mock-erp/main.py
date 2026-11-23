import os
from contextlib import asynccontextmanager
import asyncpg
from fastapi import FastAPI, HTTPException
from models import Vendor, Sku, PurchaseOrder

pool: asyncpg.Pool | None = None

@asynccontextmanager

async def lifespan(app: FastAPI):
    global pool
    dsn = (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}"
    )

    pool = await asyncpg.create_pool(dsn=dsn, min_size=1, max_size=5)
    yield
    await pool.close()

app = FastAPI(title="Mock ERP Service", lifespan=lifespan)
@app.get("/health")

async def health():
    await pool.fetchval("SELECT 1")
    return {"status": "ok"}

@app.get("/vendor/{vendor_id}", response_model=Vendor)  # start/end: added response_model
async def get_vendor(vendor_id: str):
    row = await pool.fetchrow("SELECT * FROM erp.vendors WHERE vendor_id = $1", vendor_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
    return dict(row)

@app.get("/sku/{sku_code}", response_model=Sku)  # start/end: added response_model
async def get_sku(sku_code: str):
    row = await pool.fetchrow("SELECT * FROM erp.sku_master WHERE sku_code = $1", sku_code)
    if row is None:
        raise HTTPException(status_code=404, detail=f"SKU {sku_code} not found")
    return dict(row)

@app.get("/po/{po_number}", response_model=PurchaseOrder)  # start/end: added response_model
async def get_purchase_order(po_number: str):
    po_row = await pool.fetchrow(
        "SELECT * FROM erp.purchase_orders WHERE po_number = $1", po_number
    )
    if po_row is None:
        raise HTTPException(status_code=404, detail=f"Purchase order {po_number} not found")

    line_rows = await pool.fetch(
        "SELECT sku_code, quantity, unit_price FROM erp.po_line_items WHERE po_number = $1",
        po_number,
    )
    return {**dict(po_row), "line_items": [dict(row) for row in line_rows]}