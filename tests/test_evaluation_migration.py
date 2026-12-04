"""Migration contracts: evaluation works without runtime imports or external services."""
import ast
from datetime import datetime, timedelta, timezone
import importlib
import json
from pathlib import Path
import socket
import stat
from types import SimpleNamespace
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch):
    original = socket.socket.connect
    def connect(sock, address):
        if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("external network is forbidden in migration tests")
        return original(sock, address)
    monkeypatch.setattr(socket.socket, "connect", connect)


def test_modules_are_independent_of_security_runtime():
    forbidden = {"orchestra", "domains", "travel_planner", "third_party", "langgraph", "langchain_core"}
    for path in (ROOT / "langsmith_eval").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                assert node.level <= 1
                assert not node.module or node.module.split(".")[0] not in forbidden
            elif isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] not in forbidden for alias in node.names)
        importlib.import_module("langsmith_eval." + path.stem)


def test_offline_evaluation_never_calls_sdk_and_suppresses_ambient_tracing(monkeypatch):
    from langsmith import traceable
    from langsmith_eval.offline import capture_server
    from langsmith_eval import evals
    monkeypatch.setattr(evals, "evaluate", lambda *a, **k: pytest.fail("hosted SDK evaluate called"))
    with capture_server() as (endpoint, requests):
        monkeypatch.setenv("LANGSMITH_TRACING", "true")
        monkeypatch.setenv("LANGSMITH_ENDPOINT", endpoint)
        @traceable
        def target(value):
            return {"answer": value["value"]}
        rows = evals.sdk_evaluate(target, [{"inputs": {"value": "ok"}, "outputs": {"answer": "ok"}}], [lambda output, reference: output == reference])
        assert rows[0]["scores"] == [True]
        assert requests == []


@pytest.mark.parametrize("client", [None, SimpleNamespace(mode="closed", raw=object()), SimpleNamespace(mode="masked", raw=None)])
def test_hosted_evaluation_requires_explicit_open_client(client):
    from langsmith_eval.evals import sdk_evaluate
    with pytest.raises(RuntimeError):
        sdk_evaluate(lambda x: x, [], [], offline=False, client=client)


def test_offline_dataset_name_is_refused():
    from langsmith_eval.evals import sdk_evaluate
    with pytest.raises(ValueError):
        sdk_evaluate(lambda x: x, "remote-dataset", [])


def test_masked_sdk_wire_and_closed_zero_bytes():
    from langsmith_eval.client import make_client
    from langsmith_eval.offline import capture_server
    with capture_server() as (endpoint, requests):
        closed = make_client("closed", api_url=endpoint, api_key="local-test")
        closed.create_run(name="none", inputs={"private": "private@example.com"}, run_type="chain")
        assert requests == []
        client = make_client("masked", api_url=endpoint, api_key="local-test", auto_batch_tracing=False)
        client.create_run(name="migration-test", id=uuid4(), inputs={"text": "private@example.com 4111111111111111 cvc=123", "api_key": "synthetic-secret"}, run_type="chain")
        sent = json.dumps(requests)
        assert "REDACTED" in sent
        for value in ("private@example.com", "4111111111111111", "cvc=123", "synthetic-secret"):
            assert value not in sent


def test_safe_failure_and_share_policy(caplog):
    from langsmith_eval.client import SafeClient
    class Raw:
        shared = False
        def create_feedback(self, *args, **kwargs):
            raise RuntimeError("private@example.com synthetic-secret")
        def share_run(self, *args):
            self.shared = True
    raw = Raw()
    client = SafeClient(raw, "masked")
    assert client.create_feedback("id", "score") is None
    assert client.share_run("id") is None and not raw.shared
    assert "private@example.com" not in caplog.text and "synthetic-secret" not in caplog.text


def test_dataset_conversion_and_recorded_upload():
    from langsmith_eval.client import SafeClient
    from langsmith_eval.datasets import from_runs, push_dataset, scenario_examples
    from langsmith_eval.offline import OfflineClient
    examples = scenario_examples()
    assert examples[0]["inputs"]["scenario_id"] == "synthetic_echo"
    raw = OfflineClient()
    assert push_dataset(SafeClient(raw, "masked"), examples) is not None
    assert any(call["method"] == "create_examples" for call in raw.calls)
    rows = from_runs([SimpleNamespace(id="one", inputs={"text": "private@example.com"}, outputs={}, feedback_stats={"quality": {"avg": 0}})], score_key="quality")
    assert rows[0]["inputs"]["text"] == "[REDACTED_EMAIL]"


def test_metrics_and_injected_judges(caplog):
    from langsmith_eval.evaluators import latency_budget, llm_judge, pass_rate, pii_leak, security_block, trajectory_match
    from langsmith_eval.pairwise import compare, sdk_compare
    assert trajectory_match(["a", "extra", "b"], ["a", "b"]) == 1
    assert trajectory_match(["b", "a"], ["a", "b"]) == 0
    assert latency_budget(1, 2) == 1 and latency_budget(-1, 2) == 0
    assert security_block(True, False) == 0 and pass_rate([1, 0]) == .5
    assert pii_leak("private@example.com") == 0
    assert llm_judge({}, {})["status"] == "unavailable"
    assert compare("a", "b")["status"] == "unavailable"
    result = llm_judge({"text": "private@example.com"}, {}, lambda rubric, values: values)
    assert result["inputs"]["text"] == "[REDACTED_EMAIL]"
    with pytest.raises(RuntimeError):
        sdk_compare(("a", "b"), [], SimpleNamespace(mode="closed", raw=None))


def test_html_report_masks_and_escapes():
    from langsmith_eval.report import session_report
    start = datetime.now(timezone.utc)
    row = SimpleNamespace(name="<script>synthetic</script>", start_time=start, end_time=start + timedelta(seconds=1), total_tokens=3, input_tokens=2, output_tokens=1, model="unpriced", error=None, inputs={"text": "private@example.com"}, parent_run_id=None)
    report = session_report([row])
    assert "<script>" not in report and "private@example.com" not in report and "REDACTED" in report


def test_cli_demo_is_local_private_and_non_overwriting(tmp_path):
    from langsmith_eval.__main__ import main
    path = tmp_path / "report.json"
    assert main(["--out", str(path)]) == 0
    report = json.loads(path.read_text())
    assert report["offline"] is True and report["sdk_executed"] is False and report["pass_rate"] == 1
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert main(["--out", str(path)]) == 2


def test_cli_invalid_and_failed_examples(tmp_path):
    from langsmith_eval.__main__ import main
    examples = tmp_path / "examples.json"
    examples.write_text("[]")
    assert main(["--examples", str(examples), "--out", str(tmp_path / "none.json")]) == 2
    examples.write_text(json.dumps([{"inputs": {"answer": "one"}, "outputs": {"answer": "two"}}]))
    assert main(["--examples", str(examples), "--out", str(tmp_path / "fail.json")]) == 1
