"""Acceptance verdicts, bounded output, true subprocess leases and signed local-worker exercises."""
from contextlib import contextmanager
import json
import os
import subprocess
import sys
import time

import pytest
from langchain_core.tools import tool

from orchestra.filters.chain import FilterChain, build_chain
from orchestra.org import load_org
from orchestra.registry import build_packs, resolve
from orchestra.sandbox.base import ExecResult
from orchestra.sandbox.nemoclaw import acceptance as core, acceptance_live as live, cli
from orchestra.sandbox.nemoclaw.acceptance_exercises import OwnedWorkspace, exec_check, transfer_check, web_check
from orchestra.sandbox.nemoclaw.worker import Worker
from orchestra.sandbox.nemoclaw.workspace_transfer import push, pull, delete
from orchestra.security.capability import CapabilityAuthority
from orchestra.security.fetch_error import WebFetchError
from orchestra.specs import EgressRule, ToolSpec


@pytest.mark.parametrize('phase',core.STEPS)
@pytest.mark.parametrize('changed',['PASS','FAIL','INCOMPLETE','SKIP'])
def test_phase_verdicts_and_independent_continuation(phase,changed):
    calls = []
    def check(name):
        calls.append(name)
        return changed if name == phase else 'PASS'
    results = core.run_steps(check)
    expected = ('INCOMPLETE' if phase == 'lock' and changed != 'PASS' else
                'FAIL' if changed == 'FAIL' else 'INCOMPLETE' if changed == 'INCOMPLETE' or changed == 'SKIP' and phase in core.REQUIRED else 'PASS')
    if phase == 'lock' and changed == 'FAIL':
        expected = 'FAIL'
    assert core.verdict(results) == expected
    assert calls == (['lock'] if phase == 'lock' and changed != 'PASS' else list(core.STEPS))


@pytest.mark.parametrize('value',[None,{},[],True,'PASS\nsecret',object()])
def test_unknown_outputs_never_become_diagnostic_text(value):
    results = dict.fromkeys(core.STEPS,'PASS')
    results['web'] = value
    output = core.render(results)
    assert 'ACCEPTANCE=INCOMPLETE' in output
    assert 'secret' not in output and '<object' not in output


def test_missing_steps_and_exception_are_incomplete_and_later_checks_run():
    assert core.verdict({}) == 'INCOMPLETE'
    called = []
    def check(name):
        called.append(name)
        if name == 'deadline':
            raise RuntimeError('private path /secret must not appear')
        return 'PASS'
    results = core.run_steps(check)
    assert called[-1] == 'cleanup' and 'private' not in core.render(results)
    assert results['deadline'] == 'INCOMPLETE'


@pytest.mark.parametrize('output,code,want',[
    ('WORKSPACE=PASS\n',0,'PASS'),('private data\nWORKSPACE=PASS\n',0,'PASS'),
    ('WORKSPACE=PASS\nWORKSPACE=PASS\n',0,'INCOMPLETE'),('WORKSPACE=PASS\n',1,'INCOMPLETE'),
    ('WORKSPACE=FAIL\nWORKSPACE=PASS\n',0,'FAIL'),('WORKSPACE=PASS extra\n',0,'INCOMPLETE'),
    ('WORKSPACE=INCOMPLETE\n',2,'INCOMPLETE'),('',0,'INCOMPLETE')])
def test_subprocess_markers_cannot_spoof_success(output,code,want):
    assert core.marker_status(output,code,'WORKSPACE') == want


def test_report_is_private_unique_sanitized_and_persistence_is_required(tmp_path,capsys):
    results = dict.fromkeys(core.STEPS,'PASS')
    assert core.finish(results,tmp_path/'reports') == 0
    output = capsys.readouterr().out
    files = list((tmp_path/'reports').glob('*.txt'))
    assert len(files) == 1 and files[0].read_text() == output and files[0].stat().st_mode & 0o077 == 0
    def fail(*args):
        raise OSError('/private/location secret')
    assert core.finish(results,tmp_path,writer=fail) == 2
    assert 'ACCEPTANCE=INCOMPLETE' in capsys.readouterr().out


