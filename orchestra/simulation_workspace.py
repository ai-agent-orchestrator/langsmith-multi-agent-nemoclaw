"""Temporary scenario-owned workspaces without changing process-wide operator configuration."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any, Callable, Iterator

workspace_root: ContextVar[str | None] = ContextVar("scenario_workspace", default=None)


@contextmanager
def workspace_scope(root: str) -> Iterator[None]:
    """Bind a workspace to the current graph and child tool tasks only."""
    token = workspace_root.set(root)
    try:
        yield
    finally:
        workspace_root.reset(token)


def scenario_workspace(function: Callable[..., Any]) -> Callable[..., Any]:
    """Create only bounded synthetic files explicitly owned by a scenario fixture."""
    @wraps(function)
    def invoke(sc: dict | str, **kwargs: Any) -> Any:
        from .simulation import load_scenario

        parsed = load_scenario(sc) if isinstance(sc, str) else sc
        files = parsed.get("context", {}).get("workspace")
        if files is None:
            return function(parsed, **kwargs)
        if not isinstance(files, dict) or len(files) > 20:
            raise ValueError("scenario_workspace_invalid")
        with TemporaryDirectory(prefix="orchestra-scenario-") as directory:
            for name, content in files.items():
                if (not isinstance(name, str) or not isinstance(content, str) or len(content.encode()) > 100_000
                        or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
                        or "\\" in name or ":" in name or "\x00" in name):
                    raise ValueError("scenario_workspace_invalid")
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            with workspace_scope(directory):
                return function(parsed, **kwargs)
    return invoke
