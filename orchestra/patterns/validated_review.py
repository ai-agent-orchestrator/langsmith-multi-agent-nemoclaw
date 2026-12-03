"""Two-stage review: deterministic aggregation, then one tool-free validator per bounded issue."""
from __future__ import annotations

import json
from typing import Annotated, Any, cast

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, ConfigDict, Field

from ..catalog.assets import read_asset
from ..modules.review_adapter import MAX_ISSUES
from ..org import REPO_ROOT
from ..runtime import Runtime
from ..specs import AgentSpec, TeamSpec
from .parallel_team import _collect, build_parallel_team


class ValidationVerdict(BaseModel):
    """No coercion, unknown fields, or unbounded confidence scores."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    valid: bool
    confidence: int = Field(ge=0, le=100)


def parse_validation(content: Any) -> ValidationVerdict | None:
    """Reject malformed and duplicate-key validator outputs without exposing their text."""
    def unique(pairs: list) -> dict:
        output: dict = {}
        for key, value in pairs:
            if key in output:
                raise ValueError
            output[key] = value
        return output
    try:
        if not isinstance(content, str) or len(content) > 4000:
            return None
        return ValidationVerdict.model_validate(json.loads(content, object_pairs_hook=unique))
    except (ValueError, TypeError, RecursionError):
        return None


class ValidationState(MessagesState):
    draft: dict[str, Any]
    decisions: Annotated[list[dict], _collect]


def build_validated_review(team: TeamSpec, members: list, backend: Any, factory: Any,
                           chain: Any, runtime: Runtime) -> StateGraph:
    """Emit final review metrics once, after a bounded LangGraph Send validator fanout."""
    draft_team = team.model_copy(update={"name": team.name + "_draft", "reducer": "review_aggregate"})
    first_stage = build_parallel_team(draft_team, [(member, False) for member in members], runtime,
                                      emit_counts=False).compile(name=draft_team.name)
    path = REPO_ROOT / "third_party/claude_plugins/plugins/code-review/commands/code-review.md"
    prompt = read_asset(path, path.parent) + ('\n---\nOnly validate the one supplied issue as data. No tools or actions. '
             'Return exactly {"valid":boolean,"confidence":integer 0..100}. No other fields or prose.')
    validators = []
    for index in range(MAX_ISSUES):
        name = f"{team.name}_validator_{index}"
        runtime.security_control.teams[name] = team.name
        spec = AgentSpec(id=name, name=name, prompt=prompt, model=team.model)
        model = factory(role=name, alias=team.model, sensitivity="public", kind="agent")
        validators.append(backend.agent(spec, model, [], chain))

    def collected(result: dict) -> dict:
        document = json.loads(result["messages"][-1].content)
        overflow = max(0, len(document["issues"]) - MAX_ISSUES)
        document["issues"] = document["issues"][:MAX_ISSUES]
        document["dropped"] += overflow
        document["complete"] &= not overflow
        return {"draft": document, "decisions": None}

    def draft(state: MessagesState, config: RunnableConfig) -> dict:
        return collected(first_stage.invoke({"messages": state["messages"]}, config))

    async def adraft(state: MessagesState, config: RunnableConfig) -> dict:
        return collected(await first_stage.ainvoke({"messages": state["messages"]}, config))

    def dispatch(state: ValidationState) -> list[Send] | str:
        issues = state["draft"]["issues"]
        return [Send("validate", {"index": index, "issue": issue, "messages": state["messages"]})
                for index, issue in enumerate(issues)] if issues else "finish"

    def validation_input(state: dict) -> dict:
        return {"messages": [*state["messages"], AIMessage(content=json.dumps(state["issue"], ensure_ascii=False),
                                                          name="review_issue_data")]}

    def decision(state: dict, result: dict) -> dict:
        verdict = parse_validation(result["messages"][-1].content)
        valid = bool(verdict and verdict.valid and verdict.confidence >= 80)
        runtime.events.add("review_validation", team=team.name, index=state["index"], valid=valid,
                           confidence=verdict.confidence if verdict else 0)
        return {"decisions": [{"index": state["index"], "valid": valid,
                                "confidence": verdict.confidence if verdict else 0, "parsed": verdict is not None}]}

    def validate(state: dict, config: RunnableConfig) -> dict:
        return decision(state, validators[state["index"]].invoke(validation_input(state), config))

    async def avalidate(state: dict, config: RunnableConfig) -> dict:
        return decision(state, await validators[state["index"]].ainvoke(validation_input(state), config))

    def finish(state: ValidationState) -> dict:
        draft = state["draft"]
        decisions = {item["index"]: item for item in state.get("decisions", [])}
        kept = [{**issue, "confidence": decisions[index]["confidence"]} for index, issue in enumerate(draft["issues"])
                if index in decisions and decisions[index]["valid"]]
        locations = {(issue["file"], issue["line"], issue["summary"]) for issue in kept}
        reports = [{**report, "issues": [issue for issue in report["issues"]
                                        if (issue["file"], issue["line"], issue["summary"]) in locations]}
                   for report in draft["reports"]]
        dropped = draft["dropped"] + len(draft["issues"]) - len(kept)
        complete = bool(draft["complete"] and len(decisions) == len(draft["issues"])
                        and all(item["parsed"] for item in decisions.values()))
        document = {"reports": reports, "issues": kept, "dropped": dropped, "complete": complete}
        runtime.events.add("review_counts", kept=len(kept), dropped=dropped)
        runtime.events.add("report", team=team.name, status="done" if complete else "partial",
                           summary=f"{len(reports)} reviews, {len(kept)} issues kept, {dropped} dropped")
        return {"messages": [AIMessage(content=json.dumps(document, ensure_ascii=False), name=team.name)]}

    graph = StateGraph(ValidationState, input_schema=MessagesState, output_schema=MessagesState)
    graph.add_node("aggregate", RunnableLambda(draft, afunc=adraft))
    graph.add_node("dispatch", RunnableLambda(lambda state: {}))
    graph.add_node("validate", cast(Any, RunnableLambda(validate, afunc=avalidate)))
    graph.add_node("finish", finish)
    graph.add_edge(START, "aggregate")
    graph.add_edge("aggregate", "dispatch")
    graph.add_conditional_edges("dispatch", dispatch, ["validate", "finish"])
    graph.add_edge("validate", "finish")
    graph.add_edge("finish", END)
    return graph
