"""Strict verdicts, pre-build validation, bounded retries and backend parity."""
import asyncio
import json
from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from orchestra.modules.loop_adapter import parse_verdict
from orchestra.patterns.loop_team import build_loop_team, check_loop_teams
from orchestra.registry import Resolved
from orchestra.runtime import Runtime
from orchestra.simulation import check_expect, load_scenario, run_scenario
from orchestra.specs import AgentSpec, LoopSpec, OrgSpec, SideEffect, TeamSpec, ToolSpec


@pytest.mark.parametrize("verdict", ["approve", "reject"])
def test_parse_valid_verdict(verdict):
    result = parse_verdict(json.dumps({"verdict": verdict, "reasons": ["reason"]}))
    assert result.verdict == verdict and result.reasons == ["reason"]


@pytest.mark.parametrize("text", [
    '[]', '{}', 'null', '{"verdict":"approve","reasons":[],"extra":1}',
    '```json\n{"verdict":"approve","reasons":[]}\n```',
    'prefix {"verdict":"approve","reasons":[]}',
    '{"verdict":"approve","reasons":[]} suffix',
    '{"verdict":"approve","verdict":"reject","reasons":[]}',
    '{"verdict":"approve","reasons":"no"}',
    '{"verdict":[],"reasons":[]}',
    json.dumps({"verdict": "approve", "reasons": ["x" * 301]}),
    json.dumps({"verdict": "approve", "reasons": ["x"] * 6}),
    json.dumps({"verdict": "approve", "reasons": [123]}),
])
def test_parse_invalid_verdict(text):
    assert parse_verdict(text) is None


def specification():
    return OrgSpec(name="loop_demo", root="director", domains=[], teams={
        "director": TeamSpec(name="director", members=["team"]),
        "team": TeamSpec(name="team", members=["judge"], loop=LoopSpec(judge="judge")),
    }, agents={"judge": AgentSpec(id="judge", name="judge")})


@pytest.mark.parametrize("case", ["absent", "child", "parallel", "root", "reserve", "commit", "exec", "descendant"])
def test_invalid_loop_declaration_fails_before_compilation(case):
    org = specification()
    tools = {}
    team = org.teams["team"]
    if case == "absent":
        team.loop.judge = "missing"
    elif case == "child":
        team.members = ["child"]
        org.teams["child"] = TeamSpec(name="child", members=["judge"])
        team.loop.judge = "child"
    elif case == "parallel":
        team.parallel = True
    elif case == "root":
        org.root = "team"
    else:
        org.agents["judge"].tools = ["unsafe"]
        tools["unsafe"] = (None, ToolSpec(name="unsafe", side_effect=SideEffect.EXEC if case == "descendant" else SideEffect(case)))
        if case == "descendant":
            org.agents["direct"] = AgentSpec(id="direct", name="direct")
            org.teams["child"] = TeamSpec(name="child", members=["judge"])
            team.members = ["direct", "child"]
            team.loop.judge = "direct"
    with pytest.raises(ValueError):
        check_loop_teams(org, Resolved(org, tools, [], {}))


@pytest.mark.parametrize("value", [0, 11])
def test_iteration_limit_is_bounded(value):
    with pytest.raises(ValueError):
        LoopSpec(judge="judge", max_iterations=value)


@pytest.mark.parametrize("async_path", [False, True])
@pytest.mark.parametrize("outputs,stop,count", [
    (["reject", "approve"], "done", 2),
    (["invalid"] * 3, "max_iterations", 3),
    (["missing"] * 3, "max_iterations", 3),
])
def test_loop_resets_context_and_never_forwards_raw_reasons(async_path, outputs, stop, count):
    rt = Runtime(security_mode="closed")
    seen = []
    reason = "private-judge-instruction"

    def respond(state, config):
        iteration = len(seen)
        seen.append((deepcopy(state["messages"]), config["run_name"]))
        content = (json.dumps({"verdict": outputs[iteration], "reasons": [reason]})
                   if outputs[iteration] in {"approve", "reject"} else "not-json")
        judge = [] if outputs[iteration] == "missing" else [AIMessage(content=content, name="judge")]
        return {"messages": [*state["messages"], *judge, AIMessage(content="final design", name="team")]}

    async def arespond(state, config):
        return respond(state, config)

    class Inner:
        invoke = staticmethod(respond)
        ainvoke = staticmethod(arespond)

    graph = build_loop_team(specification().teams["team"], Inner(), "judge", rt).compile()
    original = HumanMessage(content="original request")
    payload = {"messages": [original]}
    result = asyncio.run(graph.ainvoke(payload)) if async_path else graph.invoke(payload)
    assert rt.events.of("loop_stop")[-1].data == {"team": "team", "iterations": count, "stop_reason": stop}
    assert rt.events.of("report")[-1].data["status"] == ("done" if stop == "done" else "partial")
    assert len(seen) == count and len(seen[0][0]) == 1
    for i, (messages, run_name) in enumerate(seen, 1):
        assert run_name == f"loop_iter:{i}"
        assert len(messages) == (1 if i == 1 else 2)
        assert messages[0].content == original.content
        if i > 1:
            assert messages[-1].content.startswith(f"재작업 {i}/3: ")
            assert (reason if outputs[i-2] == "reject" else "verdict_invalid") in messages[-1].content
    assert reason not in result["messages"][-1].content
    assert ("stop_reason=max_iterations" in result["messages"][-1].content) == (stop != "done")
    assert len(payload["messages"]) == 1


@pytest.mark.parametrize("backend", ["prebuilt", "v1"])
def test_real_team_approves_on_second_iteration_and_keeps_judge_output(backend):
    scenario = deepcopy(load_scenario("ralph_loop_cap"))
    scenario["script"]["feature_lead"] = scenario["script"]["feature_lead"][:6]
    scenario["script"]["feature_architect"] = scenario["script"]["feature_architect"][:2]
    scenario["script"]["feature_reviewer"] = [
        {"content": '{"verdict":"reject","reasons":["revise"]}'},
        {"content": '{"verdict":"approve","reasons":[]}'},
    ]
    scenario["expect"]["loop"] = {"team": "feature_lead", "iterations": 2, "stop_reason": "done"}
    result = run_scenario(scenario, backend=backend)
    assert check_expect(result) == []
    assert [e.data["verdict"] for e in result.events.of("loop_iteration")] == ["reject", "approve"]


def test_loop_expectation_detects_wrong_count():
    result = run_scenario("ralph_loop_cap")
    result.scenario["expect"]["loop"]["iterations"] = 2
    assert any(error.startswith("loop:") for error in check_expect(result))


@pytest.mark.parametrize("backend", ["prebuilt", "v1"])
def test_real_async_team_caps_after_three_rejections(backend):
    from orchestra.models.factory import ScriptedModelFactory
    from orchestra.patterns.hierarchical_graph import build_hierarchical_app

    scenario = load_scenario("ralph_loop_cap")
    rt = Runtime(security_mode="closed")
    factory = ScriptedModelFactory(scenario["script"], rt.events)
    app = build_hierarchical_app(scenario["org"], factory, runtime=rt, backend=backend)
    result = asyncio.run(app.graph.ainvoke({"messages": [("user", scenario["request"])]}, app.config("async-loop")))
    assert "3회 검토 후 중단" in result["messages"][-1].content
    assert rt.events.of("loop_stop")[-1].data == {
        "team": "feature_lead", "iterations": 3, "stop_reason": "max_iterations",
    }
    assert factory.leftovers() == {}
