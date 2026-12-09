from datetime import date

CURRENCIES = {"EUR", "USD", "GBP"}
PAYMENT_TERMS = {"NET15", "NET30", "NET60", "PREPAID"}


class ValidationError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_order(event: dict) -> None:
    errors: list[str] = []
    if not isinstance(event, dict):
        raise ValidationError(["event must be a JSON object"])
    for field in ("order_id", "customer_id", "currency", "payment_terms", "order_date", "lines"):
        if field not in event:
            errors.append(f"missing field: {field}")
    if errors:
        raise ValidationError(errors)
    if not isinstance(event["order_id"], str) or not event["order_id"].strip():
        errors.append("order_id must be a non-empty string")
    if event["currency"] not in CURRENCIES:
        errors.append(f"unsupported currency: {event['currency']}")
    if event["payment_terms"] not in PAYMENT_TERMS:
        errors.append(f"unsupported payment_terms: {event['payment_terms']}")
    try:
        date.fromisoformat(event["order_date"])
    except (TypeError, ValueError):
        errors.append("order_date must be ISO format YYYY-MM-DD")
    lines = event["lines"]
    if not isinstance(lines, list) or not lines:
        errors.append("lines must be a non-empty list")
    else:
        for i, line in enumerate(lines):
            if not isinstance(line, dict):
                errors.append(f"line {i}: must be an object")
                continue
            if not line.get("sku"):
                errors.append(f"line {i}: missing sku")
            q = line.get("quantity")
            if not isinstance(q, int) or isinstance(q, bool) or q <= 0:
                errors.append(f"line {i}: quantity must be a positive integer")
            p = line.get("unit_price")
            if not isinstance(p, (int, float)) or isinstance(p, bool) or p < 0:
                errors.append(f"line {i}: unit_price must be a number >= 0")
    if errors:
        raise ValidationError(errors)
