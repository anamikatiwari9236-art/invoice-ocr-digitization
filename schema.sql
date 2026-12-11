-- One row per real-world invoice.
-- Duplicate key: (vendor_key, invoice_number). Invoice numbers are only unique
-- per vendor, so the number alone is not enough. vendor_key is the vendor name
-- lower-cased with punctuation/spaces removed, so "Acme Ltd." and "ACME LTD"
-- from two different scans still count as the same vendor.
CREATE TABLE IF NOT EXISTS invoices (
    id              INTEGER PRIMARY KEY,
    vendor_key      TEXT    NOT NULL,
    invoice_number  TEXT    NOT NULL,
    vendor          TEXT    NOT NULL,
    invoice_date    TEXT    NOT NULL,          -- ISO 8601, YYYY-MM-DD
    currency        TEXT    NOT NULL,          -- ISO 4217, e.g. INR
    subtotal_paise  INTEGER NOT NULL,          -- money as integer minor units, never float
    tax_paise       INTEGER NOT NULL,
    total_paise     INTEGER NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (vendor_key, invoice_number),
    CHECK (subtotal_paise + tax_paise = total_paise)
);

-- One row per scanned file that produced an invoice, including duplicate scans.
-- This is the traceability link: invoice 101 will have two rows here.
CREATE TABLE IF NOT EXISTS invoice_sources (
    id           INTEGER PRIMARY KEY,
    invoice_id   INTEGER NOT NULL REFERENCES invoices(id),
    source_file  TEXT    NOT NULL,
    raw_text     TEXT    NOT NULL,
    imported_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (invoice_id, source_file)
);
