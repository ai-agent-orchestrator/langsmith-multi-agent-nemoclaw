"""Review feedback retains request correlation without parent baggage."""
import json
import threading
from types import SimpleNamespace

import pytest

from orchestra.observability import tracing
from orchestra.observability.background import BackgroundSender
from orchestra.observability.client import make_client
from orchestra.observability.tracing import Observation
from orchestra.simulation import check_expect, run_scenario
from tests import test_langsmith_offline as wire


@pytest.fixture(name="receiver")
def local_receiver():
    yield from wire.receiver.__wrapped__()


def observer(endpoint, monkeypatch):
    sender = BackgroundSender()
    monkeypatch.setattr(tracing, "review_sender", sender)
    client = make_client("masked", api_url=endpoint, api_key="local-test", auto_batch_tracing=False)
    return Observation(org="demo", mode="masked", enabled=True, client=client,
                       metadata={"request_marker": "parent-only"}), sender


def test_parallel_review_counts_belong_to_request_without_baggage(receiver, monkeypatch):
    endpoint, requests = receiver
    obs, sender = observer(endpoint, monkeypatch)
    result = run_scenario("pr_review_parallel", observation=obs)
    assert check_expect(result) == []
    sender.queue.join()
    runs = [json.loads(body) for path, body in requests if path == "/runs"]
    root = next(run for run in runs if run["name"].startswith("orchestra:"))
    counts = [run for run in runs if run["name"] == "review:counts"]
    assert counts
    for run in counts:
        assert run["trace_id"] == root["trace_id"]
        assert run["parent_run_id"] in {item["id"] for item in runs}
        metadata = run["extra"]["metadata"]
        assert "kept" in metadata and "dropped" in metadata
        assert "request_marker" not in metadata
        assert "parent-only" not in json.dumps(run["extra"])
        assert not run.get("tags")


@pytest.mark.parametrize("value", [None, 123, "bad", "x" * 2049, "2026Z" + "a" * 36 + "\\n"])
def test_invalid_parent_falls_back_to_independent_span(receiver, monkeypatch, value):
    endpoint, requests = receiver
    obs, sender = observer(endpoint, monkeypatch)
    current = tracing.get_current_run_tree
    caller = threading.get_ident()
    monkeypatch.setattr(tracing, "get_current_run_tree", lambda: SimpleNamespace(dotted_order=value)
                        if threading.get_ident() == caller else current())
    obs.report_review_counts({"kept": 1, "dropped": 1})
    # The worker must use the SDK's real thread-local parent, not the injected test object.
    sender.queue.join()
    runs = [json.loads(body) for path, body in requests if path == "/runs"]
    assert runs and not runs[0].get("parent_run_id")
