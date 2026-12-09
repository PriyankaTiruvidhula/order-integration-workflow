def to_cents(amount: float) -> int:
    return int(round(amount * 100))


def transform_order(event: dict) -> dict:
    lines = [
        {
            "sku": line["sku"],
            "quantity": line["quantity"],
            "unit_price_cents": to_cents(line["unit_price"]),
            "line_total_cents": line["quantity"] * to_cents(line["unit_price"]),
        }
        for line in event["lines"]
    ]
    return {
        "externalId": event["order_id"].strip(),
        "customer": event["customer_id"],
        "currency": event["currency"],
        "paymentTerms": event["payment_terms"],
        "orderDate": event["order_date"],
        "lines": lines,
        "totalCents": sum(l["line_total_cents"] for l in lines),
    }
