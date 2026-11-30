"""Bounded READ-only supervisor teams; verdicts never grant privileges."""
from __future__ import annotations

import asyncio
from concurrent.futures import Future
from threading import Event
from typing import Any, Callable

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, MessagesState, StateGraph

from ..modules.loop_adapter import loop_node, parse_verdict
from ..registry import Resolved
from ..runtime import Runtime
from ..specs import OrgSpec, SideEffect, TeamSpec


def check_loop_teams(org: OrgSpec, resolved: Resolved) -> None:
    """Reject invalid judges, parallel loops, root loops and repeated side effects."""
    def check_read(name: str) -> None:
        if name in org.teams:
            for member in org.teams[name].members:
                check_read(member)
        elif any(resolved.tools[t][1].side_effect != SideEffect.READ for t in org.agents[name].tools):
            raise ValueError(f"loop member {name} may only use READ tools")

    for team in org.teams.values():
        if team.loop is None:
            continue
        if team.name == org.root:
            raise ValueError("root team cannot loop")
        if team.parallel:
            raise ValueError("parallel and loop cannot be combined")
        if team.loop.judge not in team.members or team.loop.judge not in org.agents:
            raise ValueError("loop judge must be a direct agent member")
        check_read(team.name)


def build_loop_team(team: TeamSpec, inner: Any, judge: str, runtime: Runtime) -> StateGraph:
    """Wrap an existing supervisor with isolated iterations on sync and async paths."""
    assert team.loop is not None
    cap = team.loop.max_iterations

    def execute(state: MessagesState, call: Callable[[dict, RunnableConfig], dict], config: RunnableConfig) -> dict:
        original = list(state["messages"])
        last: dict[str, Any] = {}

        def step(previous: str, iteration: int) -> str:
            messages = list(original)
            if iteration >= 2:
                verdict = parse_verdict(previous)
                reasons = "\n".join(verdict.reasons) if verdict else "verdict_invalid"
                messages.append(HumanMessage(content=f"재작업 {iteration}/{cap}: {reasons}"))
            result = call({"messages": messages}, {**config, "run_name": f"loop_iter:{iteration}"})
            last["messages"] = result["messages"]
            # Supervisors append a synthetic transfer-back AIMessage under the judge name.
            output = next((m.content for m in reversed(result["messages"])
                           if isinstance(m, AIMessage) and m.name == judge and not m.tool_calls), "")
            verdict = parse_verdict(output) if isinstance(output, str) else None
            runtime.events.add("loop_iteration", team=team.name, iteration=iteration,
                               verdict=verdict.verdict if verdict else "invalid",
                               **({} if verdict else {"reason_code": "verdict_invalid"}))
            return output if isinstance(output, str) else ""

        def done(output: str) -> bool:
            verdict = parse_verdict(output)
            return verdict is not None and verdict.verdict == "approve"

        result = loop_node(step, done, max_iterations=cap)({})
        stop, count = result["stop_reason"], result["iterations"]
        runtime.events.add("loop_stop", team=team.name, iterations=count, stop_reason=stop)
        runtime.events.add("report", team=team.name, status="done" if stop == "done" else "partial",
                           summary=f"iterations={count} stop_reason={stop}")
        final = last["messages"][-1]
        content = final.content if isinstance(final.content, str) else ""
        verdict = parse_verdict(result["output"])
        if final.name == judge or parse_verdict(content) is not None:
            content = f"[loop] verdict={verdict.verdict if verdict else 'invalid'}"
        elif verdict:
            for reason in verdict.reasons:
                if reason:
                    content = content.replace(reason, "[review reason omitted]")
        if stop != "done":
            content += f"\n[loop] stop_reason=max_iterations iterations={count}"
        return {"messages": [AIMessage(content=content, name=team.name)]}

    def invoke(state: MessagesState, config: RunnableConfig) -> dict:
        return execute(state, inner.invoke, config)

    async def ainvoke(state: MessagesState, config: RunnableConfig) -> dict:
        loop = asyncio.get_running_loop()
        cancelled = Event()
        pending: list[Future] = []

        def call(payload: dict, iteration_config: RunnableConfig) -> dict:
            if cancelled.is_set():
                raise asyncio.CancelledError()
            future = asyncio.run_coroutine_threadsafe(inner.ainvoke(payload, iteration_config), loop)
            pending.append(future)
            if cancelled.is_set():
                future.cancel()
            try:
                return future.result()
            finally:
                pending.remove(future)

        try:
            return await asyncio.to_thread(execute, state, call, config)
        finally:
            cancelled.set()
            for future in tuple(pending):
                future.cancel()

    graph = StateGraph(MessagesState)
    graph.add_node(f"{team.name}_loop", RunnableLambda(invoke, afunc=ainvoke))
    graph.add_edge(START, f"{team.name}_loop")
    graph.add_edge(f"{team.name}_loop", END)
    return graph
