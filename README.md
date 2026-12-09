# Order Integration Workflow (Python)

A small, local **learning project**: an event-driven integration workflow that receives
sales-order events over a webhook, validates them, transforms them, and forwards them to a
downstream REST API with retries, error handling and basic monitoring.

> **Honest scope:** this is an AI-assisted learning project built to practise workflow
> automation and API integration in Python. It runs locally against a mock downstream
> system. It is not production software and uses no real company data. It does not use n8n,
> Kafka or OAuth2; the event queue is an in-process stand-in and authentication is an
> HMAC request signature.

## What it does

1. `POST /webhook/orders` receives a JSON order event (signed with `X-Signature`, HMAC-SHA256).
2. **Validation** checks required fields, types, currency, payment terms and line items.
3. **Transformation** maps the event to a normalised contract record (totals in cents, ISO dates).
4. **Delivery** sends the record to a downstream REST endpoint with retry and exponential backoff.
5. Invalid or undeliverable events go to a **dead-letter list** with the reason.
6. `GET /metrics` shows counters (received, delivered, rejected, retried, dead-lettered).
7. Structured logging for every step.

## Run

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m orderflow.demo          # runs the full workflow against a mock downstream API
pytest -q                         # 20+ tests: success path, failures, retries, signatures
```

Or with Docker: `docker build -t orderflow . && docker run --rm orderflow`.

## Layout

- `src/orderflow/validation.py` validation rules
- `src/orderflow/transform.py` mapping to the contract record
- `src/orderflow/delivery.py` HTTP client with retry/backoff
- `src/orderflow/security.py` HMAC signing and verification
- `src/orderflow/server.py` webhook server, metrics, dead-letter handling
- `src/orderflow/demo.py` end-to-end demo with a mock downstream server
- `tests/` pytest suite, including error cases and payload/header checks

## Limits

No persistence, no real authentication provider, a single process, and the retry
policy is simple. Next steps would be a real message broker, OAuth2 client credentials and
a hosted deployment.
