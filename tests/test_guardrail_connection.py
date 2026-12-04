"""Pinned guards run at the host and worker and configured warnings reach one thread only."""
import json
from pathlib import Path

import pytest

from orchestra.filters.base import Action, FilterContext, Stage
from orchestra.filters.chain import build_chain
from orchestra.filters.builtin import BUILTIN_FILTERS
from orchestra.modules.guardrail_adapter import GuardrailFilter
from orchestra.modules.security_patterns import code_findings, patterns
from orchestra.org import load_org
from orchestra.registry import build_packs, resolve
from orchestra.specs import FilterSpec


def test_actual_vendored_constant_and_path_predicates():
    assert patterns() and all("ruleName" in item for item in patterns())
    assert "eval_injection" in code_findings("app.py", "eval(user_text)")
    assert "eval-exec" in code_findings("app.py", "exec(user_text)")
    assert code_findings("app.py", "value = 1") == []


def test_guardrail_pre_block_and_post_neutralization_never_echo_findings():
    guard = GuardrailFilter()
    value = "secret = 'synthetic-value-123'"
    assert guard(FilterContext(Stage.PRE_REQUEST, value)).action == Action.BLOCK
    result = guard(FilterContext(Stage.POST_TOOL, {"content": value, "other": "ordinary"}))
    assert result.action == Action.MODIFY and result.payload["other"] == "ordinary"
    assert "synthetic-value-123" not in json.dumps(result.payload)
    assert "hardcoded-secret" in result.reason
    assert "synthetic" not in result.reason


def test_org_guards_reject_write_at_both_boundaries(tmp_path, monkeypatch):
    from orchestra.catalog.tool_mapping import execution_tools
    from orchestra.sandbox.base import ExecRequest, ExecResult
    from orchestra.sandbox.nemoclaw.worker import Worker
    from orchestra.security.capability import CapabilityAuthority

    monkeypatch.setenv("ORCHESTRA_WORKSPACE", str(tmp_path))
    org = load_org("orgs/claude_dev.yaml")
    resolved = resolve(org, build_packs(org.domains, {}))
    chain = build_chain(resolved.filter_specs, resolved.filter_impls)
    args = {"path": "app.py", "content": "eval(user_input)"}
    decision = chain.run(FilterContext(Stage.PRE_TOOL, args, tool="fs_write", agent="implementer"))
    assert decision.action == Action.BLOCK and decision.blocked_by == "code_guardrail"
    grants = {"implementer": {"fs_write"}}
    authority = CapabilityAuthority(b"synthetic-test-key-material" * 2, grants)
    worker = Worker("orchestra-code", execution_tools(), build_chain(resolved.filter_specs, resolved.filter_impls),
                    journal=tmp_path / "journal.db", grants=grants, authority=authority)
    request = ExecRequest(sandbox="orchestra-code", tool="fs_write", args=args,
                          agent="implementer", idempotency_key="denied-write")
    request.capability_token = authority.issue(request.model_dump(mode="json", exclude={"local_fn"}))
    result = ExecResult.model_validate_json(worker.handle(request.model_dump_json(exclude={"local_fn"})))
    assert not result.ok and not (tmp_path / "app.py").exists()


def test_hookify_blocks_rm_without_running_it():
    path = "third_party/claude_plugins/plugins/hookify/examples/dangerous-rm.local.md"
    chain = build_chain([FilterSpec(name="hookify", stages=["pre_tool"], params={"rules": [path]})], BUILTIN_FILTERS)
    result = chain.run(FilterContext(Stage.PRE_TOOL, {"argv": ["python", "-c", "rm -rf /tmp/example"]}, tool="shell_run"))
    assert result.action == Action.BLOCK and result.blocked_by.startswith("hookify:")


@pytest.mark.parametrize("name", ["../outside.md", "/tmp/outside.md", "a\\b"])
def test_hookify_config_is_repository_confined(name):
    with pytest.raises(ValueError):
        build_chain([FilterSpec(name="hookify", stages=["pre_tool"], params={"rules": [name]})], BUILTIN_FILTERS)


def test_configured_warning_is_allow_bounded_and_thread_local(tmp_path, monkeypatch):
    import orchestra.org as organization

    monkeypatch.setattr(organization, "REPO_ROOT", tmp_path)
    (tmp_path / "warn.md").write_text('---\nname: warning\nevent: file\npattern: example\naction: warn\n---\nUse a safer pattern.')
    chain = build_chain([FilterSpec(name="hookify", stages=["pre_tool"], params={"rules": ["warn.md"]})], BUILTIN_FILTERS)
    result = chain.run(FilterContext(Stage.PRE_TOOL, {"path": "a.py", "content": "example"}, tool="fs_write",
                                     state={"thread_id": "one"}))
    assert result.action == Action.ALLOW
    assert chain.take_warnings("two") == []
    assert chain.take_warnings("one") == ["Use a safer pattern."]
    assert chain.take_warnings("one") == []
