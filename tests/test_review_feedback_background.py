"""Real default SDK clients cannot stall reviews on failed loopback observations."""
from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import subprocess
import sys
from threading import Event, Thread
import time

import pytest

from orchestra.observability.background import BackgroundSender
from orchestra.observability import tracing
from orchestra.observability.client import make_client
from orchestra.observability.tracing import Observation
from orchestra.simulation import check_expect, run_scenario


@contextmanager
def receiver(status):
    received, release = Event(), Event()
    payloads = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/feedback":
                payloads.append(json.loads(body))
                received.set()
            if status is None:
                release.wait(15)
                return
            self.send_response(status if self.path == "/feedback" else 200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                self.wfile.write(b"{}")
            except OSError:
                pass

        do_PATCH = do_POST

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", received, payloads
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(2)


def review(endpoint, monkeypatch):
    monkeypatch.setattr(tracing, "review_sender", BackgroundSender(capacity=2))
    client = make_client("masked", api_url=endpoint, api_key="loopback-test")
    assert client.raw.tracing_queue is not None
    observer = Observation(org="demo", mode="masked", enabled=True, client=client)
    baseline = run_scenario("pr_review_parallel")
    started = time.monotonic()
    result = run_scenario("pr_review_parallel", observation=observer)
    assert time.monotonic() - started < 5
    assert result.final == baseline.final
    assert check_expect(result) == []
    assert result.events.of("review_counts")[-1].data == baseline.events.of("review_counts")[-1].data


@pytest.mark.parametrize("status", [404, 500, None, 200])
def test_default_client_loopback_failures_and_success(status, monkeypatch):
    with receiver(status) as (endpoint, received, payloads):
        review(endpoint, monkeypatch)
        assert received.wait(4)
        assert payloads[0]["key"] == "review_kept_ratio"
        # Parallel reduction also emits intermediate count events before the final 3/7.
        assert 0 <= payloads[0]["score"] <= 1
        if status == 200:
            deadline = time.monotonic() + 4
            while tracing.review_sender.queue.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
            assert tracing.review_sender.queue.unfinished_tasks == 0
            assert payloads[-1]["score"] == round(3 / 7, 4)
        assert "private" not in json.dumps(payloads)


def test_default_client_connection_refused(monkeypatch):
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        # Bound but not listening: no other process can steal the refused port.
        review(f"http://127.0.0.1:{port}", monkeypatch)


def test_queue_is_bounded_drops_new_work_and_recovers_after_failure():
    sender = BackgroundSender(capacity=2)
    active, release, finished = Event(), Event(), Event()

    def blocked():
        active.set()
        release.wait(5)

    def broken():
        raise RuntimeError("observation unavailable")

    sender.submit(blocked)
    assert active.wait(1)
    sender.submit(broken)
    sender.submit(finished.set)
    started = time.monotonic()
    for _ in range(1000):
        sender.submit(lambda: pytest.fail("full queue must drop new deliveries"))
    assert time.monotonic() - started < 1
    assert sender.queue.qsize() == 2
    assert sender.worker.daemon
    release.set()
    assert finished.wait(2)


def test_blocked_sender_does_not_hold_process_exit():
    source = '''
from threading import Event
from orchestra.observability.background import BackgroundSender
started = Event()
def delivery():
    started.set()
    Event().wait(60)
sender = BackgroundSender()
sender.submit(delivery)
assert started.wait(2)
'''
    subprocess.run([sys.executable, "-c", source], check=True, timeout=5, capture_output=True)
