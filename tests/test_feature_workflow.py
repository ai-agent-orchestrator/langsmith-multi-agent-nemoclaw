"""Real checkpoint resume, repeated edits, backend parity and fail-closed declarations."""
import asyncio
from copy import deepcopy
import json

import pytest
from langgraph.types import Command

from orchestra.catalog.workflows import discovery_plan
from orchestra.backends.base import ModelBlocked
from orchestra.models.factory import ScriptedModelFactory
from orchestra.patterns.hierarchical_graph import build_hierarchical_app
from orchestra.runtime import Runtime
from orchestra.sandbox.fake import FakeSandboxRunner
from orchestra.service import OrchestraService
from orchestra.simulation import check_expect, load_scenario, run_scenario
from orchestra.specs import TeamSpec


def stages(result):
    return [event.data['stage'] for event in result.events.of('workflow_stage')]


@pytest.mark.parametrize('backend', ['prebuilt', 'v1'])
def test_feature_flow_and_off_preview(backend):
    fake = run_scenario('feature_dev_flow', backend=backend)
    assert check_expect(fake) == []
    assert stages(fake) == ['discovery', 'exploration', 'clarify', 'architecture', 'implementation', 'review', 'summary']
    assert len(fake.interrupts) == 1 and fake.interrupts[0]['kind'] == 'clarify'
    assert fake.decisions == ['값은 정수로 유지하세요']
    assert fake.events.of('workflow_stop')[0].data['stop_reason'] == 'done'
    off = run_scenario('feature_dev_flow', backend=backend, sandbox='off')
    edit = next(e.data['result']['data'] for e in off.events.of('tool') if e.data['tool'] == 'fs_edit')
    assert edit['dry_run'] and '-answer = 1' in edit['diff'] and '+answer = 2' in edit['diff']


@pytest.mark.parametrize('backend', ['prebuilt', 'v1'])
def test_clarify_resume_does_not_repeat_earlier_models(tmp_path, monkeypatch, backend):
    monkeypatch.setenv('ORCHESTRA_WORKSPACE', str(tmp_path))
    (tmp_path / 'answer.py').write_text('answer = 1\n')
    sc = load_scenario('feature_dev_flow')
    rt = Runtime(security_mode='closed', sandbox_mode='fake', sandbox=FakeSandboxRunner())
    factory = ScriptedModelFactory(sc['script'], rt.events)
    app = build_hierarchical_app(sc['org'], factory, runtime=rt, backend=backend)
    svc = OrchestraService(app)
    out = svc.ask(sc['request'], thread_id='clarify')
    assert out['interrupt']['payload']['kind'] == 'clarify'
    before = [e.data['role'] for e in rt.events.of('llm')]
    assert not rt.events.of('tool')[-1].data['tool'] == 'fs_edit'
    out = svc.resume('clarify', '정수로 유지')
    assert not out['interrupt'] and not out['blocked']
    after = [e.data['role'] for e in rt.events.of('llm')]
    for role in ('feature_dev_lead_discovery', 'code_explorer'):
        assert before.count(role) == after.count(role)
    assert (tmp_path / 'answer.py').read_text() == 'answer = 2\n'
    assert not factory.leftovers()


@pytest.mark.parametrize('backend', ['prebuilt', 'v1'])
def test_three_rejections_replay_identical_write_once(backend):
    sc = deepcopy(load_scenario('feature_dev_flow'))
    sc['script']['feature_implementer'] *= 3
    sc['script']['feature_workflow_reviewer'] = [{'content': '{"verdict":"reject","reasons":["needs tests"]}'}] * 3
    result = run_scenario(sc, backend=backend)
    assert result.events.of('workflow_stop')[0].data == {'team': 'feature_dev_lead', 'iterations': 3, 'stop_reason': 'max_iterations'}
    edits = [event.data['result']['data'] for event in result.events.of('tool') if event.data['tool'] == 'fs_edit']
    assert len(edits) == 3 and edits[0] == edits[1] == edits[2] and 'error' not in edits[-1]
    keys = [request.idempotency_key for request in result.sandbox.calls if request.tool == 'fs_edit']
    assert len(set(keys)) == 1
    assert not result.app.runtime.write_replays


def test_async_workflow_has_identical_phase_order():
    async def execute():
        sc = load_scenario('feature_dev_flow')
        rt = Runtime(security_mode='closed', sandbox_mode='off')
        factory = ScriptedModelFactory(sc['script'], rt.events)
        app = build_hierarchical_app(sc['org'], factory, runtime=rt, backend='v1')
        out = await app.graph.ainvoke({'messages': [('user', sc['request'])]}, app.config('async-feature'))
        assert out['__interrupt__'][0].value['kind'] == 'clarify'
        out = await app.graph.ainvoke(Command(resume='keep integer'), app.config('async-feature'))
        assert 'stop_reason=done' in str(out['messages'])
        return rt
    from orchestra.simulation_workspace import workspace_scope
    from tempfile import TemporaryDirectory
    from pathlib import Path
    with TemporaryDirectory() as directory, workspace_scope(directory):
        (Path(directory) / 'answer.py').write_text('answer = 1\n')
        runtime = asyncio.run(execute())
    assert [e.data['stage'] for e in runtime.events.of('workflow_stage')] == ['discovery', 'exploration', 'clarify', 'architecture', 'implementation', 'review', 'summary']


@pytest.mark.parametrize('extra', [{'parallel': True}, {'loop': {'judge': 'a'}}, {'reducer': 'review_aggregate'}])
def test_workflow_conflicting_modes_are_rejected(extra):
    with pytest.raises(ValueError, match='workflow cannot combine'):
        TeamSpec(name='feature', members=['a'], workflow='feature_dev_7phase', **extra)


@pytest.mark.parametrize('content', ['{}', '[]', '{"requirements":[],"questions":[],"extra":1}',
                                     '{"requirements":[],"questions":[1]}',
                                     '{"requirements":[],"questions":[],"questions":[]}'])
def test_invalid_discovery_cannot_skip_clarification(content):
    with pytest.raises(ModelBlocked):
        discovery_plan(content)


def test_invalid_clarify_answer_blocks_before_implementation():
    sc = deepcopy(load_scenario('feature_dev_flow'))
    sc['answers'] = [True]
    result = run_scenario(sc)
    assert result.final['blocked'] and not any(e.data['tool'] == 'fs_edit' for e in result.events.of('tool'))


def test_workflow_financial_tool_grant_is_refused():
    sc = load_scenario('feature_dev_flow')
    from orchestra.org import load_org
    from orchestra.registry import build_packs, resolve
    from orchestra.catalog.workflows import check_workflow_teams
    from orchestra.specs import SideEffect
    org = load_org(sc['org'])
    resolved = resolve(org, build_packs(org.domains, {}))
    tool, spec = resolved.tools['fs_edit']
    resolved.tools['fs_edit'] = (tool, spec.model_copy(update={'side_effect': SideEffect.COMMIT}))
    with pytest.raises(ValueError, match='financial'):
        check_workflow_teams(resolved.org, resolved)


def test_both_backends_have_same_workflow_golden():
    results = [run_scenario('feature_dev_flow', backend=backend) for backend in ('prebuilt', 'v1')]
    assert stages(results[0]) == stages(results[1])
    assert results[0].final['answer'] == results[1].final['answer']
    assert json.dumps(results[0].events.of('workflow_stop')[0].data, sort_keys=True) == json.dumps(results[1].events.of('workflow_stop')[0].data, sort_keys=True)
