"""Workflow-local write replay identities; no approval or capability is granted here."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
import hashlib
import inspect
import json
from threading import RLock
from typing import Any, Callable, Iterator

_scope: ContextVar[tuple[str, dict, RLock] | None] = ContextVar("workflow_execution", default=None)


@contextmanager
def execution_scope(identity: str, cache: dict, lock: RLock) -> Iterator[None]:
    """Bind a trusted checkpointed workflow identity around one implementation invocation."""
    token = _scope.set((identity, cache, lock))
    try:
        yield
    finally:
        _scope.reset(token)


def write_key(name: str, args: dict) -> str | None:
    """Derive a stable worker journal key only for workflow writes and exact edits."""
    current = _scope.get()
    if current is None or name not in {"fs_write", "fs_edit"}:
        return None
    return hashlib.sha256(json.dumps([current[0], name, args], sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def memoized_write(function: Callable[..., Any]) -> Callable[..., Any]:
    """Replay successful local Fake writes after normal policy checks; refuse unbounded caching."""
    signature = inspect.signature(function)

    @wraps(function)
    def invoke(*args: Any, **kwargs: Any) -> Any:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        key = write_key(function.__name__, dict(bound.arguments))
        current = _scope.get()
        if key is None or current is None:
            return function(*args, **kwargs)
        identity, cache, lock = current
        with lock:
            if identity not in cache and len(cache) >= 128:
                return {"error": "workflow_write_limit"}
            slot = cache.setdefault(identity, {})
            if key in slot:
                return deepcopy(slot[key])
            if sum(len(items) for items in cache.values()) >= 256:
                return {"error": "workflow_write_limit"}
            result = function(*args, **kwargs)
            slot[key] = deepcopy(result)
            return result

    return invoke
