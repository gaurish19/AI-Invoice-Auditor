CREATE TABLE IF NOT EXISTS audit.revalidation_history (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID REFERENCES audit.invoice_audit(invoice_id),
    run_id UUID NOT NULL,
    iteration INTEGER NOT NULL,
    triggered_by VARCHAR(32),
    previous_validation_status VARCHAR(32),
    previous_recommendation VARCHAR(32),
    new_validation_status VARCHAR(32),
    new_recommendation VARCHAR(32),
    discrepancies_before JSONB,
    discrepancies_after JSONB,
    reason_before TEXT,
    reason_after TEXT,
    auto_verified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_revalidation_history_invoice
    ON audit.revalidation_history(invoice_id, created_at DESC);