"""Operational previews select the complete org without changing legacy defaults or baking secrets."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def setup_script():
    spec = importlib.util.spec_from_file_location('final_setup',ROOT/'scripts/nemoclaw_worker_sandbox.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_complete_org_is_explicit_and_legacy_default_remains(tmp_path):
    setup = setup_script()
    base = 'python:3.11@sha256:'+'a'*64
    setup.stage_context(tmp_path/'legacy',base)
    setup.stage_context(tmp_path/'complete',base,code_org='claude_dev_full')
    assert '/orgs/claude_dev.yaml' in (tmp_path/'legacy/Dockerfile').read_text()
    current = (tmp_path/'complete/Dockerfile').read_text()
    assert current.count('/orgs/claude_dev_full.yaml') == 2
    assert (tmp_path/'complete/orgs/claude_dev_full.yaml').is_file()
    assert (tmp_path/'complete/orchestra/sandbox/nemoclaw/acceptance.py').is_file()


def test_preview_is_non_mutating_and_shows_full_org(capsys):
    setup = setup_script()
    assert setup.main(['--box','orchestra-code','--org','claude_dev_full','--print']) == 0
    text = capsys.readouterr().out
    assert 'ORG name=claude_dev_full' in text and 'cpu=2 memory=4Gi' in text


def test_payment_policy_host_is_operator_configured_but_keys_are_never_baked(tmp_path,monkeypatch):
    monkeypatch.setenv('PAYMENT_PROVIDER_HOST','pg.unit.test')
    monkeypatch.setenv('PAYMENT_PROVIDER_KEY','must-not-be-baked')
    setup_script().stage_context(tmp_path/'payments','python:3.11@sha256:'+'a'*64,sandbox='orchestra-payments')
    text = (tmp_path/'payments/Dockerfile').read_text()
    assert text.count('PAYMENT_PROVIDER_HOST=pg.unit.test') == 2
    assert 'must-not-be-baked' not in text and 'PAYMENT_PROVIDER_KEY=' not in text


def test_org_selection_cannot_cross_sandbox_domain(tmp_path):
    with pytest.raises(ValueError,match='code_organization_invalid'):
        setup_script().stage_context(tmp_path/'wrong','python:3.11@sha256:'+'a'*64,
                                     sandbox='orchestra-payments',code_org='claude_dev_full')
