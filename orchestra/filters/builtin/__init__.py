"""코어 내장 필터. 도메인 전용 필터는 domains/*/filters.py 에 둔다."""
from __future__ import annotations

from typing import Callable

from ..base import Filter
from .output_style import output_style
from .budget import budget
from .code_guardrail import CodeGuardrail
from ...modules.guardrail_adapter import GuardrailFilter
from .pii_mask import pii_mask
from .request_gate import request_gate
from .side_effect_policy import side_effect_policy

BUILTIN_FILTERS: dict[str, Callable[..., Filter]] = {
    "request_gate": request_gate,
    "pii_mask": pii_mask,
    "side_effect_policy": side_effect_policy,
    "budget": budget,
    "output_style": output_style,
    "guardrail": GuardrailFilter,
    "code_guardrail": CodeGuardrail,
}
