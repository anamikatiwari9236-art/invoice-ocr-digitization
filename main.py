"""CLI: OCR a folder of invoice images -> validate -> SQLite -> JSON report.

Usage:
    py main.py invoices --db invoices.db --out output
"""
import argparse
import json
from pathlib import Path

import db
from extract import extract_fields
from validate import validate

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def process_text(conn, source_file, raw_text):
    """Everything after OCR. Kept separate so tests can pass fixed OCR text."""
    fields, extraction_reasons = extract_fields(raw_text)
    reasons = validate(fields, extraction_reasons)
    db_action = None

    if not reasons:
        db_action, reasons = db.save_invoice(conn, fields, source_file, raw_text)

    return {
        "source_file": source_file,
        "status": "needs_review" if reasons else "valid",
        "db_action": db_action,  # inserted / duplicate / conflict / None (not saved)
        "review_reasons": reasons,
        "fields": {name: (str(value) if value is not None else None) for name, value in fields.items()},
    }


def process_file(conn, image_path, ocr_dir):
    from ocr import ocr_image  # imported here so tests never need Tesseract installed

    raw_text = ocr_image(image_path)
    (ocr_dir / f"{image_path.name}.txt").write_text(raw_text, encoding="utf-8")
    return process_text(conn, image_path.name, raw_text)


def run(input_dir, db_path, out_dir):
    ocr_dir = out_dir / "ocr"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(db_path)

    records = []
    for image_path in sorted(p for p in input_dir.iterdir() if p.suffix.lower() in IMAGE_TYPES):
        try:
            record = process_file(conn, image_path, ocr_dir)
        except Exception as error:  # one bad image must not stop the rest
            record = {"source_file": image_path.name, "status": "error", "db_action": None,
                      "review_reasons": [f"processing failed: {type(error).__name__}: {error}"],
                      "fields": None}
        records.append(record)
        print(f"{record['status']:<13} {record['db_action'] or '-':<10} {image_path.name}")

    report_path = out_dir / "report.json"
    report_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    conn.close()
    print(f"\nReport: {report_path}\nDatabase: {db_path}")
    return records


def main():
    parser = argparse.ArgumentParser(description="Digitize invoice images into SQLite.")
    parser.add_argument("input_dir", type=Path, help="folder containing invoice images")
    parser.add_argument("--db", type=Path, default=Path("invoices.db"))
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()
    run(args.input_dir, args.db, args.out)


if __name__ == "__main__":
    main()
