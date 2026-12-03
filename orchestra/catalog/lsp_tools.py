"""Optional Python diagnostics through the existing bounded code-sandbox process runner."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool

from ..simulation_workspace import workspace_root
from ..specs import SideEffect, ToolSpec
from . import execution_tools as execution
from .tool_mapping import _Refused, _parts, _read_text


def diagnostics_available() -> bool:
    """Availability follows the same executable allow-list and fixed directories as shell_run."""
    try:
        execution.command_path("pyright")
        return True
    except (_Refused, OSError):
        return False


def diagnostics(paths: list[str], cwd: str = ".") -> list[dict[str, Any]] | dict:
    """Run pyright JSON output once, validating paths, size, and every diagnostic field."""
    try:
        if not isinstance(paths, list) or not 1 <= len(paths) <= 32:
            raise _Refused("path_not_allowed")
        cwd_parts = _parts(cwd)
        for path in paths:
            if not isinstance(path, str) or path.startswith(("-", "@")) or not path.endswith((".py", ".pyi")):
                raise _Refused("path_not_allowed")
            _read_text(cwd_parts + _parts(path))
        result = execution.run_process(["pyright", "--outputjson", *paths], cwd=cwd, timeout_s=60)
        if result["timed_out"]:
            return {"error": "lsp_timeout"}
        if result["truncated"] or result["exit_code"] not in {0, 1}:
            return {"error": "lsp_output_invalid"}
        raw = json.loads(result["stdout"])
        rows = raw["generalDiagnostics"]
        if not isinstance(rows, list):
            raise ValueError
        root = Path(workspace_root.get() or os.environ.get("ORCHESTRA_WORKSPACE", "")).resolve(strict=True)
        base = root.joinpath(*cwd_parts)
        output = []
        for row in rows[:200]:
            name, level, message = row["file"], row["severity"], row["message"]
            line = row["range"]["start"]["line"]
            if (not isinstance(name, str) or type(line) is not int or line < 0
                    or level not in {"error", "warning", "information"}
                    or not isinstance(message, str) or len(message) > 2000):
                raise ValueError
            location = Path(name)
            relative = (location if location.is_absolute() else base / location).resolve().relative_to(root).as_posix()
            _parts(relative)
            output.append({"file": relative, "line": line, "severity": level, "message": message})
        return output
    except _Refused as error:
        return {"error": str(error)}
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        return {"error": "lsp_output_invalid"}


@tool
def lsp_diagnostics(paths: list[str], cwd: str = ".") -> list[dict[str, Any]] | dict:
    """Return up to 200 Python diagnostics inside the code sandbox; no interactive LSP server."""
    return diagnostics(paths, cwd)


def lsp_tools() -> dict[str, tuple[BaseTool, ToolSpec]]:
    """Do not register diagnostics when pyright cannot run; jdtls is deliberately unavailable."""
    if not diagnostics_available():
        return {}
    return {lsp_diagnostics.name: (lsp_diagnostics, ToolSpec(name=lsp_diagnostics.name, side_effect=SideEffect.EXEC,
            sandbox="required", sandbox_name="orchestra-code", timeout_s=65))}
