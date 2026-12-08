# coding=utf-8
"""Solver output for the AI connection (OpenSpec change ai-solver-debug): SCREEN.TXT messages, step, folders, debug
command, trace search, and the tools solver_log and solver_trace.

    python -m pytest test/test_solver_log.py -v
"""
import os
import tempfile
import types

import pytest

from districts.utility_functions import solver_log as sl

HEADER = """
!  IDA Solver  Version DEB*5_a30_1904 10.37 (REV*5958+19-04)
!  Copyright (C) EQUA SIMULATION AB 1994-2023                  Size214173071

!  Command line:
!     I=IDA_LISP S/SCREEN.TXT

!  Method: Compact

!  Input file: IDA_LISP.IDA                        Run at 26-12-03 10:27:29

* Created by IDA Modeler 03.12.2026 10:27:24
* Source: {source}
*
"""
STEPS = """
 NStepTot    TIME|NSTP     H    ITER K JAC/C  Res_norm    DdyMax  at-i  xSteps
     0       0.0000000  2.778E-10  1 1   ##+  3.68E-06  6.01E-11  2872    0.00
     Event step
  TASK  9, # of events       5 , ev call no 3, # of tries  1, val  1.87E-06 -5.61E-06, in mod   65 Pipebundle_1901
 NStepTot    TIME|NSTP     H    ITER K JAC/C  Res_norm    DdyMax  at-i  xSteps
   601       23.860222  2.778E-10  1 1   ##+  5.18E-06  3.97E-06  2025    0.00
                   259     0.3773  2 2  J##R       665      1.22  1899    0.00
  TASK  9, # of events      15 , ev call no 3, # of tries  1, val  4.94E-08 -1.88E-07, in mod   66 Pipebundle_1905
"""


def screen(source='C:\\Projects\\p\\versions\\base1\\network_1', body=''):
    return HEADER.format(source=source) + STEPS + body


def test_header_steps_and_end():
    parsed = sl.parseScreen(screen(body='Integration done\n'))
    h = parsed['header']
    assert h['command_line'] == 'I=IDA_LISP S/SCREEN.TXT'
    assert h['input_file'] == 'IDA_LISP.IDA' and h['run_at'] == '26-12-03 10:27:29'
    assert h['source'].endswith('network_1') and h['solver'].startswith('IDA Solver')
    # the sub-iteration row (259 ...) is no step row
    assert parsed['last_step'] == {'step': 601, 'time_h': 23.860222, 'h': 2.778e-10, 'line': parsed['last_step']['line']}
    assert parsed['last_module']['name'] == 'Pipebundle_1905' and parsed['last_module']['number'] == 66
    assert parsed['finished'] and parsed['findings'] == []


@pytest.mark.parametrize('message, category', [
    ('Too many boundary conditions', 'boundary'),
    (' Conflicting boundary conditions involve: Pipebundle_1905.T', 'boundary'),
    (' Too few values on line 8761 in file climate.prn', 'boundary_file'),
    (' Two CausalOut variables connected: Sub_12.T Pipe_3.T', 'connection'),
    (' Circular connection: Ctrl_1.Y', 'connection'),
    ('   Linkable, but unconnected, variables', 'unconnected'),
    (' Singular matrix (\'DECOMP\')', 'singular'),
    (' Initial value calculation failed', 'initial_values'),
    (' Error in Modified Newton', 'newton'),
    (' System error: Timestep HNEW <= 0', 'step_size'),
    (' System error: No license available', 'license'),
    (' Unknown module type: GROUNDMO', 'model'),
])
def test_message_categories(message, category):
    parsed = sl.parseScreen(screen(body=message + '\n   Sub_12  T  45.0\n'))
    assert not parsed['finished']
    finding = parsed['findings'][0]
    assert finding['category'] == category and finding['hint']
    assert finding['step_before'] == 601 and finding['context'] == ['   Sub_12  T  45.0']


def test_repeated_message_once():
    parsed = sl.parseScreen(screen(body=' Error in Modified Newton\n' * 50))
    assert len(parsed['findings']) == 1


def test_large_file_read_from_its_end(tmp_path):
    path = tmp_path / sl.SCREEN
    path.write_text('x' * 1000 + '\n Singular matrix\n', encoding='latin-1')
    text = sl.readText(str(path), 100)
    assert len(text) == 100 and text.rstrip().endswith('Singular matrix')


def make_run(root, name, source, mtime):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / sl.SCREEN).write_text(screen(source), encoding='latin-1')
    (folder / 'ida_lisp.ida').write_text('', encoding='latin-1')
    os.utime(folder / sl.SCREEN, (mtime, mtime))
    return folder


