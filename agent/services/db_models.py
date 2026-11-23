from sqlalchemy import Column, String, Text, Numeric, Date, TIMESTAMP, Integer, BigInteger, ForeignKey, Boolean
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import declarative_base
from sqlalchemy.sql import func

Base = declarative_base()


class InvoiceAudit(Base):
    __tablename__ = "invoice_audit"
    __table_args__ = {"schema": "audit"}

    invoice_id = Column(UUID(as_uuid=False), primary_key=True)
    file_path = Column(String(512))
    file_checksum = Column(String(64), unique=True)
    extraction_method = Column(String(32))
    raw_extracted_text = Column(Text)
    translated_text = Column(Text)
    source_language = Column(String(8))
    translation_confidence = Column(Numeric(4, 3))
    invoice_number = Column(String(64))
    vendor_name = Column(String(255))
    po_number = Column(String(64))
    invoice_date = Column(Date)
    currency = Column(String(3))
    total_amount = Column(Numeric(14, 2))
    validation_status = Column(String(32))
    recommendation = Column(String(32))
    extracted_raw = Column(JSONB)
    thread_id = Column(String(128))
    processed_at = Column(TIMESTAMP(timezone=True), server_default=func.now())


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"
    __table_args__ = {"schema": "audit"}

    id = Column(BigInteger, primary_key=True)
    invoice_id = Column(UUID(as_uuid=False), ForeignKey("audit.invoice_audit.invoice_id"))
    line_number = Column(Integer)
    item_code = Column(String(64))
    description = Column(Text)
    quantity = Column(Numeric(12, 3))
    unit_price = Column(Numeric(14, 4))
    line_total = Column(Numeric(14, 2))


class Discrepancy(Base):
    __tablename__ = "discrepancies"
    __table_args__ = {"schema": "audit"}

    id = Column(BigInteger, primary_key=True)
    invoice_id = Column(UUID(as_uuid=False), ForeignKey("audit.invoice_audit.invoice_id"))
    field_name = Column(String(64))
    invoice_value = Column(Text)
    erp_value = Column(Text)
    deviation_pct = Column(Numeric(8, 4))
    severity = Column(String(16))
    detected_at = Column(TIMESTAMP(timezone=True), server_default=func.now())


class HumanFeedback(Base):
    __tablename__ = "human_feedback"
    __table_args__ = {"schema": "audit"}

    id = Column(BigInteger, primary_key=True)
    invoice_id = Column(UUID(as_uuid=False), ForeignKey("audit.invoice_audit.invoice_id"))
    field_name = Column(String(64))
    original_value = Column(Text)
    corrected_value = Column(Text)
    corrected_by = Column(String(128))
    corrected_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    revalidated = Column(Boolean, server_default="false")


class RevalidationHistory(Base):
    """One row per loop iteration of /invoices/{id}/revalidate (see main.py).

    Captures why an invoice was previously rejected/flagged and why a later
    pass accepted it, across the bounded data+business validation / reporting
    / reindexing loop.
    """

    __tablename__ = "revalidation_history"
    __table_args__ = {"schema": "audit"}

    id = Column(BigInteger, primary_key=True)
    invoice_id = Column(UUID(as_uuid=False), ForeignKey("audit.invoice_audit.invoice_id"))
    run_id = Column(UUID(as_uuid=False), nullable=False)
    iteration = Column(Integer, nullable=False)
    triggered_by = Column(String(32))
    previous_validation_status = Column(String(32))
    previous_recommendation = Column(String(32))
    new_validation_status = Column(String(32))
    new_recommendation = Column(String(32))
    discrepancies_before = Column(JSONB)
    discrepancies_after = Column(JSONB)
    reason_before = Column(Text)
    reason_after = Column(Text)
    auto_verified = Column(Boolean, server_default="false")
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())