"""Business rules an invoice must pass before it can go into the database."""
from extract import FIELDS


def validate(fields, extraction_reasons):
    """Return a list of review reasons. Empty list = the invoice is valid."""
    reasons = list(extraction_reasons)

    for field in FIELDS:
        if fields.get(field) is None and not any(r.startswith(f"{field}:") for r in reasons):
            reasons.append(f"{field}: missing")

    subtotal, tax, total = fields.get("subtotal"), fields.get("tax"), fields.get("total")
    if None not in (subtotal, tax, total) and subtotal + tax != total:
        reasons.append(f"amounts: subtotal {subtotal} + tax {tax} = {subtotal + tax}, but total is {total}")

    return reasons
