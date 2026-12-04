"""Read the pinned pure-data security-guidance definitions, never its hook entry point."""
from __future__ import annotations

from functools import lru_cache
import importlib.util
from pathlib import Path
import re

from third_party.multi_agent_module_lib.guardrail import scan


@lru_cache(maxsize=1)
def patterns() -> list[dict]:
    """Load only the vendored constant module after normal plugin admission checks."""
    path = Path(__file__).resolve().parents[2] / "third_party/claude_plugins/plugins/security-guidance/hooks/patterns.py"
    spec = importlib.util.spec_from_file_location("orchestra_security_pattern_data", path)
    if spec is None or spec.loader is None or path.is_symlink():
        raise ValueError("security_patterns_unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = getattr(module, "SECURITY_PATTERNS", None)
    if not isinstance(result, list) or any(not isinstance(item, dict) for item in result):
        raise ValueError("security_patterns_unavailable")
    return result


def code_findings(path: str, text: str) -> list[str]:
    """Return rule identifiers only, using original path predicates and bounded supplied text."""
    findings = {item.rule_id for item in scan(text)}
    for item in patterns():
        if callable(item.get("path_filter")) and not item["path_filter"](path):
            continue
        matched = callable(item.get("path_check")) and item["path_check"](path)
        matched |= any(value in text for value in item.get("substrings", []))
        matched |= bool(item.get("regex") and re.search(item["regex"], text))
        if matched:
            name = item.get("ruleName")
            if not isinstance(name, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name) is None:
                raise ValueError("security_pattern_invalid")
            findings.add(name)
    return sorted(findings)
