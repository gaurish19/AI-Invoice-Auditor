from pydantic import BaseModel

# Field names match the erp.* column names exactly (no aliasing) so asyncpg's
# dict(row) validates directly; nullability mirrors the 02_erp_schema.sql DDL.


class Vendor(BaseModel):
    vendor_id: str
    vendor_name: str
    country: str | None = None
    default_currency: str


class Sku(BaseModel):
    sku_code: str
    category: str | None = None
    unit_of_measure: str | None = None
    gst_rate: float | None = None


class POLineItem(BaseModel):
    sku_code: str
    quantity: float
    unit_price: float


class PurchaseOrder(BaseModel):
    po_number: str
    vendor_id: str
    currency: str
    status: str | None = None
    line_items: list[POLineItem]