def test_folders_newest_first_and_version_match(tmp_path):
    temp, vdir = tmp_path / 'temp', tmp_path / 'versions' / 'base1'
    old = make_run(temp, 'idamod52', str(vdir / 'network_1'), 1000)
    week = make_run(vdir / 'periods' / 'week1' / 'tmp', 'idamod52', str(vdir / 'periods' / 'week1'), 2000)
    assert sl.screenFolders(str(vdir), str(temp)) == [str(week), str(old)]
    assert sl.matchesVersion(str(vdir / 'network_1'), str(vdir))
    assert not sl.matchesVersion('C:\\other\\project\\versions\\base1', str(vdir))
    # IDA cuts the source path at 73 characters
    long_dir = 'C:\\Users\\someone\\Documents\\IDA Districts projects\\project\\versions\\base1'
    assert sl.matchesVersion(long_dir[:73][:-4], long_dir)


def test_debug_command(tmp_path):
    (tmp_path / 'bin' / 'x64').mkdir(parents=True)
    (tmp_path / 'bin' / 'x64' / 'IDASolver.exe').write_bytes(b'')
    cmd = sl.debugCommand(str(tmp_path), 'C:\\tmp\\idamod52', 598)
    assert cmd['command'] == '"{}" i=ida_lisp l/598'.format(tmp_path / 'bin' / 'x64' / 'IDASolver.exe')
    assert cmd['powershell'].startswith('Set-Location "C:\\tmp\\idamod52"; & ')
    assert cmd['trace_file'].endswith('ida_lispL.TRC')
    assert 'l/<step>' in sl.debugCommand(str(tmp_path), 'C:\\tmp\\idamod52')['command']


def test_trace_search(tmp_path):
    trace = tmp_path / 'ida_lispL.TRC'
    trace.write_text('\n'.join(['step 598'] + ['Pipe_{} T {}'.format(k, k) for k in range(10)] + ['Pipebundle_1905 M -0.0', 'end']),
                     encoding='latin-1')
    assert sl.traceFile(str(tmp_path)) == str(trace)
    found = sl.traceSearch(str(trace), 'pipebundle_1905', limit=10, context=1)
    assert found['matches'] == [{'line': 12, 'text': 'Pipebundle_1905 M -0.0', 'before': ['Pipe_9 T 9'], 'after': ['end']}]
    assert sl.traceSearch(str(trace), r'Pipe_\d', limit=3)['cut']
    assert sl.traceSearch(str(trace), None, limit=2)['tail'] == ['Pipebundle_1905 M -0.0', 'end']


# ---------------- tools ----------------
@pytest.fixture
def ctx(tmp_path, monkeypatch):
    from districts.mcp.tools import ToolContext
    projects = tmp_path / 'projects'
    vdir = projects / 'p' / 'versions' / 'base1'
    vdir.mkdir(parents=True)
    temp = tmp_path / 'temp'
    temp.mkdir()
    monkeypatch.setattr(tempfile, 'gettempdir', lambda: str(temp))
    plugin = types.SimpleNamespace(config={'projectName': 'p', 'versionName': 'base1', 'pathProjects': str(projects) + os.sep,
                                           'pathDistricts': str(tmp_path / 'ida') + os.sep})
    return types.SimpleNamespace(tool=ToolContext(plugin), temp=temp, vdir=vdir)


def test_solver_log_tool(ctx):
    from districts.mcp.tools import ToolError, solverLogTool
    with pytest.raises(ToolError, match='no IDA solver output'):
        solverLogTool(ctx.tool, {})
    other = make_run(ctx.temp, 'idamod52', 'C:\\other\\versions\\x', 3000)
    own = make_run(ctx.temp, 'idamod53', str(ctx.vdir / 'network_1'), 1000)
    with open(own / sl.SCREEN, 'a', encoding='latin-1') as f:
        f.write(' Two CausalOut variables connected: Sub_12.T Pipe_3.T\n')
    os.utime(own / sl.SCREEN, (1000, 1000))
    out = solverLogTool(ctx.tool, {})
    assert out['folder'] == str(own), 'the newest run of the version, not the newest of another project'
    assert [f['matches_version'] for f in out['folders']] == [False, True]
    assert out['findings'][0]['category'] == 'connection'
    assert out['debug']['command'].endswith('i=ida_lisp l/598') and not out['debug']['trace_exists']
    assert 'ida_lispL.TRC' in out['debug']['guide']
    assert solverLogTool(ctx.tool, {'folder': str(other)})['folder'] == str(other)
    with pytest.raises(ToolError, match='not an IDA folder'):
        solverLogTool(ctx.tool, {'folder': 'C:\\Windows'})


def test_solver_trace_tool(ctx):
    from districts.mcp.tools import ToolError, solverTraceTool
    run = make_run(ctx.temp, 'idamod52', str(ctx.vdir / 'network_1'), 1000)
    with pytest.raises(ToolError, match='run the debug command first'):
        solverTraceTool(ctx.tool, {})
    (run / 'ida_lispL.TRC').write_text('a\nPipebundle_1905 M NaN\nb\n', encoding='latin-1')
    out = solverTraceTool(ctx.tool, {'pattern': 'pipebundle_1905', 'context': 1})
    assert out['matches'][0]['text'] == 'Pipebundle_1905 M NaN' and out['folder'] == str(run)
    with pytest.raises(ToolError, match='no regular expression'):
        solverTraceTool(ctx.tool, {'pattern': '('})