def test_native_locks_and_cli_processes_are_conservatively_busy(tmp_path,monkeypatch):
    home,proc = tmp_path/'home',tmp_path/'proc'
    home.mkdir();proc.mkdir()
    monkeypatch.delenv('NEMOCLAW_LOCK',raising=False)
    assert not live.external_lock_busy(home,proc=proc)
    lock = home/'.nemoclaw-portable-host.lock'
    lock.mkdir()
    assert live.external_lock_busy(home,proc=proc)
    lock.rmdir()
    process = proc/'123';process.mkdir()
    (process/'cmdline').write_bytes(b'/usr/bin/node\0/opt/nemoclaw.js\0status\0')
    assert live.external_lock_busy(home,proc=proc)


def test_cli_lease_can_be_inherited_but_outsiders_remain_blocked(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,'_LOCK_PATH',tmp_path/'cli.lock')
    child = 'from orchestra.sandbox.nemoclaw.cli import _single_flight;import time\nwith _single_flight(time.monotonic()+0.1): print("acquired")'
    env = {**os.environ,'ORCHESTRA_NEMOCLAW_CLI_LOCK':str(cli._LOCK_PATH),'PYTHONDONTWRITEBYTECODE':'1'}
    env.pop(cli.CLI_LOCK_FD_ENV,None)
    with cli.cli_lease(time.monotonic()+0.2) as fd:
        outsider = subprocess.run([sys.executable,'-c',child],capture_output=True,text=True,env=env,timeout=10)
        assert outsider.returncode != 0 and 'cli_busy' in outsider.stderr
        delegated = cli._run_bounded([sys.executable,'-c',child],timeout=10,input_text=None,
                                    env={**env,cli.CLI_LOCK_FD_ENV:str(fd)})
        assert delegated.returncode == 0 and delegated.stdout == 'acquired\n'
        outsider = subprocess.run([sys.executable,'-c',child],capture_output=True,text=True,env=env,timeout=10)
        assert outsider.returncode != 0
    after = subprocess.run([sys.executable,'-c',child],capture_output=True,text=True,env=env,timeout=10)
    assert after.returncode == 0


@pytest.fixture
def local_worker(tmp_path,monkeypatch):
    from orchestra.catalog import execution_tools as execution
    workspace = tmp_path/'workspace';workspace.mkdir()
    monkeypatch.setenv('ORCHESTRA_WORKSPACE',str(workspace))
    monkeypatch.delenv('ORCHESTRA_WORKER_SANDBOX',raising=False)
    monkeypatch.delenv('ORCHESTRA_WEB_ALLOW_HOSTS',raising=False)
    original = execution.command_path
    monkeypatch.setattr(execution,'command_path',lambda name:sys.executable if name == 'python' else original(name))
    org = load_org('orgs/claude_dev_full.yaml')
    resolved = resolve(org,build_packs(org.domains,{}))
    grants = {agent.name:set(agent.tools) for agent in resolved.org.agents.values()}
    authority = CapabilityAuthority(b'k'*32,grants)
    worker = Worker('orchestra-code',resolved.tools,build_chain(resolved.filter_specs,resolved.filter_impls),
                    journal=tmp_path/'worker.sqlite',grants=grants,authority=authority)
    class Runner:
        def exec(self,request):
            request.capability_token = authority.issue(request.model_dump())
            return ExecResult.model_validate_json(worker.handle(request.model_dump_json()))
    def exchange(operation,name,token,payload=b''):
        body = b''
        if operation == 'push':
            push(workspace,name,payload,token)
        elif operation == 'pull':
            body = pull(workspace,name,token)
        elif operation == 'delete':
            delete(workspace,name,token)
        else:
            raise ValueError
        return {'ok':True,'size':len(body)},body
    return Runner(),exchange,workspace,tmp_path/'receipts'


def test_transfer_runs_through_signed_worker_and_token_cleanup(local_worker):
    runner,exchange,workspace,receipts = local_worker
    assert transfer_check(runner,exchange,receipts) == 'PASS'
    assert list(workspace.iterdir()) == [] and list(receipts.iterdir()) == []


