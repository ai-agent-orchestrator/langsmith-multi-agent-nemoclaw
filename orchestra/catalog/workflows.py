"""Checkpointed seven-stage feature development with bounded implementation/review retries."""
from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import interrupt

from ..backends.base import ModelBlocked
from ..modules.loop_adapter import parse_verdict
from ..registry import Resolved
from ..runtime import Runtime
from ..specs import AgentSpec, OrgSpec, SideEffect, TeamSpec
from .execution_scope import execution_scope

ROLES = ("code_explorer", "feature_workflow_architect", "feature_implementer", "feature_workflow_reviewer")


def check_workflow_teams(org: OrgSpec, resolved: Resolved) -> None:
    """Require four explicit direct roles and prohibit COMMIT or reversible reservations."""
    for team in org.teams.values():
        if not team.workflow:
            continue
        if len(team.members) != 4 or any(member not in org.agents for member in team.members):
            raise ValueError("workflow requires four direct agents")
        agents = [org.agents[member] for member in team.members]
        if {a.name for a in agents} != set(ROLES) or any(a.handoff_to for a in agents):
            raise ValueError("workflow roles or handoffs invalid")
        for agent in agents:
            for name in agent.tools:
                effect = resolved.tools[name][1].side_effect
                if effect in {SideEffect.COMMIT, SideEffect.RESERVE}:
                    raise ValueError("workflow cannot authorize financial side effects")
                if agent.name != "feature_implementer" and effect != SideEffect.READ:
                    raise ValueError("only workflow implementer may execute tools")
        if len(team.members) > team.max_fanout:
            raise ValueError("workflow cannot be split into subteams")


def discovery_plan(text: str) -> dict[str, list[str]]:
    """Parse one bounded discovery object; malformed questions never silently disappear."""
    def unique(pairs: list) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result
    try:
        if len(text) > 20_000:
            raise ValueError
        data = json.loads(text, object_pairs_hook=unique)
        if not isinstance(data, dict) or set(data) != {"requirements", "questions"}:
            raise ValueError
        for key, cap in (("requirements", 20), ("questions", 5)):
            if not isinstance(data[key], list) or len(data[key]) > cap:
                raise ValueError
            if any(not isinstance(value, str) or not value.strip() or len(value) > 1000 for value in data[key]):
                raise ValueError
        return data
    except (ValueError, TypeError, RecursionError):
        raise ModelBlocked("workflow_discovery_invalid") from None


class WorkflowState(MessagesState):
    work: dict[str, Any]


