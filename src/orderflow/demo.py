"""End-to-end demo: mock downstream API + workflow server + a few sample events."""
import json
import logging
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .security import sign
from .server import Workflow, make_server

SECRET = "demo-secret"


def mock_downstream(fail_first: int = 0):
    state = {"calls": 0, "records": []}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            state["calls"] += 1
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if state["calls"] <= fail_first:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            state["records"].append(json.loads(body))
            data = b'{"accepted": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def post(url, payload: bytes, secret=SECRET):
    req = urllib.request.Request(url, data=payload, method="POST",
                                 headers={"X-Signature": sign(payload, secret)})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    down, state = mock_downstream(fail_first=1)  # first call fails to show a retry
    wf = Workflow(SECRET, f"http://127.0.0.1:{down.server_port}/orders", backoff=0.05)
    srv = make_server(wf)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/webhook/orders"
    for f in sorted(Path(__file__).resolve().parents[2].joinpath("sample_data").glob("*.json")):
        print(f.name, post(url, f.read_bytes()))
    with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/metrics") as r:
        print("metrics", json.loads(r.read()))
    srv.shutdown()
    down.shutdown()


if __name__ == "__main__":
    main()
