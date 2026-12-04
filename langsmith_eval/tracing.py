"""Runtime-independent, failure-isolated LangSmith tracing contexts."""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, Iterator
from langsmith import trace, tracing_context, get_current_run_tree
from .client import SafeClient, security_mode
from .masking import mask_any
from .safe import safe_call
_CLIENT: ContextVar[Any] = ContextVar("evaluation_trace_client", default=None)

@contextmanager
def tracing_scope(mode: str, client: SafeClient | None = None, *, enabled: bool = True,
                  parent: Any = None) -> Iterator[None]:
    """Suppress all nested tracing when closed or explicitly disabled."""
    active = security_mode(mode) != "closed" and enabled
    context = safe_call(tracing_context, enabled=active, client=client if active else None,
                        parent=parent if active else None, default=nullcontext())
    token = _CLIENT.set(client)
    try:
        with context:
            yield
    finally:
        _CLIENT.reset(token)

@contextmanager
def span(name: str, *, inputs: Any = None, metadata: dict | None = None,
         client: SafeClient | None = None) -> Iterator[Any]:
    """Record a sanitized child span; SDK failures never rerun the observed operation."""
    parent = safe_call(get_current_run_tree)
    if (parent is None and client is None) or (client is not None and client.mode == "closed"):
        yield None
        return
    context = safe_call(trace, name, inputs={"payload": mask_any(inputs or {})}, metadata=mask_any(metadata or {}),
                        parent=parent, client=client or _CLIENT.get(), default=None)
    tree = safe_call(context.__enter__) if context is not None else None
    try:
        yield tree
    except Exception as error:
        if tree is not None:
            safe_call(tree.end, error=type(error).__name__)
        raise
    finally:
        if context is not None and tree is not None:
            safe_call(context.__exit__, None, None, None)
