"""Distribution and offline test configuration contracts (DESIGN §4, §13)."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Settings listed in design §13 (the design document is kept outside this repository).
DESIGN_SETTINGS = {
    "ANTHROPIC_API_KEY",
    "CLAUDE_BIN",
    "CLAUDE_PLUGINS_DIR",
    "NEMOCLAW_BIN",
    "NEMOCLAW_DISABLE_TELEMETRY",
    "NEMOCLAW_INFERENCE_BASE_URL",
    "NEMOCLAW_SANDBOX_CODE",
    "NEMOCLAW_SANDBOX_PAYMENTS",
    "NEMOCLAW_TRANSPORT",
    "OPENSHELL_BIN",
    "ORCHESTRA_AGENT_BACKEND",
    "ORCHESTRA_DOMAINS",
    "ORCHESTRA_FILTERS_OVERRIDE",
    "ORCHESTRA_LOCAL_BASE_URL",
    "ORCHESTRA_MODEL_HAIKU",
    "ORCHESTRA_MODEL_LOCAL",
    "ORCHESTRA_MODEL_OPUS",
    "ORCHESTRA_MODEL_PROVIDER",
    "ORCHESTRA_MODEL_SONNET",
    "ORCHESTRA_ORG",
    "ORCHESTRA_PRICE_TABLE",
    "ORCHESTRA_PRIVACY_ROUTE",
    "ORCHESTRA_SANDBOX",
    "ORCHESTRA_SECURITY_MODE",
    "ORCHESTRA_SKILL_MAX_CHARS",
    "ORCHESTRA_WORKSPACE",
    "PAYMENT_APPROVAL_KRW",
    "PAYMENT_MAX_KRW",
    "PAYMENT_PROVIDER",
    "PAYMENT_PROVIDER_HOST",
}


def test_distribution_includes_public_packages_and_extras():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert {"dev", "langsmith", "nemoclaw"} <= config["project"]["optional-dependencies"].keys()
    includes = config["tool"]["setuptools"]["packages"]["find"]["include"]
    assert {"orchestra*", "domains*", "travel_planner*"} <= set(includes)


def test_env_example_covers_design_settings():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    available = set(re.findall(r"^([A-Z][A-Z0-9_]+)=", example, re.MULTILINE))
    assert DESIGN_SETTINGS <= available


def test_external_integration_markers_are_excluded_by_default():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = config["tool"]["pytest"]["ini_options"]
    assert "not integration and not langsmith and not nemoclaw" in options["addopts"]
    assert options["testpaths"] == ["tests"]
    assert not (ROOT / "pytest.ini").exists()
