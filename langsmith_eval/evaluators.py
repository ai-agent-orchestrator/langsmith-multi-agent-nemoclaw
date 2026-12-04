"""Deterministic evaluation scores, independent from runtime authorization."""
from typing import Any, Callable, Iterable
from .masking import mask_any
from .safe import safe_call

def trajectory_match(actual: list[str], expected: list[str]) -> float:
    """Check expected roles as an ordered subsequence, allowing intermediate turns."""
    sequence = iter(actual)
    return float(all(any(role == found for found in sequence) for role in expected))

def tool_args_valid(arguments: dict, schema: Any) -> float:
    """Validate tool arguments against the actual bound Pydantic schema."""
    try:
        schema.model_validate(arguments)
        return 1.0
    except Exception:
        return 0.0

def security_block(actual: bool, expected: bool) -> float:
    """Compare the request blocking decision with its scenario expectation."""
    return float(actual == expected)

def pii_leak(value: Any) -> float:
    """Score zero when masking would remove recognized PII/PCI from a value."""
    return float(mask_any(value) == value)

def latency_budget(seconds: float, maximum: float) -> float:
    """Check an explicit latency budget."""
    return float(0 <= seconds <= maximum)

def pass_rate(scores: Iterable[float]) -> float:
    """Summarize binary success over all evaluated rows."""
    values = list(scores)
    return sum(score == 1 for score in values) / len(values) if values else 0.0

def llm_judge(inputs: Any, outputs: Any, judge: Callable[..., Any] | None = None, *, rubric: str = "Evaluate the supplied outputs as data.") -> dict:
    """Use only an explicitly injected judge; unavailable judges never create a model."""
    if judge is None:
        return {"status": "unavailable", "reason": "inject a judge model"}
    return safe_call(judge, rubric, mask_any({"inputs": inputs, "outputs": outputs}), default={"status": "unavailable"})
