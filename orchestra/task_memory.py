"""Bounded per-runtime, per-thread task memory; no graph-state or durable ledger channel."""
from __future__ import annotations

from threading import RLock
from typing import Any, Literal

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .specs import SideEffect, ToolSpec


class Todo(BaseModel):
    """A small operator-visible task with an explicit lifecycle state."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200)
    status: Literal["pending", "in_progress", "completed"]


class TaskMemory:
    """Atomic replacement of up to fifty tasks within one graph thread."""

    def __init__(self) -> None:
        self._threads: dict[str, list[dict]] = {}
        self._lock = RLock()

    def replace(self, thread: str, todos: Any) -> dict:
        """Validate the complete replacement before changing any in-memory state."""
        try:
            if not isinstance(todos, list) or len(todos) > 50:
                raise ValueError
            values = [item.model_dump() for item in TypeAdapter(list[Todo]).validate_python(todos)]
            if len({item["id"] for item in values}) != len(values):
                raise ValueError
        except (ValueError, TypeError):
            return {"error": "todo_invalid"}
        with self._lock:
            if thread not in self._threads and len(self._threads) >= 128:
                return {"error": "todo_thread_limit"}
            if values:
                self._threads[thread] = values
            else:
                self._threads.pop(thread, None)
        return {"updated": len(values)}

    def read(self, thread: str) -> list[dict]:
        """Return a copy; callers cannot mutate another task list through a reference."""
        with self._lock:
            return [dict(item) for item in self._threads.get(thread, [])]


def make_todo_tools(memory: TaskMemory) -> dict[str, tuple[BaseTool, ToolSpec]]:
    """Bind a READ-classified memory update to the current LangGraph thread config."""
    @tool
    def todo_write(todos: list[dict]) -> dict:
        """Replace this thread's temporary todos; at most 50 bounded tasks, never durable state."""
        from langgraph.config import get_config

        try:
            thread = str(get_config().get("configurable", {}).get("thread_id", "default"))
        except RuntimeError:
            thread = "default"
        return memory.replace(thread, todos)

    return {todo_write.name: (todo_write, ToolSpec(name=todo_write.name, side_effect=SideEffect.READ))}