def test_exec_checks_real_writes_denied_command_and_grandchild_termination(local_worker):
    runner,exchange,workspace,receipts = local_worker
    assert exec_check(runner,exchange,receipts) == 'PASS'
    assert list(workspace.iterdir()) == [] and list(receipts.iterdir()) == []


def test_uncertain_push_retains_private_receipt_and_never_claims_cleanup(tmp_path):
    def uncertain(*args):
        raise RuntimeError('untrusted private payload')
    fixture = OwnedWorkspace(uncertain,tmp_path)
    with pytest.raises(RuntimeError):
        fixture.open()
    assert not fixture.close() and fixture.receipt.is_file()
    assert fixture.receipt.stat().st_mode & 0o077 == 0


def test_forged_delete_ack_is_not_success(local_worker):
    runner,exchange,workspace,receipts = local_worker
    def forged(operation,*args):
        return ({'ok':False,'size':0},b'') if operation == 'delete' else exchange(operation,*args)
    assert transfer_check(runner,forged,receipts) == 'INCOMPLETE'
    assert list(receipts.iterdir()) and list(workspace.iterdir())
    receipt = next(receipts.glob('*.json'))
    delete(workspace,receipt.stem,json.loads(receipt.read_text())['token'])


def test_web_step_uses_signed_worker_and_rejects_undeclared_url(tmp_path):
    @tool
    def web_fetch(url:str)->dict:
        """Local response fixture, never a real network request."""
        if url != 'https://docs.unit.test/':
            raise WebFetchError('url_not_allowed')
        return {'url':url,'status':200,'text':'safe fixture'}
    spec = ToolSpec(name='web_fetch',sandbox='required',sandbox_name='orchestra-web',
                    egress=[EgressRule(host='docs.unit.test',rules=[{'method':'GET','path':'/**'}])])
    grants = {'web_reader':{'web_fetch'}}
    authority = CapabilityAuthority(b'w'*32,grants)
    worker = Worker('orchestra-web',{'web_fetch':(web_fetch,spec)},FilterChain([]),journal=tmp_path/'web.sqlite',grants=grants,authority=authority)
    class Runner:
        def exec(self,request):
            request.capability_token = authority.issue(request.model_dump())
            return ExecResult.model_validate_json(worker.handle(request.model_dump_json()))
    assert web_check(Runner(),['docs.unit.test']) == 'PASS'
    assert web_check(Runner(),[]) == 'SKIP'


def test_live_adapter_uses_fixed_scripts_quick_limits_and_box_guards(monkeypatch):
    class Transport:
        def exchange(self,*args):
            return '{"ok":false,"error":"worker_tool_forbidden"}'
        def close(self):
            pass
    class Runner:
        cli = object()
        transport = Transport()
        def status(self,box):
            return {'ok':True}
    checks = live.LiveChecks(99,quick=True)
    checks.runners = {box:Runner() for box in live.BOXES};checks._built = set(live.BOXES)
    commands = []
    checks.command = lambda script,marker,**kw:commands.append((script,marker,kw)) or 'PASS'
    monkeypatch.setattr(live,'external_lock_busy',lambda:False)
    monkeypatch.setattr(live,'_run_bounded',lambda *a,**kw:subprocess.CompletedProcess([],0,'raw private text',''))
    monkeypatch.setattr(live,'transfer_check',lambda *a:'PASS')
    monkeypatch.setattr(live,'exec_check',lambda *a:'PASS')
    monkeypatch.setenv('PAYMENT_PROVIDER','mock')
    monkeypatch.delenv('ORCHESTRA_WEB_ALLOW_HOSTS',raising=False)
    result = core.run_steps(checks)
    assert core.verdict(result) == 'PASS' and result['web'] == 'SKIP'
    assert all('--clean' not in str(command) and '--yes' not in str(command) for command in commands)
    load = next(command for command in commands if command[0] == 'nemoclaw_load_check.py')
    assert load[2]['args'] == ('--requests','3','--callers','1','--workers','1')


