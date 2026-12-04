"""Adapt the pinned deterministic guardrail without executing plugin hooks."""
from __future__ import annotations

import json
from typing import Any

from third_party.multi_agent_module_lib.guardrail import check

from ..filters.base import FilterContext, FilterDecision, Stage


def inspected_text(ctx: FilterContext) -> str | None:
    """Inspect request text and execution arguments, never an agent-selected file on disk."""
    if ctx.stage == Stage.PRE_REQUEST:
        return str(ctx.payload)
    if ctx.stage == Stage.PRE_TOOL:
        if ctx.tool not in {"fs_write", "fs_edit", "shell_run"} or not isinstance(ctx.payload, dict):
            return None
        if ctx.tool == "shell_run":
            return " ".join(str(part) for part in ctx.payload.get("argv", []))
        return str(ctx.payload.get("content" if ctx.tool == "fs_write" else "new", ""))
    if ctx.stage == Stage.POST_TOOL:
        return json.dumps(ctx.payload, ensure_ascii=False, default=str)
    return None


def neutralize(value: Any) -> Any:
    """Replace dangerous lines while preserving benign fields and container structure."""
    if isinstance(value, dict):
        return {key: neutralize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [neutralize(item) for item in value]
    if isinstance(value, str):
        result = check(value)
        lines = {finding.line for finding in result.findings}
        return "\n".join("[guardrail:neutralized]" if index in lines else line
                         for index, line in enumerate(value.split("\n"), 1))
    return value


class GuardrailFilter:
    """Fail closed on deterministic findings; no LLM verifier is enabled implicitly."""

    name = "guardrail"

    def __init__(self, verifier: Any = None) -> None:
        if verifier is not None:
            raise ValueError("guardrail verifier requires a separately configured adapter")

    def __call__(self, ctx: FilterContext) -> FilterDecision:
        text = inspected_text(ctx)
        if text is None:
            return FilterDecision.allow()
        verdict = check(text, verifier=None)
        codes = sorted({finding.rule_id for finding in verdict.findings})
        if not codes:
            return FilterDecision.allow()
        reason = "guardrail:" + ",".join(codes)
        if ctx.stage == Stage.POST_TOOL:
            return FilterDecision.modify(neutralize(ctx.payload), reason)
        return FilterDecision.block(reason)
