"""Per-thread ephemeral todos, real fake-pyright execution, optional style and guarded fake CLI."""
import json
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
import pytest

from orchestra.backends.base import model_messages
from orchestra.catalog import execution_tools as execution, lsp_tools as lsp
from orchestra.catalog.cli_agents import cli_available
from orchestra.catalog.task_memory import TaskMemory, make_todo_tools
from orchestra.filters.chain import build_chain
from orchestra.filters.builtin import BUILTIN_FILTERS
from orchestra.models.factory import ScriptedModelFactory
from orchestra.org import load_org
from orchestra.patterns.hierarchical_graph import build_hierarchical_app
from orchestra.registry import build_packs, resolve
from orchestra.runtime import Runtime
from orchestra.sandbox.fake import FakeSandboxRunner
from orchestra.service import OrchestraService
from orchestra.specs import AgentSpec, FilterSpec, TeamSpec


def test_todos_are_runtime_and_thread_local_and_do_not_create_graph_state_channels():
    memory = TaskMemory()
    tool = make_todo_tools(memory)['todo_write'][0]
    graph = StateGraph(MessagesState)
    graph.add_node('write', lambda state: {'messages':[AIMessage(content=json.dumps(tool.invoke({'todos':json.loads(state['messages'][-1].content)})))]})
    graph.add_edge(START,'write')
    graph.add_edge('write',END)
    app = graph.compile()
    for thread in ('one','two'):
        result = app.invoke({'messages':[HumanMessage(content=json.dumps([{'id':thread,'text':'task','status':'pending'}]))]},
                            {'configurable':{'thread_id':thread}})
        assert set(result) == {'messages'}
        assert 'updated' in result['messages'][-1].content
    assert memory.read('one')[0]['id'] == 'one' and memory.read('two')[0]['id'] == 'two'
    copy = memory.read('one')
    copy[0]['text'] = 'changed'
    assert memory.read('one')[0]['text'] == 'task'
    assert TaskMemory().read('one') == []


@pytest.mark.parametrize('todos', [[{'id':'a','text':'x'*201,'status':'pending'}],
                                  [{'id':'a','text':'x','status':'unknown'}],
                                  [{'id':'a','text':'x','status':'pending'}]*51,
                                  [{'id':'a','text':'x','status':'pending'}]*2])
def test_invalid_todo_update_does_not_replace_prior_state(todos):
    memory = TaskMemory()
    original = [{'id':'a','text':'old','status':'pending'}]
    assert memory.replace('one', original) == {'updated':1}
    assert memory.replace('one', todos) == {'error':'todo_invalid'}
    assert memory.read('one') == original


@pytest.fixture
def pyright_fixture(tmp_path, monkeypatch):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    (workspace / 'app.py').write_text('value = 1\n')
    monkeypatch.setenv('ORCHESTRA_WORKSPACE', str(workspace))
    binary = tmp_path / 'pyright'
    binary.write_text('''#!/usr/bin/python3
import json, os, sys
from pathlib import Path
Path("observed.json").write_text(json.dumps({"args":sys.argv[1:],"secret":os.environ.get("LANGSMITH_API_KEY")}))
print(json.dumps({"generalDiagnostics":[{"file":str(Path.cwd()/"app.py"),"severity":"warning","message":"Check value","range":{"start":{"line":0}}}]}))
sys.exit(1)
''')
    binary.chmod(0o755)
    original = execution.command_path
    monkeypatch.setattr(execution,'command_path',lambda name:str(binary) if name == 'pyright' else original(name))
    monkeypatch.setenv('LANGSMITH_API_KEY','must-not-leave-parent')
    return workspace


def test_real_fake_pyright_uses_bounded_runner_and_clean_environment(pyright_fixture):
    assert lsp.diagnostics_available()
    assert lsp.diagnostics(['app.py']) == [{'file':'app.py','line':0,'severity':'warning','message':'Check value'}]
    observed = json.loads((pyright_fixture/'observed.json').read_text())
    assert observed == {'args':['--outputjson','app.py'],'secret':None}


@pytest.mark.parametrize('path',['../app.py','/etc/passwd','--help','@args.py','.env','app.txt'])
def test_lsp_paths_cannot_become_options_or_escape_workspace(pyright_fixture,path):
    assert 'error' in lsp.diagnostics([path])
    assert not (pyright_fixture/'observed.json').exists()


def test_lsp_is_unavailable_without_an_allowlisted_binary(monkeypatch):
    def unavailable(name):
        from orchestra.catalog.tool_mapping import _Refused
        raise _Refused('command_unavailable')
    monkeypatch.setattr(execution,'command_path',unavailable)
    assert not lsp.diagnostics_available() and lsp.lsp_tools() == {}


def test_lsp_limits_diagnostics_and_rejects_invalid_output(pyright_fixture,monkeypatch):
    row = {'file':'app.py','severity':'warning','message':'bounded','range':{'start':{'line':0}}}
    output = {'exit_code':1,'stdout':json.dumps({'generalDiagnostics':[row]*201}),'stderr':'','timed_out':False,'truncated':False}
    monkeypatch.setattr(execution,'run_process',lambda *a,**kw:dict(output))
    assert len(lsp.diagnostics(['app.py'])) == 200
    output['stdout'] = '{not valid json'
    assert lsp.diagnostics(['app.py']) == {'error':'lsp_output_invalid'}
    output['timed_out'] = True
    assert lsp.diagnostics(['app.py']) == {'error':'lsp_timeout'}


