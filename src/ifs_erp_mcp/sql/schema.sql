-- Demo schema loosely mirroring IFS Cloud entities.
-- Table and column names follow IFS conventions (CONTRACT = site, OBJSTATE = status).
-- All data is fictional.

CREATE TABLE IF NOT EXISTS site (
    contract        TEXT PRIMARY KEY,          -- IFS "Site" (CONTRACT)
    description     TEXT NOT NULL,
    country_code    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_info (
    customer_id     TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    country_code    TEXT NOT NULL,
    contact_email   TEXT,                      -- PII: masked by guardrails
    contact_phone   TEXT                       -- PII: masked by guardrails
);

CREATE TABLE IF NOT EXISTS supplier_info (
    supplier_id     TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    country_code    TEXT NOT NULL,
    contact_email   TEXT                       -- PII: masked by guardrails
);

CREATE TABLE IF NOT EXISTS inventory_part (
    part_no         TEXT NOT NULL,
    contract        TEXT NOT NULL REFERENCES site(contract),
    description     TEXT NOT NULL,
    unit_meas       TEXT NOT NULL,
    unit_cost       REAL NOT NULL,
    safety_stock    REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (part_no, contract)
);

CREATE TABLE IF NOT EXISTS inventory_part_in_stock (
    part_no         TEXT NOT NULL,
    contract        TEXT NOT NULL,
    location_no     TEXT NOT NULL,
    qty_onhand      REAL NOT NULL,
    qty_reserved    REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (part_no, contract, location_no),
    FOREIGN KEY (part_no, contract) REFERENCES inventory_part(part_no, contract)
);

CREATE TABLE IF NOT EXISTS customer_order (
    order_no        TEXT PRIMARY KEY,
    customer_id     TEXT NOT NULL REFERENCES customer_info(customer_id),
    contract        TEXT NOT NULL REFERENCES site(contract),
    objstate        TEXT NOT NULL CHECK (objstate IN
                        ('Planned', 'Released', 'Reserved', 'PartiallyDelivered',
                         'Delivered', 'Invoiced', 'Cancelled')),
    date_entered    TEXT NOT NULL,             -- ISO date
    wanted_delivery_date TEXT NOT NULL,        -- ISO date
    currency_code   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_order_line (
    order_no        TEXT NOT NULL REFERENCES customer_order(order_no),
    line_no         INTEGER NOT NULL,
    part_no         TEXT NOT NULL,
    buy_qty_due     REAL NOT NULL,
    sale_unit_price REAL NOT NULL,
    PRIMARY KEY (order_no, line_no)
);

CREATE TABLE IF NOT EXISTS purchase_order (
    order_no        TEXT PRIMARY KEY,
    supplier_id     TEXT NOT NULL REFERENCES supplier_info(supplier_id),
    contract        TEXT NOT NULL REFERENCES site(contract),
    objstate        TEXT NOT NULL CHECK (objstate IN
                        ('Planned', 'Released', 'Confirmed', 'Arrived', 'Closed', 'Cancelled')),
    order_date      TEXT NOT NULL,
    currency_code   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_order_line (
    order_no        TEXT NOT NULL REFERENCES purchase_order(order_no),
    line_no         INTEGER NOT NULL,
    part_no         TEXT NOT NULL,
    buy_qty_due     REAL NOT NULL,
    buy_unit_price  REAL NOT NULL,
    planned_receipt_date TEXT NOT NULL,
    arrival_date    TEXT,                      -- NULL until received
    PRIMARY KEY (order_no, line_no)
);

CREATE INDEX IF NOT EXISTS ix_co_customer ON customer_order(customer_id);
CREATE INDEX IF NOT EXISTS ix_co_state ON customer_order(objstate);
CREATE INDEX IF NOT EXISTS ix_po_supplier ON purchase_order(supplier_id);
