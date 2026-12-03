"""Declared CLI agents execute only via a guarded EXEC tool registered in the code worker."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, START, MessagesState, StateGraph

from ..backends.base import model_messages
from ..modules.cli_adapter import ClaudeCliAgent
from ..org import REPO_ROOT
from ..specs import AgentSpec, SideEffect, ToolSpec
from ..simulation_workspace import workspace_root


def cli_adapter() -> ClaudeCliAgent:
    """Use operator configuration for the binary and a fixed vendored plugin directory."""
    workspace = workspace_root.get() or os.environ.get("ORCHESTRA_WORKSPACE")
    return ClaudeCliAgent(os.environ.get("ORCHESTRA_CLAUDE_BIN", "claude"),
                          plugin_dir=REPO_ROOT / "third_party/claude_plugins/plugins",
                          workspace=Path(workspace) if workspace else None)


def cli_available() -> bool:
    """Probe help flags only, without authenticating or invoking a paid model."""
    try:
        return cli_adapter().available()
    except (ValueError, OSError):
        return False


def configure_cli_agents(agents: dict[str, AgentSpec], tools: dict, agent_domains: dict, tool_domains: dict) -> None:
    """Register fixed CLI executors before capability validation; financial grants are prohibited."""
    for identifier, agent in list(agents.items()):
        if agent.exec != "cli":
            continue
        domain = agent_domains.get(identifier)
        code_owners = {tool_domains.get(name) for name, pair in tools.items() if pair[1].sandbox_name == "orchestra-code"}
        if not domain or domain not in code_owners or agent.handoff_to or any(tools[name][1].side_effect in {SideEffect.COMMIT, SideEffect.RESERVE}
                             for name in agent.tools if name in tools):
            raise ValueError("cli_agent_capability_invalid")
        if not cli_available():
            raise ValueError("claude_cli_unavailable")
        name = "cli_agent_" + agent.name
        if name in tools:
            raise ValueError("cli_agent_tool_collision")
        adapter = cli_adapter()

        def make_tool(adapter: ClaudeCliAgent, name: str) -> BaseTool:
            @tool(name)
            def execute(prompt: str) -> dict:
                """Execute one declared CLI agent inside the code worker, with a bounded JSON response."""
                result = adapter.invoke(prompt)
                if len(json.dumps(result, ensure_ascii=False)) > 20_000:
                    return {"error": "claude_cli_output_invalid"}
                return result
            return execute

        executor = make_tool(adapter, name)
        tools[name] = (executor, ToolSpec(name=name, side_effect=SideEffect.EXEC, sandbox="required",
                                         sandbox_name="orchestra-code", timeout_s=65))
        tool_domains[name] = domain
        agents[identifier] = agent.model_copy(update={"tools": [name]})


def build_cli_agent(agent: AgentSpec, tools: list, chain: Any) -> Any:
    """Use the shared model gate and tool wrapper on sync and async CLI invocation paths."""
    executor = tools[0]

    def prompt(state: MessagesState) -> str | None:
        prepared = model_messages(chain, state["messages"], agent.name)
        value = agent.prompt + "\n" + "\n".join(str(message.content) for message in prepared)
        return value if 0 < len(value) <= 20_000 else None

    def output(result: Any) -> dict:
        data = result.get("data", result) if isinstance(result, dict) else result
        if isinstance(data, dict) and data.get("dry_run"):
            data = {"status": "partial", "dry_run": True}
        elif isinstance(data, dict) and "error" in data:
            data = {"status": "blocked", "error": data["error"]}
        return {"messages": [AIMessage(content=json.dumps(data, ensure_ascii=False), name=agent.name)]}

    def invoke(state: MessagesState, config: RunnableConfig) -> dict:
        value = prompt(state)
        return output(executor.invoke({"prompt": value}, config) if value else {"error": "claude_cli_input_invalid"})

    async def ainvoke(state: MessagesState, config: RunnableConfig) -> dict:
        value = prompt(state)
        return output(await executor.ainvoke({"prompt": value}, config) if value else {"error": "claude_cli_input_invalid"})

    graph = StateGraph(MessagesState)
    graph.add_node("execute_cli", RunnableLambda(invoke, afunc=ainvoke))
    graph.add_edge(START, "execute_cli")
    graph.add_edge("execute_cli", END)
    return graph.compile(name=agent.name)
