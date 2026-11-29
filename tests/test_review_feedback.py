"""Count-only review feedback reaches a loopback receiver; closed/disabled observations send nothing."""
from __future__ import annotations

import json
import time
from unittest.mock import Mock

import pytest

from orchestra.observability.client import SafeClient, make_client
from orchestra.observability.tracing import Observation
from orchestra.observability.background import review_sender
from orchestra.runtime import EventLog
from orchestra.simulation import check_expect, run_scenario
from tests import test_langsmith_offline as wire


def wait_for_delivery():
    deadline = time.monotonic() + 4
    while review_sender.queue.unfinished_tasks and time.monotonic() < deadline:
        time.sleep(0.01)
    assert review_sender.queue.unfinished_tasks == 0


@pytest.fixture(name="receiver")
def local_receiver():
    yield from wire.receiver.__wrapped__()


def observation(endpoint, *, mode="masked", enabled=True):
    client = make_client(mode, api_url=endpoint, api_key="local-test", auto_batch_tracing=False)
    observer = Observation(org="demo", mode=mode, enabled=enabled, client=client)
    events = EventLog()
    events.listeners.append(observer.report_decision)
    return observer, events


def test_count_feedback_has_exact_ratio_and_no_review_content(receiver):
    endpoint, requests = receiver
    _, events = observation(endpoint)
    # Extra fields cannot cross this observation boundary, even when a caller includes them.
    events.add("review_counts", kept=3, dropped=4, file="private-file.py", summary="private-review-summary")
    wait_for_delivery()
    payloads = [(path, json.loads(body)) for path, body in requests if body]
    feedback = [body for path, body in payloads if path == "/feedback"]
    assert len(feedback) == 1
    assert feedback[0]["key"] == "review_kept_ratio"
    # The installed SDK serializes feedback scores rounded to four decimal places.
    assert feedback[0]["score"] == round(3 / 7, 4)
    runs = [body for path, body in payloads if path == "/runs"]
    assert runs[0]["name"] == "review:counts"
    assert runs[0]["extra"]["metadata"]["kept"] == 3
    assert runs[0]["extra"]["metadata"]["dropped"] == 4
    assert str(feedback[0]["run_id"]) == str(runs[0]["id"])
    sent = b"".join(body for _, body in requests)
    assert b"private-file" not in sent and b"private-review-summary" not in sent


@pytest.mark.parametrize("mode,enabled", [("closed", True), ("masked", False)])
def test_closed_or_disabled_review_sends_zero_bytes(receiver, monkeypatch, mode, enabled):
    endpoint, requests = receiver
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    _, events = observation(endpoint, mode=mode, enabled=enabled)
    events.add("review_counts", kept=1, dropped=1)
    assert requests == []


@pytest.mark.parametrize("counts", [{"kept": 0, "dropped": 0}, {"kept": -1, "dropped": 2},
                                     {"kept": True, "dropped": 2}, {"kept": 1.5, "dropped": 2},
                                     {"kept": 1}, {"kept": 1, "dropped": "2"}])
def test_empty_or_invalid_counts_send_nothing(receiver, counts):
    endpoint, requests = receiver
    _, events = observation(endpoint)
    events.add("review_counts", **counts)
    assert requests == []


@pytest.mark.parametrize("kept,dropped,score", [(0, 2, 0), (2, 0, 1)])
def test_zero_and_one_ratios_are_real_feedback(receiver, kept, dropped, score):
    endpoint, requests = receiver
    _, events = observation(endpoint)
    events.add("review_counts", kept=kept, dropped=dropped)
    wait_for_delivery()
    feedback = [json.loads(body) for path, body in requests if path == "/feedback"]
    assert len(feedback) == 1 and feedback[0]["score"] == score


def test_real_parallel_reducer_emits_only_counts_and_keeps_response():
    result = run_scenario("pr_review_parallel")
    assert check_expect(result) == []
    counts = result.events.of("review_counts")
    assert counts and all(set(event.data) == {"kept", "dropped"} for event in counts)
    assert counts[-1].data == {"kept": 3, "dropped": 4}


def test_feedback_client_failure_does_not_change_the_review_result():
    baseline = run_scenario("pr_review_parallel")
    raw = Mock()
    raw.tracing_queue = None
    raw.create_feedback.side_effect = RuntimeError("private error")
    observer = Observation(org="demo", mode="masked", enabled=True, client=SafeClient(raw, "masked"))
    result = run_scenario("pr_review_parallel", observation=observer)
    wait_for_delivery()
    assert raw.create_feedback.called
    assert check_expect(result) == []
    assert result.final == baseline.final
    assert result.events.of("review_counts")[-1].data == baseline.events.of("review_counts")[-1].data


def test_metric_listener_registration_does_not_duplicate_feedback():
    raw = Mock()
    raw.tracing_queue = None
    observer = Observation(org="demo", mode="masked", enabled=True, client=SafeClient(raw, "masked"))
    result = run_scenario("pr_review_parallel", observation=observer)
    observer.service(result.app)
    assert len(result.app.runtime.events.listeners) == 1
    wait_for_delivery()
    count = raw.create_feedback.call_count
    result.events.add("review_counts", kept=1, dropped=1)
    wait_for_delivery()
    assert raw.create_feedback.call_count == count + 1


def test_ratio_before_sdk_serialization_is_kept_over_total():
    raw = Mock()
    raw.tracing_queue = None
    observer = Observation(org="demo", mode="masked", enabled=True, client=SafeClient(raw, "masked"))
    observer.report_review_counts({"kept": 3, "dropped": 4})
    wait_for_delivery()
    assert raw.create_feedback.call_args.kwargs["score"] == pytest.approx(3 / 7)
