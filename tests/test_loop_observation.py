"""Iteration runs stay in the request trace and closed mode emits no bytes."""
import json
import socket

import pytest

from orchestra.observability.client import make_client
from orchestra.observability.tracing import Observation
from orchestra.simulation import check_expect, run_scenario
from tests import test_langsmith_offline as wire


@pytest.fixture(name="receiver")
def local_receiver():
    yield from wire.receiver.__wrapped__()


@pytest.mark.parametrize("mode,enabled", [("masked", True), ("closed", True), ("masked", False)])
def test_loop_iteration_runs_and_zero_byte_modes(receiver, monkeypatch, mode, enabled):
    endpoint, requests = receiver
    connect = socket.socket.connect

    def local_only(sock, address):
        assert address[0] in {"127.0.0.1", "::1"}
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    client = make_client(mode, api_url=endpoint, api_key="local-test", auto_batch_tracing=False)
    observation = Observation(org="claude_dev", mode=mode, enabled=enabled, client=client)
    result = run_scenario("ralph_loop_cap", observation=observation)
    assert check_expect(result) == []
    if mode == "closed" or not enabled:
        assert requests == []
        return
    runs = [json.loads(body) for path, body in requests if path == "/runs"]
    root = next(run for run in runs if run["name"].startswith("orchestra:"))
    iterations = [run for run in runs if run["name"].startswith("loop_iter:")]
    assert [run["name"] for run in iterations] == ["loop_iter:1", "loop_iter:2", "loop_iter:3"]
    assert all(run["trace_id"] == root["trace_id"] and run.get("parent_run_id") for run in iterations)
