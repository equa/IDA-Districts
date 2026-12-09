# coding=utf-8
"""OpenSpec change ai-modelling-jobs: tool kinds, the project's "Read only", the job tools"""
import time
from types import SimpleNamespace

import pytest
from qgis.PyQt.QtWidgets import QApplication

from districts.ai import access
from districts.mcp import jobs
from districts.mcp import tools as mcp_tools

JOB_TOOLS = {'run_pipe_laying', 'run_topology', 'run_pipe_sizing', 'build_model', 'run_simulation', 'load_results'}
WRITES = {'solver_debug'} | JOB_TOOLS


def settings(**changes):
    base = dict(access.emptySettings(), allowed=True, providers=['anthropic'], read_only=True)
    base.update(changes)
    return base


@pytest.fixture
def ctx(monkeypatch):
    plugin = SimpleNamespace(config={'projectName': 'p', 'versionName': 'v'}, cur=None)
    context = mcp_tools.ToolContext(plugin)
    state = {'settings': settings()}
    monkeypatch.setattr(context, 'aiSettings', lambda: state['settings'])
    return SimpleNamespace(tool=context, state=state)


def test_kinds_in_the_registry():
    kinds = {t['name']: t['kind'] for t in mcp_tools.TOOLS}
    assert {n for n, k in kinds.items() if k == 'writes'} >= WRITES
    assert set(kinds.values()) <= {'read', 'writes'}
    listed = {t['name']: t['annotations']['readOnlyHint'] for t in mcp_tools.listTools()}
    assert all(listed[n] == (kinds[n] == 'read') for n in kinds)


def test_old_settings_read_as_read_only():
    assert access.emptySettings()['read_only'] is True
    assert not access.toolAllowed(settings(), 'solver_debug', 'anthropic', 'writes')
    assert access.toolAllowed(settings(read_only=False), 'solver_debug', 'anthropic', 'writes')
    assert access.toolAllowed(settings(), 'run_checks', 'anthropic', 'read')


def test_writing_tool_refused_while_read_only(ctx):
    with pytest.raises(mcp_tools.ToolError, match='read only is on in project p'):
        mcp_tools.checkPermission(ctx.tool, 'solver_debug')
    mcp_tools.checkPermission(ctx.tool, 'run_checks')
    ctx.state['settings'] = settings(read_only=False)
    mcp_tools.checkPermission(ctx.tool, 'solver_debug')


def test_switched_off_wins_over_read_only_message(ctx):
    ctx.state['settings'] = settings(read_only=False, disabled_tools=['solver_debug'])
    with pytest.raises(mcp_tools.ToolError, match='switched off'):
        mcp_tools.checkPermission(ctx.tool, 'solver_debug')


def test_writing_tools_not_offered_to_the_chat_while_read_only(ctx):
    names = {t['name'] for t in mcp_tools.allowedTools(ctx.tool)}
    assert 'run_checks' in names and not names & WRITES
    ctx.state['settings'] = settings(read_only=False)
    assert WRITES <= {t['name'] for t in mcp_tools.allowedTools(ctx.tool)}


# ---------------- the job runner with a fake job ----------------
class FakeDialog:
    def __init__(self):
        self.process_running = False
        self.closed = False
        self.worker = None

    def close(self):
        self.closed = True


class FakeKind(jobs.JobKind):
    """a job whose dialog runs until finish() is called"""
    name, saves = 'build_model', True

    def __init__(self, fail_configure=False, message=None):
        self.fail_configure, self.message = fail_configure, message
        self.dialogs, self.saved, self.started = [], [], []

    def title(self):
        return 'Fake job'

    def open(self, plugin):
        self.dialogs.append(FakeDialog())
        return self.dialogs[-1]

    def configure(self, dlg, args):
        if self.fail_configure:
            raise mcp_tools.ToolError('no submodel checked')

    def overwrites(self, plugin, dlg):
        return 'It replaces 412 diameters.'

    def start(self, plugin, dlg):
        self.started.append(dlg)
        dlg.process_running = True

    def save(self, plugin, dlg):
        self.saved.append(dlg)

    def result(self, plugin, dlg):
        return {'lines': 412}


def finish(dlg, message=None, job=None):
    if message:
        job.onBar(SimpleNamespace(title=lambda: 'Error', text=lambda: message, level=lambda: 2))
    dlg.process_running = False


def wait_state(job, states, timeout=5):
    end = time.time() + timeout
    while job.state not in states and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.05)
    assert job.state in states, job.status()


