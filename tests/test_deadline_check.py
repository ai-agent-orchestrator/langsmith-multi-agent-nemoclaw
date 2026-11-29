"""Installed timer probe, disposable child exits, and fail-closed judgement without external CLIs."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shlex
import sys

import pytest

from orchestra.sandbox.nemoclaw import deadline_probe as probe

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("deadline_check", ROOT / "scripts/nemoclaw_deadline_check.py")
assert SPEC is not None and SPEC.loader is not None
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


class LocalLauncher:
    def argv(self, sandbox, command):
        assert sandbox == "orchestra-code"
        assert shlex.split(command) == [check.PYTHON, "-I", "-"]
        return [sys.executable, "-I", "-"]


def test_probe_roundtrip_uses_real_deadline_in_three_children(capsys):
    assert check.run(LocalLauncher()) == 0
    assert capsys.readouterr().out == "DEADLINE=PASS\n"


@pytest.mark.parametrize("case", probe.CASES)
def test_immediate_false_success_is_rejected(case):
    source = 'import time;print("READY", time.monotonic());print({"normal":"NORMAL", "interrupt":"EXCEEDED", "hard_exit":"ARMED"}[__import__("sys").argv[1]])'
    assert probe.check_case(case, source=source) == ("PASS" if case == "normal" else "FAIL")


@pytest.mark.parametrize("case", probe.CASES)
def test_timer_that_never_terminates_is_rejected(case):
    assert probe.check_case(case, source="import time;time.sleep(10)", timeout_s=0.05) == "FAIL"


def test_missing_module_is_incomplete(capsys):
    source = (ROOT / "orchestra/sandbox/nemoclaw/deadline_probe.py").read_bytes().replace(
        b"from orchestra.sandbox.nemoclaw.deadline import ToolDeadlineExceeded, tool_deadline", b"raise ImportError")
    assert check.run(LocalLauncher(), source=source) == 2
    assert capsys.readouterr().out == "DEADLINE=INCOMPLETE\n"


@pytest.mark.parametrize("output", [b"DEADLINE=PASS", b"{}", b"[]", b"null", b"x" * 5000,
                                   b'{"checks":{"normal":"PASS"}}'])
def test_malformed_or_partial_output_is_incomplete(output):
    assert check.judge(output, 0) == "INCOMPLETE"


def test_an_observed_failure_is_not_hidden_by_unknown_or_nonzero_exit():
    data = {"checks": {"normal": "PASS", "interrupt": "FAIL", "hard_exit": "UNKNOWN"}}
    assert check.judge(json.dumps(data).encode(), 1) == "FAIL"


def test_a_crashed_probe_cannot_pass():
    data = {"checks": dict.fromkeys(probe.CASES, "PASS")}
    assert check.judge(json.dumps(data).encode(), 1) == "INCOMPLETE"


@pytest.mark.parametrize("case", probe.CASES)
def test_child_startup_time_is_excluded(case):
    source = probe.CHILD.replace("case = sys.argv[1]", "time.sleep(1.1)\ncase = sys.argv[1]")
    assert probe.check_case(case, source=source) == "PASS"


def test_missing_readiness_timestamp_cannot_pass():
    assert probe.check_case("normal", source='print("NORMAL")') == "FAIL"


def test_launcher_failure_does_not_print_untrusted_details(capsys):
    class Broken:
        def argv(self, *args):
            raise RuntimeError("untrusted output")
    assert check.run(Broken()) == 2
    assert capsys.readouterr().out == "DEADLINE=INCOMPLETE\n"
