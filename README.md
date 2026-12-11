# Invoice digitization CLI

OCR a folder of invoice images → extract and validate fields → store valid invoices in SQLite → write a JSON review report.

## Setup (Windows)

1. Python 3.10+ (developed on 3.12).
2. Install Tesseract OCR (free):
   - Download the installer from https://github.com/UB-Mannheim/tesseract/wiki and install it with the defaults.
   - It goes to `C:\Program Files\Tesseract-OCR\tesseract.exe`, which the code finds automatically.
     If you installed it somewhere else, set `TESSERACT_CMD` to the full path of `tesseract.exe`.
   - Check it with `"C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs`; it must list `eng`.
     If it lists nothing (this happened with a silent `/S` install), download
     [eng.traineddata](https://github.com/tesseract-ocr/tessdata_fast/raw/main/eng.traineddata) and either
     copy it into `C:\Program Files\Tesseract-OCR\tessdata\` or put it in any folder and set `TESSDATA_PREFIX` to that folder.
   - Linux: `sudo apt install tesseract-ocr`. macOS: `brew install tesseract`.
3. Install the Python packages:
   ```
   py -m pip install -r requirements.txt
   ```

## Run

Put the four images in `invoices/`, then:

```
py main.py invoices --db invoices.db --out output
```

Output:
- `output/report.json`: one entry per image with `status` (`valid` / `needs_review` / `error`), `db_action`, `review_reasons`, extracted `fields` and `source_file`.
- `output/ocr/<image name>.txt`: the raw OCR text for each image.
- `invoices.db`: the SQLite database (schema in `schema.sql`).

Running the command again on the same folder is safe: it adds no new rows.

### Results on the supplied images (see `sample_output/`)

```
valid         inserted   invoice-101-copy.png
valid         duplicate  invoice-101.png
valid         inserted   invoice-102.png
needs_review  -          invoice-103-review.png
```

The second run reports `duplicate` for all three valid files and inserts nothing (`sample_output/run2_console.txt`).
The database holds 2 invoices and 3 source links: invoice TNM-101 is linked to both of its scans.

Invoice 103 goes to review with two reasons:
- `invoice_date: unreadable date '[not supplied]'`
- `amounts: subtotal 1000.00 + tax 180.00 = 1180.00, but total is 1170.00`

Note: the image shows `Total: 11?0.00`, but Tesseract read it as `1170.00`. **The OCR engine itself guessed the
unclear digit.** The subtotal + tax = total check is what caught it. This is why the arithmetic check matters,
and why raw OCR output should never be trusted on its own. If OCR keeps the `?`, the amount parser rejects it
as `unreadable amount '11?0.00'` (covered by a test).

Files are processed in alphabetical order, so `invoice-101-copy.png` is the one inserted first and its
vendor spelling (`ACME OFFICE SUPPLIES`) is the one stored. Both scans are linked either way.

Check the database:
```
py -c "import sqlite3; c=sqlite3.connect('invoices.db'); [print(r) for r in c.execute('SELECT i.invoice_number, i.vendor, i.total_paise, s.source_file FROM invoices i JOIN invoice_sources s ON s.invoice_id=i.id')]"
```

## Test

```
py -m pytest -v
```

The tests use fixed OCR text, so Tesseract is not needed to run them.

| Test | What it proves |
|---|---|
| `test_valid_invoice_fields_are_normalized_and_saved` | Field extraction, date/amount normalization, storage in paise |
| `test_repeated_import_and_duplicate_scan_do_not_duplicate_invoice` | A duplicate scan plus a second run still give 1 invoice, and both scans stay traceable |
| `test_same_key_with_different_amounts_is_flagged_not_overwritten` | Same invoice number but different data goes to review and does not overwrite the stored invoice |
| `test_incomplete_and_ambiguous_invoice_goes_to_review` | Missing date, an unreadable total (`11?0.00`) and missing currency are reported with reasons, and nothing is saved or guessed |
| `test_amount_mismatch_goes_to_review` | subtotal + tax ≠ total is reported with the exact numbers |
| `test_schema_rejects_inconsistent_amounts_even_if_code_has_a_bug` | The database CHECK constraint is a second line of defence |

## How it works

| File | Job |
|---|---|
| `main.py` | CLI. Loops over the images, catches errors per file, writes the report |
| `ocr.py` | Runs Tesseract on one image |
| `extract.py` | Reads `Label: value` lines from the OCR text and normalizes dates, amounts and currency. Never guesses |
| `validate.py` | Checks that required fields are present and that subtotal + tax = total |
| `db.py` + `schema.sql` | SQLite storage, duplicate handling, source traceability |

### Key decisions

- **Money** is parsed with `Decimal` and stored as integer paise (`total_paise`). Floats are never used.
- **Dates** are stored as ISO `YYYY-MM-DD`. Numeric dates are read day-first (`01/10/2026` = 1 October 2026), the Indian convention. The supplied copy of invoice 101 confirms this: it matches the original's `2026-10-01`. Text that is not a date, such as `[not supplied]`, is sent to review.
- **Duplicate key: `(vendor_key, invoice_number)`.** Invoice numbers are unique per vendor, not across vendors. `vendor_key` is the vendor name lower-cased with spaces and punctuation removed, so small OCR differences between two scans ("Acme Ltd." vs "ACME LTD") still match. File hashes were not used because a second scan of the same paper invoice has different bytes.
- **Traceability:** every scan that produced a valid invoice gets a row in `invoice_sources`, duplicate scans included, together with its raw OCR text. `UNIQUE(invoice_id, source_file)` stops a re-run from adding the same link twice.
- **Conflicts:** if a scan has the same key but different amounts or date, it is *not* saved and goes to `needs_review`. The first stored version is never silently overwritten.
- **needs_review records are not stored in the database.** They appear in the report with reasons, as the brief asks.
- **Errors:** each image is processed inside `try/except`, so one broken file is reported as `status: "error"` and the rest still run.

## Assumptions

- Invoices are printed in a `Label: value` layout, one field per line (Invoice No, Vendor, Date, Currency, Subtotal, Tax, Total). The label spellings accepted are listed in `LABEL_PATTERNS` in `extract.py`.
- If there is no `Currency:` line, the currency is taken from a code or symbol written next to the amounts (INR, ₹, Rs, $, …), but only when exactly one currency appears.
- Supported currencies: INR, USD, EUR, GBP. Amounts have at most 2 decimal places.
- US month-first dates (`10/01/2026` meaning 1 October) are not supported. They would be read as 10 January.

## Limitations

- The extraction is rule-based. A very different layout (tables, labels on a different line from their values) needs new patterns.
- OCR mistakes such as `O` read instead of `0` are not corrected automatically. They usually fail validation and go to review, which is the intended outcome.
- SQLite with a single writer. Fine for a CLI, but not for many concurrent importers.
- No database migration tool. `schema.sql` uses `CREATE TABLE IF NOT EXISTS`. A real project would use Alembic or numbered migration files.

## Where human correction and retries would go

- **Human correction:** a reviewer edits the `fields` of a `needs_review` entry (or the OCR text), and a small `py main.py --apply-corrections corrections.json` command sends the corrected fields through `validate()` and `db.save_invoice()`. The same rules then apply to human input too. The hook point is `process_text()` in `main.py`.
- **Retries:** in `process_file()`, retry OCR with different settings (another `--psm` mode, a higher DPI, a binarized image) when the first pass produces missing fields. Transient errors (file locked, Tesseract crash) could be retried 2–3 times before the image is marked `error`.

## Unfinished parts

All required items are done. Not built (out of scope, described above as next steps):
- The human-correction command (`--apply-corrections`) and the OCR retry with different settings.
- A migration tool; `schema.sql` is applied with `CREATE TABLE IF NOT EXISTS`.
- The fixture download links timed out on my network, so `invoices/` contains screenshots of the provided images.

## Time spent

About 2 hours, plus time reviewing and understanding the code.

## AI tool disclosure

I used an AI coding assistant to help write the code, tests and this README. I have reviewed all of it and can explain and modify it in the walkthrough.

## A real Python/database issue I solved

**Database deadlock in certificate generation (CB CRM, FastAPI + PostgreSQL)**

**Problem:** A certificate can only be generated after its Audit and ARC records exist. Different operations
in this workflow accessed the related Audit, ARC and certificate rows in an inconsistent order, so two
transactions could end up waiting on each other (a deadlock), and certificate generation could fail.

**My work:** I traced the workflow dependencies to find where the access order differed. I then corrected
the execution order and the database access flow so that every operation touches the records in the same
order. Certificate generation now runs only after the required Audit and ARC records are committed. I tested
the fix, then repeated the tests to confirm the deadlock no longer occurred and the workflow ran correctly.

**Team's work:** My senior identified and reported the issue and assigned it to me for investigation and resolution.
