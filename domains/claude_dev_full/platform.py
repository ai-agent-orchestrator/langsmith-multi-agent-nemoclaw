"""Bounded platform agent declarations sourced from inert vendored prompts."""
from pathlib import Path
from orchestra.catalog.assets import read_asset
from orchestra.catalog.frontmatter import parse_markdown
from orchestra.org import REPO_ROOT
from orchestra.specs import AgentSpec

PLATFORM_IDS = ("plugin-dev/agent-creator", "plugin-dev/plugin-validator", "plugin-dev/skill-reviewer",
                "hookify/conversation-analyzer")


def platform_agents(plugins: Path) -> dict[str, AgentSpec]:
    """Assign skill reads only to plugin-dev; keep analyzer and docs proposals tool-free."""
    agents: dict[str, AgentSpec] = {}
    for identifier in PLATFORM_IDS:
        plugin, source = identifier.split("/")
        path = plugins / plugin / "agents" / (source + ".md")
        prompt = parse_markdown(read_asset(path, plugins), source)
        tools = ["load_skill", "load_skill_reference"] if plugin == "plugin-dev" else []
        rule = ("Only use the registered READ skill tools. No shell or writes." if tools else
                "Read only the summary provided in the current request. Do not query LangSmith or any service.")
        agents[identifier] = AgentSpec(id=identifier, name="platform_" + source.replace("-", "_"), tools=tools,
                                      prompt=prompt.body + "\n---\n" + rule, model=prompt.model,
                                      description=prompt.description[:300], source=path.relative_to(REPO_ROOT).as_posix())
    identifier = "claude-md-management/docs_steward"
    agents[identifier] = AgentSpec(id=identifier, name="platform_docs_steward", source="generated:claude-md-management",
        description="Propose AGENTS.md improvements as diff text only", prompt="Based only on the supplied summary, "
        "propose an AGENTS.md improvement as unified diff text. Do not write files, invoke tools, or claim a change was applied.")
    return agents
