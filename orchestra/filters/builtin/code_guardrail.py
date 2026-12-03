"""Apply the pinned security-guidance and module guardrail rules to workspace writes."""
from __future__ import annotations

from ...modules.security_patterns import code_findings
from ..base import FilterContext, FilterDecision, Stage


class CodeGuardrail:
    """Block risky write/edit content before host execution and again inside the worker."""

    name = "code_guardrail"

    def __call__(self, ctx: FilterContext) -> FilterDecision:
        if ctx.stage != Stage.PRE_TOOL or ctx.tool not in {"fs_write", "fs_edit"}:
            return FilterDecision.allow()
        data = ctx.payload
        if not isinstance(data, dict):
            return FilterDecision.block("code_guardrail:invalid_arguments")
        findings = code_findings(str(data.get("path", "")), str(data.get("content" if ctx.tool == "fs_write" else "new", "")))
        return FilterDecision.block("code_guardrail:" + findings[0]) if findings else FilterDecision.allow()
