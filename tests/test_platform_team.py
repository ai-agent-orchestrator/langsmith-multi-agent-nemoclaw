"""Explicit READ-only platform grants, inert docs proposals and original catalog preservation."""
from io import StringIO
from contextlib import redirect_stdout

import pytest

from orchestra.catalog.__main__ import main
from orchestra.catalog.claude_plugins import PluginCatalog
from orchestra.catalog.mappings import agent_mappings
from orchestra.org import load_org
from orchestra.registry import build_packs, resolve
from orchestra.simulation import check_expect, run_scenario
from orchestra.specs import SideEffect


@pytest.mark.parametrize('backend', ['prebuilt', 'v1'])
def test_platform_scenario_uses_one_registered_skill_read(backend):
    result = run_scenario('platform_validate', backend=backend)
    assert check_expect(result) == []
    output = result.events.of('tool')[0].data['result']['data']
    assert isinstance(output, str) and len(output) <= 20_000
    assert not result.app.runtime.quarantined_threads


def test_platform_grants_are_read_only_and_docs_agent_has_no_tools():
    org = load_org('orgs/claude_dev_full.yaml')
    resolved = resolve(org, build_packs(org.domains, {}))
    platform = [resolved.org.agents[member] for member in resolved.org.teams['platform_lead'].members]
    assert len(platform) == 5
    for agent in platform:
        assert agent.name.startswith('platform_')
        assert agent.tools == (['load_skill', 'load_skill_reference'] if agent.id.startswith('plugin-dev/') else [])
        assert all(resolved.tools[tool][1].side_effect == SideEffect.READ for tool in agent.tools)
    docs = resolved.org.agents['claude-md-management/docs_steward']
    assert 'diff' in docs.prompt and 'Do not write' in docs.prompt
    analyzer = resolved.org.agents['hookify/conversation-analyzer']
    assert 'Do not query LangSmith' in analyzer.prompt


def test_catalog_preserves_original_count_and_reports_generated_mappings():
    catalog = PluginCatalog.load()
    assert len(catalog.agents) == 16
    mappings = agent_mappings(catalog)
    assert len(mappings) == 18
    assert len([row for row in mappings if row['state'].startswith('generated')]) == 2
    stdout = StringIO()
    with redirect_stdout(stdout):
        assert main(['list']) == 0
    assert '16 agents' in stdout.getvalue()
    assert 'platform_docs_steward' in stdout.getvalue() and 'feature_implementer' in stdout.getvalue()


def test_original_org_does_not_gain_platform_or_implementation_grants():
    org = load_org('orgs/claude_dev.yaml')
    resolved = resolve(org, build_packs(org.domains, {}))
    assert 'platform_lead' not in resolved.org.teams
    assert 'feature-dev/implementer@generated' not in resolved.org.agents
    assert all(not agent.tools for agent in resolved.org.agents.values() if agent.name != 'code_explorer')
