import json
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer

from .delivery import DeliveryError, deliver
from .security import verify
from .transform import transform_order
from .validation import ValidationError, validate_order

log = logging.getLogger("orderflow")


class Workflow:
    """Core logic, kept separate from HTTP so it is easy to test."""

    def __init__(self, secret: str, downstream_url: str, retries: int = 3, backoff: float = 0.2):
        self.secret, self.url, self.retries, self.backoff = secret, downstream_url, retries, backoff
        self.metrics = {"received": 0, "delivered": 0, "rejected": 0, "retried": 0,
                        "dead_lettered": 0, "bad_signature": 0}
        self.dead_letter: list[dict] = []

    def _retry(self):
        self.metrics["retried"] += 1

    def handle(self, body: bytes, signature: str | None) -> tuple[int, dict]:
        if not verify(body, signature, self.secret):
            self.metrics["bad_signature"] += 1
            log.warning("rejected: bad signature")
            return 401, {"error": "invalid signature"}
        self.metrics["received"] += 1
        try:
            event = json.loads(body)
            validate_order(event)
        except json.JSONDecodeError:
            self.metrics["rejected"] += 1
            return 400, {"error": "invalid JSON"}
        except ValidationError as e:
            self.metrics["rejected"] += 1
            log.warning("validation failed: %s", e)
            return 422, {"error": "validation failed", "details": e.errors}
        record = transform_order(event)
        try:
            result = deliver(record, self.url, self.retries, self.backoff, self._retry)
        except DeliveryError as e:
            self.metrics["dead_lettered"] += 1
            self.dead_letter.append({"order_id": event["order_id"], "reason": str(e)})
            log.error("dead-lettered %s: %s", event["order_id"], e)
            return 502, {"error": "delivery failed", "reason": str(e)}
        self.metrics["delivered"] += 1
        log.info("delivered %s", event["order_id"])
        return 200, {"status": "delivered", "downstream": result}


def make_server(workflow: Workflow, port: int = 0) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, payload):
            data = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path != "/webhook/orders":
                return self._send(404, {"error": "not found"})
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            code, payload = workflow.handle(body, self.headers.get("X-Signature"))
            self._send(code, payload)

        def do_GET(self):
            if self.path == "/metrics":
                return self._send(200, {**workflow.metrics, "dead_letter": workflow.dead_letter})
            self._send(404, {"error": "not found"})

        def log_message(self, *a):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)
