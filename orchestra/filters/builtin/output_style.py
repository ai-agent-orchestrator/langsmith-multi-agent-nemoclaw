"""Opt-in explanatory output rules as a trusted system message before model invocation."""
from typing import cast
from langchain_core.messages import SystemMessage

from ..base import Filter, FilterContext, FilterDecision, Stage

INSIGHT_RULE = "When explaining a meaningful implementation choice, add a concise Insight block. Keep it relevant and avoid repeating obvious details."


def output_style() -> Filter:
    """Default off: only an explicit FilterSpec installs this pre-model instruction."""
    def apply(ctx: FilterContext) -> FilterDecision:
        if ctx.stage != Stage.PRE_MODEL:
            return FilterDecision.allow()
        return FilterDecision.modify([SystemMessage(content=INSIGHT_RULE), *ctx.payload], "output_style")
    setattr(apply, "name", "output_style")
    return cast(Filter, apply)
