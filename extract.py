"""Turn raw OCR text into invoice fields.

Rule: never guess. If a value is missing, unreadable or could mean two things,
we leave it as None and add a human-readable reason instead.
"""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

FIELDS = ["invoice_number", "vendor", "invoice_date", "currency", "subtotal", "tax", "total"]
AMOUNT_FIELDS = {"subtotal", "tax", "total"}

# One pattern per field, matched at the START of an OCR line ("Label: value").
# Order matters: the first pattern that matches a line wins, so the more
# specific labels ("Invoice Date", "Subtotal") come before the generic ones.
# (?![a-z]) stops "Tax" from matching "Taxable", "Total" from matching "Totals" etc.
LABEL_PATTERNS = [
    ("invoice_date", r"(?:invoice\s*)?date"),
    ("invoice_number", r"invoice\s*(?:no\.?|number|num|#)?"),
    ("vendor", r"vendor|supplier|seller|billed\s*by|from"),
    ("currency", r"currency"),
    ("subtotal", r"sub\s*-?\s*total"),
    ("tax", r"tax|gst|vat"),
    ("total", r"(?:grand\s*)?total|amount\s*due"),
]
LINE_REGEXES = [
    (field, re.compile(rf"^\s*(?:{label})(?![a-z])\s*[:#\-]?\s*(.*)$", re.IGNORECASE))
    for field, label in LABEL_PATTERNS
]

KNOWN_CURRENCIES = {"INR", "USD", "EUR", "GBP"}
CURRENCY_SYMBOLS = {"₹": "INR", "RS": "INR", "RS.": "INR", "$": "USD", "€": "EUR", "£": "GBP"}

# Every date format we accept. Numeric dates are read DAY-first (Indian
# convention, e.g. 01/10/2026 = 1 October). Month-first (US) is NOT accepted.
# If two formats ever give different dates for one string, we flag it as ambiguous.
DATE_FORMATS = [
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
    "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y",
]

# A clean amount: digits, optional thousands commas, up to 2 decimals. "1,416.59" ok, "11?0.00" not.
AMOUNT_RE = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")


def parse_amount(text):
    """'Rs. 1,234.50 (18%)' -> Decimal('1234.50'). Raises ValueError if unclear."""
    cleaned = re.sub(r"\(?\d+(?:\.\d+)?\s*%\)?", "", text)  # drop tax rates like "(18%)"
    cleaned = re.sub(r"(?i)\b(?:INR|USD|EUR|GBP|RS)\b\.?|[₹$€£]", "", cleaned).strip(" :")
    if not AMOUNT_RE.fullmatch(cleaned):
        raise ValueError(f"unreadable amount {text.strip()!r}")
    try:
        return Decimal(cleaned.replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"unreadable amount {text.strip()!r}")


def parse_date(text):
    """Return an ISO date string 'YYYY-MM-DD'. Raises ValueError if unreadable or ambiguous."""
    text = text.strip().rstrip(".")
    found = set()
    for fmt in DATE_FORMATS:
        try:
            found.add(datetime.strptime(text, fmt).date())
        except ValueError:
            pass
    if not found:
        raise ValueError(f"unreadable date {text!r}")
    if len(found) > 1:
        options = " or ".join(sorted(d.isoformat() for d in found))
        raise ValueError(f"ambiguous date {text!r} (could be {options})")
    return found.pop().isoformat()


def parse_currency(text):
    token = text.strip().upper()
    if token in KNOWN_CURRENCIES:
        return token
    if token in CURRENCY_SYMBOLS:
        return CURRENCY_SYMBOLS[token]
    raise ValueError(f"unknown currency {text.strip()!r}")


def normalize(field, raw):
    """Convert one raw string into its clean form for that field."""
    if field in AMOUNT_FIELDS:
        return parse_amount(raw)
    if field == "invoice_date":
        return parse_date(raw)
    if field == "currency":
        return parse_currency(raw)
    return " ".join(raw.split())  # invoice_number / vendor: just tidy whitespace


def currency_from_amounts(raw_values):
    """If there is no 'Currency:' line, look for a currency written next to the amounts."""
    codes = set()
    for field in AMOUNT_FIELDS:
        for raw in raw_values.get(field, []):
            upper = raw.upper()
            codes.update(code for code in KNOWN_CURRENCIES if code in upper)
            codes.update(code for sym, code in CURRENCY_SYMBOLS.items() if sym in upper)
    return codes


def extract_fields(ocr_text):
    """Return (fields, reasons).

    fields  -> dict with every name in FIELDS; value is None when we could not trust it.
    reasons -> list of strings explaining every None (and anything else odd).
    """
    raw_values = {field: [] for field in FIELDS}
    for line in ocr_text.splitlines():
        for field, regex in LINE_REGEXES:
            match = regex.match(line)
            if match:
                value = match.group(1).strip()
                # Amount lines must contain a digit, so a "TAX INVOICE" title is not read as the tax.
                if value and (field not in AMOUNT_FIELDS or re.search(r"\d", value)):
                    raw_values[field].append(value)
                break

    fields, reasons = {}, []
    for field in FIELDS:
        values = set()
        for raw in raw_values[field]:
            try:
                values.add(normalize(field, raw))
            except ValueError as error:
                reasons.append(f"{field}: {error}")
        if len(values) > 1:
            reasons.append(f"{field}: conflicting values {sorted(map(str, values))}")
        fields[field] = values.pop() if len(values) == 1 else None

    if fields["currency"] is None and not raw_values["currency"]:
        codes = currency_from_amounts(raw_values)
        if len(codes) == 1:
            fields["currency"] = codes.pop()
        elif len(codes) > 1:
            reasons.append(f"currency: amounts mention several currencies {sorted(codes)}")

    return fields, reasons
