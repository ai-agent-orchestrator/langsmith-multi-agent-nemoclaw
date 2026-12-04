"""Expand explicit repository-owned hookify rule declarations, without executing hooks."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..base import Action, Filter, FilterContext, FilterDecision
from .hookify_rules import HookifyRule, load_rule
from ...specs import FilterSpec


class ConfiguredRule:
    """Preserve the original standalone rule API and expose configured warnings as ALLOW."""

    def __init__(self, rule: HookifyRule) -> None:
        self.rule = rule
        self.name = rule.name

    def __call__(self, ctx: FilterContext) -> FilterDecision:
        data = dict(ctx.payload) if isinstance(ctx.payload, dict) else ctx.payload
        if isinstance(data, dict):
            if ctx.tool == "shell_run":
                data["command"] = " ".join(map(str, data.get("argv", [])))
            if ctx.tool == "fs_edit":
                data["new_text"] = data.get("new", "")
                data["old_text"] = data.get("old", "")
        from dataclasses import replace

        decision = self.rule(replace(ctx, payload=data))
        if decision.action == Action.MODIFY and self.rule.action == "warn":
            return FilterDecision(Action.ALLOW, reason=decision.reason)
        return decision


def expand_hookify(specs: list[FilterSpec], impls: dict[str, Callable[..., Filter]]) -> tuple[list[FilterSpec], dict[str, Callable[..., Filter]]]:
    """Validate up to fifty explicit no-link files under the repository root and expand their specs."""
    from ...org import REPO_ROOT

    expanded = []
    implementations = dict(impls)
    for spec in specs:
        if spec.name != "hookify":
            expanded.append(spec)
            continue
        rules = spec.params.get("rules")
        if set(spec.params) != {"rules"} or not isinstance(rules, list) or not 1 <= len(rules) <= 50:
            raise ValueError("hookify_rules_invalid")
        for name in rules:
            if not isinstance(name, str) or len(name) > 512 or "\\" in name or "\x00" in name:
                raise ValueError("hookify_path_invalid")
            path = Path(name)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("hookify_path_invalid")
            current = REPO_ROOT
            for component in path.parts:
                current /= component
                if current.is_symlink():
                    raise ValueError("hookify_path_invalid")
            current.resolve(strict=True).relative_to(REPO_ROOT.resolve())
            if current.stat().st_size > 64000:
                raise ValueError("hookify_rule_too_large")
            declaration, rule = load_rule(current)
            declaration = declaration.model_copy(update={"order": spec.order, "enabled": spec.enabled and declaration.enabled})
            expanded.append(declaration)
            configured = ConfiguredRule(rule)
            implementations[declaration.name] = lambda rule=configured: rule
    return expanded, implementations
