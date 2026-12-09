import json
import threading
import urllib.request
import pytest

from orderflow.delivery import DeliveryError, deliver
from orderflow.demo import mock_downstream, post
from orderflow.security import sign, verify
from orderflow.server import Workflow, make_server
from orderflow.transform import transform_order
from orderflow.validation import ValidationError, validate_order

SECRET = "s3cret"


def order(**over):
    base = {"order_id": "SO-1", "customer_id": "C-1", "currency": "EUR", "payment_terms": "NET30",
            "order_date": "2026-12-01",
            "lines": [{"sku": "A", "quantity": 2, "unit_price": 10.5}]}
    base.update(over)
    return base


def test_valid_order_passes():
    validate_order(order())


@pytest.mark.parametrize("field", ["order_id", "customer_id", "currency", "payment_terms", "order_date", "lines"])
def test_missing_field_rejected(field):
    o = order()
    del o[field]
    with pytest.raises(ValidationError) as e:
        validate_order(o)
    assert field in str(e.value)


def test_bad_currency_terms_date():
    for bad in (order(currency="XXX"), order(payment_terms="NET99"), order(order_date="01.12.2026")):
        with pytest.raises(ValidationError):
            validate_order(bad)


@pytest.mark.parametrize("line", [{"sku": "", "quantity": 1, "unit_price": 1},
                                  {"sku": "A", "quantity": 0, "unit_price": 1},
                                  {"sku": "A", "quantity": True, "unit_price": 1},
                                  {"sku": "A", "quantity": 1, "unit_price": -1},
                                  {"sku": "A", "quantity": 1, "unit_price": "x"}])
def test_bad_lines(line):
    with pytest.raises(ValidationError):
        validate_order(order(lines=[line]))


def test_empty_lines_and_non_object():
    with pytest.raises(ValidationError):
        validate_order(order(lines=[]))
    with pytest.raises(ValidationError):
        validate_order([1, 2])


def test_transform_totals_in_cents():
    r = transform_order(order(lines=[{"sku": "A", "quantity": 3, "unit_price": 19.99}]))
    assert r["totalCents"] == 5997
    assert r["externalId"] == "SO-1" and r["lines"][0]["unit_price_cents"] == 1999


def test_signature_roundtrip():
    sig = sign(b"abc", SECRET)
    assert verify(b"abc", sig, SECRET)
    assert not verify(b"abd", sig, SECRET)
    assert not verify(b"abc", None, SECRET)


def test_delivery_retries_then_succeeds():
    srv, state = mock_downstream(fail_first=2)
    retries = []
    out = deliver({"x": 1}, f"http://127.0.0.1:{srv.server_port}/", retries=3, backoff=0,
                  on_retry=lambda: retries.append(1), sleep=lambda s: None)
    srv.shutdown()
    assert out == {"accepted": True} and len(retries) == 2 and state["calls"] == 3


def test_delivery_gives_up():
    srv, state = mock_downstream(fail_first=99)
    with pytest.raises(DeliveryError):
        deliver({"x": 1}, f"http://127.0.0.1:{srv.server_port}/", retries=2, backoff=0, sleep=lambda s: None)
    srv.shutdown()
    assert state["calls"] == 2


def test_delivery_connection_refused():
    with pytest.raises(DeliveryError):
        deliver({}, "http://127.0.0.1:9/", retries=2, backoff=0, sleep=lambda s: None)


@pytest.fixture
def stack():
    down, state = mock_downstream()
    wf = Workflow(SECRET, f"http://127.0.0.1:{down.server_port}/o", backoff=0)
    srv = make_server(wf)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield wf, state, f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    down.shutdown()


def test_e2e_success_checks_payload(stack):
    wf, state, base = stack
    code, body = post(base + "/webhook/orders", json.dumps(order()).encode(), SECRET)
    assert code == 200 and body["status"] == "delivered"
    assert state["records"][0]["totalCents"] == 2100
    assert wf.metrics["delivered"] == 1


def test_e2e_bad_signature(stack):
    wf, state, base = stack
    code, _ = post(base + "/webhook/orders", json.dumps(order()).encode(), "wrong")
    assert code == 401 and state["records"] == [] and wf.metrics["bad_signature"] == 1


def test_e2e_validation_error(stack):
    wf, state, base = stack
    code, body = post(base + "/webhook/orders", json.dumps(order(currency="XXX")).encode(), SECRET)
    assert code == 422 and "unsupported currency" in body["details"][0]
    assert state["records"] == [] and wf.metrics["rejected"] == 1


def test_e2e_invalid_json(stack):
    _, _, base = stack
    code, _ = post(base + "/webhook/orders", b"{not json", SECRET)
    assert code == 400


def test_downstream_down_goes_to_dead_letter():
    wf = Workflow(SECRET, "http://127.0.0.1:9/o", retries=2, backoff=0)
    raw = json.dumps(order()).encode()
    code, _ = wf.handle(raw, sign(raw, SECRET))
    assert code == 502 and wf.dead_letter[0]["order_id"] == "SO-1"
    assert wf.metrics["retried"] == 1 and wf.metrics["dead_lettered"] == 1


def test_metrics_endpoint(stack):
    _, _, base = stack
    post(base + "/webhook/orders", json.dumps(order()).encode(), SECRET)
    with urllib.request.urlopen(base + "/metrics") as r:
        m = json.loads(r.read())
    assert m["received"] == 1 and m["delivered"] == 1


def test_unknown_path(stack):
    _, _, base = stack
    req = urllib.request.Request(base + "/nope", data=b"{}", method="POST")
    with pytest.raises(Exception):
        urllib.request.urlopen(req)