def test_lsp_exec_off_is_a_preview_without_process_spawn(pyright_fixture):
    from orchestra.filters.chain import FilterChain
    from orchestra.filters.tool_wrapper import wrap_tool
    tool,spec = lsp.lsp_tools()['lsp_diagnostics']
    guarded = wrap_tool(tool,spec,FilterChain([]),Runtime(sandbox_mode='off'),agent='diagnostics')
    assert guarded.invoke({'paths':['app.py']})['data']['dry_run']
    assert not (pyright_fixture/'observed.json').exists()


def test_todo_thread_count_has_a_fixed_ceiling():
    memory = TaskMemory()
    for number in range(128):
        assert memory.replace(str(number),[{'id':'a','text':'task','status':'pending'}]) == {'updated':1}
    assert memory.replace('overflow',[{'id':'a','text':'task','status':'pending'}]) == {'error':'todo_thread_limit'}
    assert memory.read('overflow') == []


def test_output_style_is_opt_in_and_uses_a_system_message():
    off = build_chain([],BUILTIN_FILTERS)
    on = build_chain([FilterSpec(name='output_style',stages=['pre_model'])],BUILTIN_FILTERS)
    original = [HumanMessage(content='Explain the implementation')]
    assert not any(isinstance(message,SystemMessage) for message in model_messages(off,original,'worker'))
    prepared = model_messages(on,original,'worker')
    assert isinstance(prepared[0],SystemMessage) and 'Insight' in prepared[0].content
    assert len(original) == 1


@pytest.fixture
def cli_fixture(tmp_path,monkeypatch):
    workspace = tmp_path/'workspace'
    workspace.mkdir()
    binary = tmp_path/'claude'
    binary.write_text('''#!/usr/bin/python3
import json, os, sys
from pathlib import Path
if "--help" in sys.argv:
    print("--plugin-dir --output-format")
    sys.exit(0)
prompt = sys.stdin.read()
Path("cli-executed.json").write_text(json.dumps(sys.argv[1:]))
print(json.dumps({"result":"safe response","has_secret":bool(os.environ.get("PAYMENT_PROVIDER_KEY")),"stdin_used":bool(prompt)}))
''')
    binary.chmod(0o755)
    monkeypatch.setenv('ORCHESTRA_CLAUDE_BIN',str(binary))
    monkeypatch.setenv('ORCHESTRA_WORKSPACE',str(workspace))
    monkeypatch.setenv('ORCHESTRA_WORKER_SANDBOX','orchestra-code')
    monkeypatch.setenv('PAYMENT_PROVIDER_KEY','never-forward-this')
    return workspace


def cli_org():
    org = load_org('orgs/claude_dev_full.yaml')
    identifier = 'feature-dev/code-architect'
    return org.model_copy(update={'root':'director','teams':{'director':TeamSpec(name='director',members=[identifier])},
                                 'agents':{identifier:AgentSpec(id=identifier,name='feature_architect',exec='cli')}})


@pytest.mark.parametrize('backend',['prebuilt','v1'])
def test_declared_cli_exec_uses_guarded_code_sandbox_and_clean_environment(cli_fixture,backend):
    assert cli_available()
    runtime = Runtime(security_mode='closed',sandbox_mode='fake',sandbox=FakeSandboxRunner())
    factory = ScriptedModelFactory({'director':[{'tool_calls':[{'name':'transfer_to_feature_architect'}]}, {'content':'complete'}]},runtime.events)
    app = build_hierarchical_app(cli_org(),factory,runtime=runtime,backend=backend)
    result = OrchestraService(app).ask('Produce a safe architecture','cli-test')
    assert not result['blocked']
    calls = runtime.sandbox.calls
    assert len(calls) == 1 and calls[0].sandbox == 'orchestra-code' and calls[0].tool == 'cli_agent_feature_architect'
    executed = next(event.data['result']['data'] for event in runtime.events.of('tool') if event.data['tool'].startswith('cli_agent_'))
    assert executed == {'result':'safe response','has_secret':False,'stdin_used':True}
    assert (cli_fixture/'cli-executed.json').is_file()
    assert not factory.leftovers()


def test_cli_exec_off_is_dry_run_and_does_not_spawn_cli_agent(cli_fixture):
    runtime = Runtime(security_mode='closed',sandbox_mode='off')
    factory = ScriptedModelFactory({'director':[{'tool_calls':[{'name':'transfer_to_feature_architect'}]}, {'content':'preview only'}]},runtime.events)
    app = build_hierarchical_app(cli_org(),factory,runtime=runtime)
    OrchestraService(app).ask('Show a preview','cli-off')
    assert not (cli_fixture/'cli-executed.json').exists()
    assert next(event.data['result']['data']['dry_run'] for event in runtime.events.of('tool') if event.data['tool'].startswith('cli_agent_'))


def test_missing_cli_refuses_an_org_that_requires_it(monkeypatch):
    monkeypatch.setenv('ORCHESTRA_CLAUDE_BIN','/nonexistent/orchestra-claude')
    assert not cli_available()
    org = cli_org()
    with pytest.raises(ValueError,match='claude_cli_unavailable'):
        resolve(org,build_packs(org.domains,{}))


def test_cli_flags_are_feature_detected(cli_fixture,monkeypatch,tmp_path):
    binary = tmp_path/'incompatible-claude'
    binary.write_text('#!/usr/bin/python3\nprint("--output-format")\n')
    binary.chmod(0o755)
    monkeypatch.setenv('ORCHESTRA_CLAUDE_BIN',str(binary))
    assert not cli_available()
