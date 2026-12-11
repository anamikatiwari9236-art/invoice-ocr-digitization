"""SQLite storage. Safe to run many times: re-imports never create duplicates."""
import re
import sqlite3
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    return conn


def vendor_key(vendor):
    """'Acme Traders Pvt. Ltd.' -> 'acmetraderspvtltd'"""
    return re.sub(r"[^a-z0-9]", "", vendor.lower())


def to_paise(amount):
    return int(amount * 100)  # amount is a Decimal with 2 places, so this is exact


def save_invoice(conn, fields, source_file, raw_text):
    """Insert the invoice (if new) and link this scan to it.

    Returns (action, reasons):
      "inserted"  - new invoice row created
      "duplicate" - invoice already existed with identical data; scan linked to it
      "conflict"  - same vendor + number but different data; NOT saved, needs review
    """
    key = vendor_key(fields["vendor"])
    row = (fields["invoice_date"], fields["currency"],
           to_paise(fields["subtotal"]), to_paise(fields["tax"]), to_paise(fields["total"]))

    with conn:  # one transaction: invoice + source link succeed or fail together
        existing = conn.execute(
            "SELECT id, invoice_date, currency, subtotal_paise, tax_paise, total_paise "
            "FROM invoices WHERE vendor_key = ? AND invoice_number = ?",
            (key, fields["invoice_number"]),
        ).fetchone()

        if existing is None:
            invoice_id = conn.execute(
                "INSERT INTO invoices (vendor_key, invoice_number, vendor, invoice_date, currency, "
                "subtotal_paise, tax_paise, total_paise) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, fields["invoice_number"], fields["vendor"], *row),
            ).lastrowid
            action = "inserted"
        elif tuple(existing[1:]) != row:
            return "conflict", [
                f"duplicate key: invoice {fields['invoice_number']} from {fields['vendor']} "
                f"already stored (id {existing[0]}) with different data"
            ]
        else:
            invoice_id, action = existing[0], "duplicate"

        # INSERT OR IGNORE: re-running on the same file does not add a second link.
        conn.execute(
            "INSERT OR IGNORE INTO invoice_sources (invoice_id, source_file, raw_text) VALUES (?, ?, ?)",
            (invoice_id, source_file, raw_text),
        )
    return action, []
