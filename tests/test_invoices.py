"""Tests use fixed OCR text, so they do not depend on Tesseract being installed."""
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
from extract import extract_fields
from main import process_text

GOOD_TEXT = """
TAX INVOICE
Vendor: Acme Traders Pvt. Ltd.
Invoice No: INV-101
Invoice Date: 15/04/2026
Currency: INR
Subtotal: 1,000.00
Tax (18%): 180.00
Total: 1,180.00
"""


def fresh_db():
    return db.connect(":memory:")


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_valid_invoice_fields_are_normalized_and_saved():
    fields, reasons = extract_fields(GOOD_TEXT)
    assert reasons == []
    assert fields == {
        "invoice_number": "INV-101",
        "vendor": "Acme Traders Pvt. Ltd.",
        "invoice_date": "2026-04-15",
        "currency": "INR",
        "subtotal": Decimal("1000.00"),
        "tax": Decimal("180.00"),  # the "18%" rate is ignored, not read as the amount
        "total": Decimal("1180.00"),
    }

    conn = fresh_db()
    record = process_text(conn, "invoice-101.png", GOOD_TEXT)
    assert record["status"] == "valid"
    assert record["db_action"] == "inserted"
    assert conn.execute("SELECT total_paise FROM invoices").fetchone()[0] == 118000


def test_repeated_import_and_duplicate_scan_do_not_duplicate_invoice():
    conn = fresh_db()
    # A second scan of the same invoice, with slightly different OCR of the vendor name.
    copy_text = GOOD_TEXT.replace("Acme Traders Pvt. Ltd.", "ACME TRADERS PVT LTD")

    first = process_text(conn, "invoice-101.png", GOOD_TEXT)
    second = process_text(conn, "invoice-101-copy.png", copy_text)
    assert (first["db_action"], second["db_action"]) == ("inserted", "duplicate")

    # Run the whole thing again, as if the CLI was run twice on the same folder.
    process_text(conn, "invoice-101.png", GOOD_TEXT)
    process_text(conn, "invoice-101-copy.png", copy_text)

    assert count(conn, "invoices") == 1
    sources = [r[0] for r in conn.execute("SELECT source_file FROM invoice_sources ORDER BY source_file")]
    assert sources == ["invoice-101-copy.png", "invoice-101.png"]  # both scans traceable


def test_same_key_with_different_amounts_is_flagged_not_overwritten():
    conn = fresh_db()
    process_text(conn, "invoice-101.png", GOOD_TEXT)
    altered = GOOD_TEXT.replace("1,000.00", "900.00").replace("1,180.00", "1,080.00")

    record = process_text(conn, "invoice-101-fake.png", altered)
    assert record["status"] == "needs_review"
    assert record["db_action"] == "conflict"
    assert conn.execute("SELECT total_paise FROM invoices").fetchone()[0] == 118000


def test_incomplete_and_ambiguous_invoice_goes_to_review():
    # Same shape as the real invoice-103-review.png: no date, unreadable total, plus no currency line.
    text = """
    SYNTHETIC TEST INVOICE
    Invoice: TNM-103
    Vendor: Gamma Paper Co
    Date: [not supplied]
    Subtotal: 1000.00
    Tax: 180.00
    Total: 11?0.00
    """
    conn = fresh_db()
    record = process_text(conn, "invoice-103-review.png", text)

    assert record["status"] == "needs_review"
    assert record["db_action"] is None
    reasons = " | ".join(record["review_reasons"])
    assert "invoice_date: unreadable date '[not supplied]'" in reasons
    assert "total: unreadable amount '11?0.00'" in reasons   # not guessed as 1180.00
    assert "currency: missing" in reasons
    assert record["fields"]["total"] is None
    assert count(conn, "invoices") == 0                      # nothing guessed into the database


def test_amount_mismatch_goes_to_review():
    text = GOOD_TEXT.replace("Total: 1,180.00", "Total: 1,190.00")
    record = process_text(fresh_db(), "x.png", text)
    assert record["review_reasons"] == ["amounts: subtotal 1000.00 + tax 180.00 = 1180.00, but total is 1190.00"]


def test_schema_rejects_inconsistent_amounts_even_if_code_has_a_bug():
    conn = fresh_db()
    try:
        conn.execute(
            "INSERT INTO invoices (vendor_key, invoice_number, vendor, invoice_date, currency, "
            "subtotal_paise, tax_paise, total_paise) VALUES ('x', '1', 'X', '2026-01-01', 'INR', 100, 18, 999)"
        )
        raise AssertionError("CHECK constraint did not fire")
    except sqlite3.IntegrityError:
        pass
