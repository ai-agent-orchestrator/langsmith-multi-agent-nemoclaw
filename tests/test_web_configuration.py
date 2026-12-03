"""Web registration, generated policy and read-only infrastructure-check controls."""
import importlib.util
from pathlib import Path

import pytest

from orchestra.catalog.web_tools import web_tools
from orchestra.catalog.tool_mapping import map_claude_tools
from orchestra.org import load_org
from orchestra.registry import build_packs, resolve
from orchestra.sandbox.nemoclaw import isolation_probe as probe, policy

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    spec = importlib.util.spec_from_file_location("web_setup", ROOT / "scripts/nemoclaw_worker_sandbox.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_registration_and_generated_preset_match_explicit_hosts(monkeypatch):
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "docs.unit.test")
    tools = web_tools()
    assert map_claude_tools(["WebFetch", "WebSearch"]) == (["web_fetch"], ["WebSearch"])
    specs = [item[1] for item in tools.values()]
    presets = policy.build_presets(specs, security_mode="closed")
    assert set(presets) == {"orchestra-web-egress"}
    assert policy.allowed_hostports(presets["orchestra-web-egress"]) == {"docs.unit.test:443"}
    assert policy.validate_presets(presets, tool_specs=specs) == []
    monkeypatch.delenv("ORCHESTRA_WEB_ALLOW_HOSTS")
    assert policy.build_presets([s for _, s in web_tools().values()], security_mode="closed") == {}


def test_web_image_stages_only_validated_hosts_and_explicit_org(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "docs.unit.test")
    setup = load_script()
    setup.stage_context(tmp_path / "image", "python:3.11@sha256:" + "a" * 64, sandbox="orchestra-web")
    dockerfile = (tmp_path / "image/Dockerfile").read_text()
    assert dockerfile.count("ORCHESTRA_WEB_ALLOW_HOSTS=docs.unit.test") == 2
    assert "/opt/orchestra/orgs/web_worker.yaml" in dockerfile
    assert (tmp_path / "image/domains/web/pack.py").is_file()
    assert (tmp_path / "image/orgs/web_worker.yaml").is_file()
    assert (tmp_path / "image/orchestra/catalog/web_tools.py").is_file()
    monkeypatch.delenv("ORCHESTRA_WEB_ALLOW_HOSTS")
    with pytest.raises(ValueError, match="web_hosts_required"):
        setup.stage_context(tmp_path / "empty", "python:3.11@sha256:" + "a" * 64, sandbox="orchestra-web")


def test_web_checks_require_positive_https_and_explicit_pg_refusal(monkeypatch):
    monkeypatch.setattr(probe, "inference_exchange", lambda *a, **kw: (200, "", b""))
    monkeypatch.setattr(probe, "proxy_refused", lambda *a, **kw: ("PASS", "status=403"))
    assert all(result[0] == "PASS" for result in probe.web_checks(("proxy", 1), ["docs.unit.test"], "pg.unit.test").values())
    assert probe.web_checks(None, ["docs.unit.test"], None)["web_allowed"][0] == "UNKNOWN"
    assert probe.web_checks(None, ["docs.unit.test"], None)["pg_refused"][0] == "UNKNOWN"
    monkeypatch.setattr(probe, "inference_exchange", lambda *a, **kw: (403, "", b""))
    assert probe.web_checks(("proxy", 1), ["docs.unit.test"], None)["web_allowed"][0] == "FAIL"


def test_web_org_requires_configuration(monkeypatch):
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "docs.unit.test")
    org = load_org(ROOT / "orgs/web_worker.yaml")
    resolved = resolve(org, build_packs(org.domains, {}))
    assert resolved.tools["web_fetch"][1].sandbox_name == "orchestra-web"
    monkeypatch.delenv("ORCHESTRA_WEB_ALLOW_HOSTS")
    with pytest.raises(ValueError):
        resolve(org, build_packs(org.domains, {}))