# ---------------- debug run ----------------
def fake_solver(tmp_path, body):
    """a stand-in for IDASolver: a .cmd started like the solver, in the copy's folder"""
    exe = tmp_path / 'fake_solver.cmd'
    exe.write_text('@echo off\r\n' + body + '\r\n', encoding='latin-1')
    return str(exe)


def wait_for(job, seconds=30):
    job['process'].wait(timeout=seconds)


@pytest.fixture(autouse=True)
def no_jobs_left():
    yield
    for job in list(sl._jobs.values()):
        if job['process'].poll() is None:
            sl.killTree(job['process'].pid)
            job['process'].wait()
        job['timer'].cancel()
    sl._jobs.clear()


def test_copy_for_debug(tmp_path):
    import datetime
    run = make_run(tmp_path / 'temp', 'idamod52', 'x', 1000)
    (run / 'ida_lispL.TRC').write_text('old trace', encoding='latin-1')
    (run / '[autosave]').mkdir()
    (run / 'footprint.txt').write_text('', encoding='latin-1')
    dest = sl.copyForDebug(str(run), str(tmp_path / 'v'), datetime.datetime(2026, 12, 3, 11, 0, 5))
    assert dest == str(tmp_path / 'v' / 'solver_debug' / 'idamod_20261203_110005')
    assert sorted(os.listdir(dest)) == ['SCREEN.TXT', 'ida_lisp.ida']


def test_debug_run_writes_trace_and_log(tmp_path):
    folder = tmp_path / 'copy'
    folder.mkdir()
    exe = fake_solver(tmp_path, 'echo solver %*\r\necho state of all variables> ida_lispL.TRC')
    job = sl.startDebug(exe, str(folder), 598)
    wait_for(job)
    status = sl.debugStatus(str(folder))
    assert status['state'] == 'finished' and status['step'] == 598 and status['exit_code'] == 0
    assert status['log_tail'] == ['solver i=ida_lisp l/598'] and status['trace_bytes'] > 0
    assert sl.debugStatus(str(tmp_path)) is None


def test_one_debug_run_at_a_time_and_time_limit(tmp_path):
    folder = tmp_path / 'copy'
    folder.mkdir()
    exe = fake_solver(tmp_path, 'ping -n 30 127.0.0.1 >nul')
    job = sl.startDebug(exe, str(folder), 1, timeout_s=2)
    assert sl.runningJob() is job
    with pytest.raises(RuntimeError, match='still going'):
        sl.startDebug(exe, str(folder), 1)
    wait_for(job, 20)
    assert sl.debugStatus(str(folder))['state'] == 'timed_out' and sl.runningJob() is None


def test_solver_debug_tool_asks_first(ctx, monkeypatch, tmp_path):
    from districts.mcp import tools
    run = make_run(ctx.temp, 'idamod52', str(ctx.vdir / 'network_1'), 1000)
    exe = tmp_path / 'IDASolver.exe'
    exe.write_bytes(b'')
    monkeypatch.setattr(sl, 'solverExe', lambda path: str(exe))
    started = []
    monkeypatch.setattr(sl, 'startDebug', lambda exe, folder, step, timeout_s: started.append((folder, step, timeout_s)))
    asked = []

    def answer(yes):
        def confirm(text):
            asked.append(text)
            return yes
        return confirm
    monkeypatch.setattr(ctx.tool, 'confirm', answer(False), raising=False)
    with pytest.raises(tools.ToolError, match='declined'):
        tools.solverDebugTool(ctx.tool, {})
    assert str(run) in asked[0] and 'time step 598' in asked[0]
    assert not (ctx.vdir / 'solver_debug').exists() and not started, 'nothing copied or started without the yes'
    monkeypatch.setattr(ctx.tool, 'confirm', answer(True), raising=False)
    out = tools.solverDebugTool(ctx.tool, {'step': 10, 'timeout_min': 500})
    assert out['started'] and out['step'] == 10 and out['timeout_min'] == 120
    assert started == [(out['folder'], 10, 7200)] and os.path.isdir(out['folder'])
    # the copy is listed, but solver_log still defaults to the run itself
    log = tools.solverLogTool(ctx.tool, {})
    assert log['folder'] == str(run) and [f['debug_copy'] for f in log['folders']].count(True) == 1


def test_solver_debug_tool_no_second_dialog(ctx, monkeypatch, tmp_path):
    from districts.mcp import tools
    make_run(ctx.temp, 'idamod52', str(ctx.vdir / 'network_1'), 1000)
    exe = tmp_path / 'IDASolver.exe'
    exe.write_bytes(b'')
    monkeypatch.setattr(sl, 'solverExe', lambda path: str(exe))
    inner = []

    def confirm(text):
        # a bridge request served by the dialog's event loop
        with pytest.raises(tools.ToolError, match='being asked'):
            tools.solverDebugTool(ctx.tool, {})
        inner.append(True)
        return False
    monkeypatch.setattr(ctx.tool, 'confirm', confirm, raising=False)
    with pytest.raises(tools.ToolError, match='declined'):
        tools.solverDebugTool(ctx.tool, {})
    assert inner and tools.DEBUG_ASKING == []