@pytest.fixture
def jobctx(ctx, monkeypatch):
    kind = FakeKind()
    monkeypatch.setitem(jobs.KINDS, 'build_model', kind)
    monkeypatch.setattr(jobs, 'START_GRACE_S', 0.0)
    monkeypatch.setattr(jobs, 'POLL_MS', 20)
    monkeypatch.setattr(jobs, 'CURRENT', [])
    monkeypatch.setattr(ctx.tool, 'jobRunning', lambda: False)
    ctx.state['settings'] = settings(read_only=False)
    asked = []

    def answer(choice):
        def ask(text, choices):
            asked.append((text, [c[0] for c in choices]))
            return choice
        monkeypatch.setattr(ctx.tool, 'ask', ask, raising=False)
    answer(None)
    yield SimpleNamespace(tool=ctx.tool, kind=kind, asked=asked, answer=answer)
    job = jobs.currentJob()
    if job is not None:
        job.end('stopped')


def test_job_declined_changes_nothing(jobctx):
    with pytest.raises(mcp_tools.ToolError, match='declined the job'):
        mcp_tools.callTool(jobctx.tool, 'build_model', {})
    text, choices = jobctx.asked[0]
    assert 'version v' in text and '412 diameters' in text and choices == ['run', 'copy', 'cancel']
    assert jobctx.kind.dialogs[0].closed and not jobctx.kind.started and jobs.currentJob() is None


def test_invalid_options_refused_before_asking(jobctx):
    jobctx.kind.fail_configure = True
    with pytest.raises(mcp_tools.ToolError, match='no submodel'):
        mcp_tools.callTool(jobctx.tool, 'build_model', {})
    assert not jobctx.asked


def test_job_runs_saves_and_reports(jobctx):
    jobctx.answer('run')
    out = mcp_tools.callTool(jobctx.tool, 'build_model', {})
    assert out['state'] == 'running' and out['version'] == 'v' and 'job_status' in out['next']
    dlg = jobctx.kind.dialogs[0]
    assert jobctx.kind.started == [dlg] and not dlg.closed, 'the dialog set up before the question runs the job'
    assert mcp_tools.callTool(jobctx.tool, 'job_status', {'job': out['job']})['state'] == 'running'
    # a second job while the first runs: refused without a question
    with pytest.raises(mcp_tools.ToolError, match='still running'):
        mcp_tools.callTool(jobctx.tool, 'build_model', {})
    assert len(jobctx.asked) == 1
    finish(dlg)
    job = jobs.JOBS[out['job']]
    wait_state(job, ('finished', 'failed'))
    status = mcp_tools.callTool(jobctx.tool, 'job_status', {})
    assert status['state'] == 'finished' and status['result'] == {'lines': 412} and jobctx.kind.saved == [dlg]


def test_failed_job_is_not_saved(jobctx):
    jobctx.answer('run')
    out = mcp_tools.callTool(jobctx.tool, 'build_model', {})
    job = jobs.JOBS[out['job']]
    finish(jobctx.kind.dialogs[0], 'Please check your inputs!', job)
    wait_state(job, ('finished', 'failed'))
    assert job.state == 'failed' and 'check your inputs' in job.status()['error'] and not jobctx.kind.saved


def test_stopped_by_the_user(jobctx):
    jobctx.answer('run')
    out = mcp_tools.callTool(jobctx.tool, 'build_model', {})
    jobs.currentJob().stop()
    assert mcp_tools.callTool(jobctx.tool, 'job_status', {'job': out['job']})['state'] == 'stopped'
    assert jobs.currentJob() is None


def test_job_refused_while_read_only(jobctx, ctx):
    ctx.state['settings'] = settings(read_only=True)
    with pytest.raises(mcp_tools.ToolError, match='read only'):
        mcp_tools.callTool(jobctx.tool, 'build_model', {})
    assert not jobctx.asked and not jobctx.kind.dialogs


def test_one_question_at_a_time(jobctx, monkeypatch):
    inner = []

    def ask(text, choices):
        with pytest.raises(mcp_tools.ToolError, match='being asked'):
            mcp_tools.callTool(jobctx.tool, 'build_model', {})
        inner.append(True)
        return None
    monkeypatch.setattr(jobctx.tool, 'ask', ask, raising=False)
    with pytest.raises(mcp_tools.ToolError, match='declined'):
        mcp_tools.callTool(jobctx.tool, 'build_model', {})
    assert inner and mcp_tools.ASKING == []


def test_copy_name_is_the_lowest_free():
    class Cur:
        def execute(self, sql, params):
            self.params = params

        def fetchall(self):
            return [{'name': 'base_ai1'}, {'name': 'base_ai3'}]
    assert jobs.freeCopyName(Cur(), 'base') == 'base_ai2'
