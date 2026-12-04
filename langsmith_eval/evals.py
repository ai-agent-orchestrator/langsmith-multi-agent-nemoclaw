"""Local evaluation and explicitly requested hosted SDK experiments."""
from typing import Any
from langsmith import evaluate
from .client import security_mode
from .tracing import tracing_scope
from .safe import safe_call

def _evaluate_locally(target: Any, data: Any, evaluators: list) -> list[dict]:
    if isinstance(data, (str, bytes)):
        raise ValueError("offline evaluation needs local examples, not a hosted dataset name")
    rows = []
    for example in data:
        inputs, reference = ((example["inputs"], example.get("outputs")) if isinstance(example, dict)
                             else (example.inputs, example.outputs))
        output = target(inputs)
        rows.append({"inputs": inputs, "outputs": output, "reference": reference,
                     "scores": [evaluator(output, reference) for evaluator in evaluators]})
    return rows

def sdk_evaluate(target: Any, data: Any, evaluators: list, *, offline: bool = True, client: Any = None) -> Any:
    """offline: 프로세스 안에서만 채점한다(SDK·클라이언트 없음). 업로드는 열린 클라이언트를 명시해야 한다.

    평가자는 `(outputs, reference_outputs)` 순서의 위치 인자로 호출된다.
    """
    if offline:
        with tracing_scope("closed", enabled=False):
            return _evaluate_locally(target, data, evaluators)
    closed = security_mode() == "closed" or getattr(client, "mode", None) == "closed"
    if closed or getattr(client, "raw", None) is None:
        raise RuntimeError("hosted evaluation requires an explicit open client and is refused in closed mode")
    with tracing_scope("masked", client):
        return safe_call(evaluate, target, data=data, evaluators=evaluators,
                         client=client, experiment_prefix="langsmith-eval")
