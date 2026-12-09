import json
import time
import urllib.error
import urllib.request


class DeliveryError(Exception):
    pass


def deliver(record: dict, url: str, retries: int = 3, backoff: float = 0.2,
            on_retry=None, sleep=time.sleep) -> dict:
    """POST the record. Retry on network errors and 5xx. Do not retry 4xx."""
    body = json.dumps(record).encode()
    last = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500:
                raise DeliveryError(f"downstream rejected with {e.code}") from e
            last = f"downstream error {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = f"network error: {e}"
        if attempt < retries:
            if on_retry:
                on_retry()
            sleep(backoff * 2 ** (attempt - 1))
    raise DeliveryError(f"gave up after {retries} attempts: {last}")
