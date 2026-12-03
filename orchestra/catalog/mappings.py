"""Explain original and generated agent adapters without importing domain code."""
from typing import Any


def agent_mappings(catalog: Any) -> list[dict[str, str]]:
    """Preserve source catalog counts while exposing opt-in runtime mappings separately."""
    rows = []
    for identifier, entry in sorted(catalog.agents.items()):
        plugin, name = identifier.split("/", 1)
        if plugin == "pr-review-toolkit":
            target, state = name.replace("-", "_"), "ported"
        elif plugin == "feature-dev":
            target = {"code-explorer": "code_explorer", "code-architect": "feature_architect",
                      "code-reviewer": "feature_reviewer"}.get(name, "")
            state = "ported" if target else "unavailable"
        elif plugin == "plugin-dev" and name in {"agent-creator", "plugin-validator", "skill-reviewer"} or identifier == "hookify/conversation-analyzer":
            target, state = "platform_" + name.replace("-", "_"), "ported:opt-in"
        else:
            target, state = "", "unavailable"
        rows.append({"source": identifier, "target": target, "state": state})
    rows += [{"source": "generated:feature-dev/commands/feature-dev.md", "target": "feature_implementer", "state": "generated:opt-in"},
             {"source": "generated:claude-md-management", "target": "platform_docs_steward", "state": "generated:opt-in"}]
    return rows
