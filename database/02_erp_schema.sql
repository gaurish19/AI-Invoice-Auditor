CREATE TABLE erp.vendors (
    vendor_id VARCHAR(64) PRIMARY KEY,
    vendor_name VARCHAR(255) NOT NULL,
    country VARCHAR(100),
    default_currency CHAR(3) NOT NULL
);

CREATE TABLE erp.purchase_orders (
    po_number VARCHAR(64) PRIMARY KEY,
    vendor_id VARCHAR(64) NOT NULL REFERENCES erp.vendors(vendor_id),
    currency CHAR(3) NOT NULL,
    status VARCHAR(32) DEFAULT 'open'
);

CREATE TABLE erp.po_line_items (
    id BIGSERIAL PRIMARY KEY,
    po_number VARCHAR(64) NOT NULL REFERENCES erp.purchase_orders(po_number),
    sku_code VARCHAR(64) NOT NULL,
    description TEXT,
    quantity NUMERIC(12,3) NOT NULL,
    unit_price NUMERIC(14,4) NOT NULL
);

CREATE TABLE erp.sku_master (
    sku_code VARCHAR(64) PRIMARY KEY,
    category VARCHAR(64),
    unit_of_measure VARCHAR(32),
    gst_rate NUMERIC(5,2)
);

INSERT INTO erp.vendors (vendor_id, vendor_name, country, default_currency) VALUES
    ('VEND-001', 'Global Logistics Ltd', 'UK', 'USD'),
    ('VEND-002', 'BlueOcean Transport Co.', 'USA', 'USD'),
    ('VEND-003', 'Transporte Ibérico S.A.', 'Spain', 'EUR'),
    ('VEND-004', 'HafenLogistik GmbH', 'Germany', 'EUR'),
    ('VEND-005', 'SwiftMove Couriers', 'USA', 'USD'),
    ('VEND-006', 'OceanFreight Pvt Ltd', 'India', 'INR');

INSERT INTO erp.sku_master (sku_code, category, unit_of_measure, gst_rate) VALUES
    ('SKU-001', 'Packaging', 'roll', 10),
    ('SKU-002', 'Safety', 'pair', 10),
    ('SKU-003', 'Safety', 'piece', 10),
    ('SKU-101', 'Logistics', 'piece', 10),
    ('SKU-201', 'Packaging', 'box', 10),
    ('SKU-202', 'Packaging', 'label', 10),
    ('SKU-301', 'Transport', 'crate', 10),
    ('SKU-302', 'Safety', 'vest', 10),
    ('SKU-401', 'Charges', 'service', 10),
    ('SKU-402', 'Packaging', 'box', 10),
    ('SKU-501', 'Transport', 'service', 10);

INSERT INTO erp.purchase_orders (po_number, vendor_id, currency) VALUES
    ('PO-1001', 'VEND-001', 'USD'),
    ('PO-1002', 'VEND-002', 'USD'),
    ('PO-1003', 'VEND-003', 'EUR'),
    ('PO-1004', 'VEND-004', 'EUR'),
    ('PO-1005', 'VEND-005', 'USD'),
    ('PO-1006', 'VEND-006', 'INR');

INSERT INTO erp.po_line_items (po_number, sku_code, description, quantity, unit_price) VALUES
    ('PO-1001', 'SKU-001', 'Pallet Wrapping Film', 50, 12.00),
    ('PO-1001', 'SKU-002', 'Industrial Gloves', 120, 3.00),
    ('PO-1001', 'SKU-003', 'Safety Helmets', 30, 15.00),
    ('PO-1002', 'SKU-101', 'Container Seals', 200, 1.25),
    ('PO-1003', 'SKU-201', 'Cajas de carton', 100, 2.50),
    ('PO-1003', 'SKU-202', 'Etiquetas adhesivas', 300, 0.30),
    ('PO-1004', 'SKU-301', 'Transportkisten', 40, 25.00),
    ('PO-1004', 'SKU-302', 'Sicherheitswesten', 60, 10.00),
    ('PO-1005', 'SKU-401', 'Fuel Surcharge', 1, 120.00),
    ('PO-1005', 'SKU-402', 'Express Delivery Boxes', 25, 4.50),
    ('PO-1006', 'SKU-501', 'Container Transport', 5, 8000.00);