def build_feature_workflow(team: TeamSpec, agents: dict[str, Any], backend: Any, factory: Any,
                           chain: Any, runtime: Runtime) -> StateGraph:
    """Build nodes separately so Clarify resume does not replay Discovery or Exploration."""
    phases: dict[str, Any] = dict(agents)
    for phase, prompt in (
        ("discovery", 'Return exactly JSON {"requirements":[strings],"questions":[strings]}. '
         'At most 20 requirements and 5 questions, each at most 1000 characters. No tools.'),
        ("summary", "Summarize implementation, changed files and the trusted review status. Do not invent approval."),
    ):
        name = f"{team.name}_{phase}"
        runtime.security_control.teams[name] = team.name
        spec = AgentSpec(id=name, name=name, prompt=prompt, model=team.model)
        model = factory(role=name, alias=team.model, sensitivity="public", kind="agent")
        phases[phase] = backend.agent(spec, model, [], chain)

    def messages(state: WorkflowState) -> list:
        return [*state["messages"], AIMessage(content=json.dumps(state.get("work", {}), ensure_ascii=False, default=str),
                                             name="workflow_data")]

    def invoke_phase(name: str, stage: str, state: WorkflowState, config: RunnableConfig, call: Any) -> dict:
        result = call({"messages": messages(state)}, config)
        output = result["messages"][-1].content
        if not isinstance(output, str) or len(output) > 20_000:
            raise ModelBlocked("workflow_output_invalid")
        work = dict(state.get("work", {}))
        work[stage] = output
        if stage == "discovery":
            work.update(plan=discovery_plan(output), run_id=uuid4().hex, iteration=0, changed=[])
        if stage == "implementation":
            work["iteration"] += 1
            changed = set(work.get("changed", []))
            for message in result["messages"]:
                if isinstance(message, ToolMessage) and message.name in {"fs_write", "fs_edit"}:
                    try:
                        value = json.loads(str(message.content))
                        data = value.get("data", {})
                        if isinstance(data.get("path"), str):
                            changed.add(data["path"])
                    except (ValueError, TypeError, AttributeError):
                        pass
            work["changed"] = sorted(changed)[:256]
        runtime.events.add("workflow_stage", team=team.name, stage=stage, iteration=work.get("iteration", 0))
        return {"work": work}

    def node(name: str, stage: str) -> RunnableLambda:
        member = phases[name]

        def invoke(state: WorkflowState, config: RunnableConfig) -> dict:
            with execution_scope(state.get("work", {}).get("run_id", "discovery"), runtime.write_replays, runtime.write_lock):
                return invoke_phase(name, stage, state, config, member.invoke)

        async def ainvoke(state: WorkflowState, config: RunnableConfig) -> dict:
            # Keep async agents on their native graph path and preserve ContextVars in tool tasks.
            with execution_scope(state.get("work", {}).get("run_id", "discovery"), runtime.write_replays, runtime.write_lock):
                result = await member.ainvoke({"messages": messages(state)}, config)
            return invoke_phase(name, stage, state, config, lambda payload, cfg: result)

        return RunnableLambda(invoke, afunc=ainvoke)

    def clarify(state: WorkflowState) -> dict:
        work = dict(state["work"])
        questions = work["plan"]["questions"]
        if questions:
            answer = interrupt({"kind": "clarify", "ask": "개발 전 확인 질문", "questions": questions})
            if not isinstance(answer, str) or not answer.strip() or len(answer) > 4000:
                raise ModelBlocked("workflow_clarification_invalid")
            work["clarification"] = answer
        runtime.events.add("workflow_stage", team=team.name, stage="clarify", iteration=0)
        return {"work": work}

    def review_route(state: WorkflowState) -> str:
        work = state["work"]
        verdict = parse_verdict(work["review"])
        return "finish" if verdict and verdict.verdict == "approve" or work["iteration"] >= 3 else "implementation"

    def finish_input(state: WorkflowState) -> dict:
        work = state["work"]
        verdict = parse_verdict(work["review"])
        stop = "done" if verdict and verdict.verdict == "approve" else "max_iterations"
        return {"work": {"stop_reason": stop, "iteration": work["iteration"], "changed": work["changed"],
                          "run_id": work["run_id"], "verdict": verdict.verdict if verdict else "invalid"}}

    def finish(state: WorkflowState) -> dict:
        work = state["work"]
        with runtime.write_lock:
            runtime.write_replays.pop(work["run_id"], None)
        runtime.events.add("workflow_stop", team=team.name, iterations=work["iteration"], stop_reason=work["stop_reason"])
        runtime.events.add("report", team=team.name, status="done" if work["stop_reason"] == "done" else "partial",
                           summary=f"iterations={work['iteration']} stop_reason={work['stop_reason']}")
        return {"messages": [AIMessage(content=work["summary"] + f"\n[workflow] stop_reason={work['stop_reason']}", name=team.name)]}

    graph = StateGraph(WorkflowState, input_schema=MessagesState, output_schema=MessagesState)
    for stage, name in (("discovery", "discovery"), ("exploration", ROLES[0]), ("architecture", ROLES[1]),
                        ("implementation", ROLES[2]), ("review", ROLES[3]), ("summary", "summary")):
        graph.add_node(stage, node(name, stage))
    graph.add_node("clarify", clarify)
    graph.add_node("finish_input", finish_input)
    graph.add_node("finish", finish)
    for source, target in ((START, "discovery"), ("discovery", "exploration"), ("exploration", "clarify"),
                           ("clarify", "architecture"), ("architecture", "implementation"), ("implementation", "review"),
                           ("finish_input", "summary"), ("summary", "finish"), ("finish", END)):
        graph.add_edge(source, target)
    graph.add_conditional_edges("review", review_route, {"finish": "finish_input", "implementation": "implementation"})
    return graph