def test_unverified_cli_cannot_touch_any_sandbox(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(live,'ROOT',tmp_path)
    monkeypatch.delenv('NEMOCLAW_EXEC_VERIFIED',raising=False)
    def forbidden(*args,**kwargs):
        raise AssertionError('attempted live call')
    monkeypatch.setattr(live,'suite_lease',forbidden)
    assert live.main([]) == 2
    output = capsys.readouterr().out
    assert 'ACCEPTANCE=INCOMPLETE' in output and str(tmp_path) not in output


def test_absence_and_unknown_status_are_distinct_and_drift_is_refreshed():
    class Runner:
        current = {'ok':True}
        def status(self,box):
            return dict(self.current)
    runner = Runner()
    checks = live.LiveChecks(99)
    checks.runners = {box:runner for box in live.BOXES};checks._built = set(live.BOXES)
    assert checks('drift') == 'PASS'
    runner.current = {'ok':False,'error':'policy_drift'}
    assert checks('drift') == 'FAIL'
    runner.current = {'ok':False,'error':'sandbox_not_found'}
    checks._states.clear()
    assert checks.available('orchestra-payments') == 'SKIP'
    runner.current = {'ok':False,'error':'policy_unavailable'}
    checks._states.clear()
    assert checks.available('orchestra-payments') == 'INCOMPLETE'


def test_cleanup_occurs_inside_lease_and_cannot_false_pass(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(live,'ROOT',tmp_path)
    key = tmp_path/'master.key';key.write_bytes(b'x'*32)
    monkeypatch.setenv('ORCHESTRA_CAPABILITY_KEY_FILE',str(key))
    monkeypatch.setenv('NEMOCLAW_TRANSPORT','ssh_stream')
    monkeypatch.setenv('NEMOCLAW_EXEC_VERIFIED','1')
    monkeypatch.setenv('ORCHESTRA_SANDBOX','nemoclaw')
    held = [False]
    @contextmanager
    def lease():
        held[0] = True
        try:
            yield 99
        finally:
            held[0] = False
    class Checker:
        def __init__(self,*args,**kwargs):
            pass
        def __call__(self,name):
            return 'PASS'
        def close(self):
            assert held[0]
            return False
    monkeypatch.setattr(live,'suite_lease',lease)
    monkeypatch.setattr(live,'LiveChecks',Checker)
    assert live.main([]) == 2
    assert 'STEP cleanup INCOMPLETE' in capsys.readouterr().out
    assert not held[0]


def test_cli_cold_start_help_is_offline_and_contains_no_local_paths():
    result = subprocess.run([sys.executable,'-I',str(live.ROOT/'scripts/nemoclaw_acceptance.py'),'--help'],
                            capture_output=True,text=True,timeout=20,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    assert result.returncode == 0 and '--quick' in result.stdout and str(live.ROOT) not in result.stdout


def test_timeout_kills_a_grandchild_ignoring_term_and_holding_inherited_fds(tmp_path):
    started,escaped = tmp_path/'started',tmp_path/'escaped'
    child = ('import signal,time;from pathlib import Path;signal.signal(signal.SIGTERM,signal.SIG_IGN);'
             f'Path({str(started)!r}).write_text("ready");time.sleep(3);Path({str(escaped)!r}).write_text("escaped")')
    parent = f'import subprocess,sys,time;subprocess.Popen([sys.executable,"-c",{child!r}]);time.sleep(30)'
    with pytest.raises(subprocess.TimeoutExpired):
        cli._run_bounded([sys.executable,'-c',parent],timeout=1,input_text=None)
    assert started.is_file()
    time.sleep(3.2)
    assert not escaped.exists()


@pytest.mark.parametrize('mode',['off','fake',''])
def test_acceptance_never_executes_sandbox_tools_in_off_or_fake_mode(tmp_path,monkeypatch,capsys,mode):
    monkeypatch.setattr(live,'ROOT',tmp_path)
    monkeypatch.setenv('ORCHESTRA_SANDBOX',mode)
    monkeypatch.setenv('NEMOCLAW_TRANSPORT','ssh_stream')
    monkeypatch.setenv('NEMOCLAW_EXEC_VERIFIED','1')
    def forbidden(*args,**kwargs):
        raise AssertionError('live lease must not be acquired')
    monkeypatch.setattr(live,'suite_lease',forbidden)
    assert live.main([]) == 2
    assert 'STEP lock INCOMPLETE' in capsys.readouterr().out
