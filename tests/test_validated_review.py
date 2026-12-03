"""Real Send fanout, strict validators, final-only metrics and sync/async parity."""
import asyncio
from copy import deepcopy
import json

import pytest

from orchestra.models.factory import ScriptedModelFactory
from orchestra.patterns.hierarchical_graph import build_hierarchical_app
from orchestra.patterns.validated_review import parse_validation
from orchestra.runtime import Runtime
from orchestra.simulation import check_expect, load_scenario, run_scenario


def document(result):
    return json.loads(next(message.content for message in result.app.graph.get_state(result.app.config(result.scenario['id'])).values['messages']
                           if getattr(message, 'name', '') == 'review_validated' and not message.tool_calls))


@pytest.mark.parametrize('backend', ['prebuilt', 'v1'])
def test_final_counts_only_and_fanout_equals_issue_count(backend):
    result = run_scenario('pr_review_validated', backend=backend)
    assert check_expect(result) == []
    assert len(result.events.of('review_validation')) == 2
    assert [event.data for event in result.events.of('review_counts')] == [{'kept':1,'dropped':1}]
    payload = document(result)
    assert len(payload['issues']) == 1 and payload['issues'][0]['line'] == 10 and payload['complete']
    assert all(issue['line'] != 20 for report in payload['reports'] for issue in report['issues'])


@pytest.mark.parametrize('text', ['{}', '[]', 'true', '{"valid":true,"confidence":80,"extra":1}',
                                 '{"valid":"true","confidence":80}', '{"valid":true,"confidence":true}',
                                 '{"valid":true,"confidence":101}', '{"valid":true,"confidence":80.0}',
                                 '{"valid":true,"confidence":80,"valid":false}',
                                 '```json\n{"valid":true,"confidence":80}\n```'])
def test_invalid_validator_json_is_not_accepted(text):
    assert parse_validation(text) is None


@pytest.mark.parametrize('response,kept,complete', [
    ('{"valid":true,"confidence":80}',1,True), ('{"valid":true,"confidence":79}',0,True),
    ('{"valid":false,"confidence":100}',0,True), ('malformed',0,False)])
def test_cutoff_and_invalid_outputs_fail_closed(response, kept, complete):
    sc = deepcopy(load_scenario('pr_review_validated'))
    sc['script']['review_validated_validator_0'] = [{'content':response}]
    result = run_scenario(sc)
    assert result.events.of('review_counts')[0].data == {'kept':kept,'dropped':2-kept}
    assert document(result)['complete'] is complete


def test_no_issues_calls_no_validators_and_still_reports_zero_counts():
    sc = deepcopy(load_scenario('pr_review_validated'))
    sc['script']['code_reviewer'] = [{'content':'[]'}]
    sc['script'].pop('review_validated_validator_0')
    sc['script'].pop('review_validated_validator_1')
    result = run_scenario(sc)
    assert not result.events.of('review_validation')
    assert result.events.of('review_counts')[0].data == {'kept':0,'dropped':0}


def test_validator_fanout_never_exceeds_global_ceiling():
    sc = deepcopy(load_scenario('pr_review_validated'))
    for number, role in enumerate(('code_reviewer','code_simplifier','comment_analyzer','pr_test_analyzer','silent_failure_hunter','type_design_analyzer')):
        sc['script'][role] = [{'content':json.dumps([{'file':'app.py','line':number*10+i,
            'summary':'check', 'confidence':95} for i in range(8)])}]
    for index in range(8):
        sc['script'][f'review_validated_validator_{index}'] = [{'content':'{"valid":true,"confidence":90}'}]
    result = run_scenario(sc)
    assert len(result.events.of('review_validation')) == 8
    assert result.events.of('review_counts')[0].data == {'kept':8,'dropped':40}
    assert not document(result)['complete']


def test_async_validated_review_emits_one_final_metric():
    async def execute():
        sc = load_scenario('pr_review_validated')
        runtime = Runtime(security_mode='closed')
        app = build_hierarchical_app(sc['org'], ScriptedModelFactory(sc['script'],runtime.events), runtime=runtime, backend='v1')
        await app.graph.ainvoke({'messages':[('user',sc['request'])]}, app.config('async-review'))
        return runtime
    runtime = asyncio.run(execute())
    assert [event.data for event in runtime.events.of('review_counts')] == [{'kept':1,'dropped':1}]
