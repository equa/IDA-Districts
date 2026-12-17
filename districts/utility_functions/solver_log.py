# coding=utf-8
"""Solver output of IDA Districts for the AI connection (OpenSpec change ai-solver-debug): SCREEN.TXT and the trace
<input>L.TRC in IDA's folder %TEMP%/idamod*, read without QGIS or DB.

IDA writes both into its temp folder next to the solver input ida_lisp.ida; a period week runs with its own TEMP
(<run folder>/tmp, simulate_process.py), so its files sit inside the version folder."""
import datetime
import glob
import os
import re
import shutil
import subprocess  # nosec B404
import threading
import time

SCREEN = 'SCREEN.TXT'
SOLVER_INPUT = 'ida_lisp'
MAX_SCAN_BYTES = 20_000_000
TAIL_LINES = 30
CONTEXT_LINES = 4
MAX_FINDINGS = 40

# texts of the solver (idakrn.dll); hint: what the AI checks next
PATTERNS = [
    ('license', r'No license available', 'IDA Districts found no license: check the license server, not the model.'),
    ('boundary', r'Too many boundary conditions|Conflicting boundary conditions|Wrong role for boundary variable|'
                 r'Boundary connected to state variable|Wrong boundary routine name|Chk predicted vs boundary',
     'The boundary values do not match the variables they drive: compare the boundary (input) variables of the '
     'named component with the columns of its boundary file or the connected signals.'),
    ('boundary_file', r'Too few values on line|Too many parameters on line|Format error in file|Wrong column name in|'
                      r'Unexpected EOF in file|Read error; status|Error opening file|Duplicate column name',
     'A boundary or data file (climate, load or price .prn) does not fit: number of columns, column names, decimal '
     'separator or a short last line.'),
    ('connection', r'Two CausalOut variables connected|Two CausalIn variables connected|CausalIn variable connected twice|'
                   r'CausalIn variable connects to later|ACausal variable connected to later|Circular connection|'
                   r'Two State variables connected|variables in same module connected|Connection between variables in '
                   r'different problems|Link connected to variable|Minus not allowed in link connection|not connected',
     'A connection of the model is wrong: two outputs on one input, an input left open or a loop of algebraic '
     'signals. Name the components and variables of the message; in a network model check the pipe ends and the '
     'substation or plant connections of the named component.'),
    ('unconnected', r'Linkable, but unconnected, variables',
     'Listed inputs are not connected and keep their default value; harmless unless one of them should carry a '
     'signal.'),
    ('singular', r'[Ss]ingular matrix|Jacobian is singular|Matrix is singular|module matrix is singular|Factorization failed',
     'The equation system is singular: a closed hydraulic loop without a pressure reference, a component without flow '
     'path, or two equations that fix the same variable. Trace the step (debug command) and look at the variables of '
     'the module named before the message.'),
    ('initial_values', r'Initial value calculation failed|Initial values: DS shortened too many times|Error in initial method',
     'The start values do not converge: check start temperatures, pressures and flows of the named component, or a '
     'controller that starts at a limit.'),
    ('newton', r'Error in Modified Newton|Error in SuperLU|ERROR in CALC_JACM',
     'Newton iterations fail: a variable runs out of its range (negative flow in a one-way component, zero flow with '
     'a division). Trace the step to see the largest residuals.'),
    ('step_size', r'Timestep HNEW <= 0|Large truncation error|Unable to localize event',
     'The step size collapsed: a discontinuity (event, controller, table step) the solver cannot pass. Trace from a '
     'few steps before the failure.'),
    ('memory', r'Dynamic memory error|Allocation failure|allocation of dynamic common .* failed|Run aborted',
     'The solver ran out of memory or aborted: model size, or a parameter that makes an array too large.'),
    ('model', r'Unknown module type|Too many module instances|Error in control codes|Error in sorting equation block|'
              r'Error in FROM - TO specification|Error in DELAY function',
     'The model description itself is wrong (a missing or unknown component type): rebuild the model, check that '
     'the IDA installation has the components of the templates.'),
    ('system', r'System error',
     'A solver system error: note the text and the step; usually a follow-up of an earlier message.'),
]
_COMPILED = [(c, re.compile(p), h) for c, p, h in PATTERNS]
# a row of the step table: NStepTot  TIME|NSTP  H  ITER ...
STEP_ROW = re.compile(r'^\s*(\d+)\s+(-?\d+\.\d*(?:[Ee][+-]?\d+)?)\s+(-?\d+\.\d*[Ee][+-]?\d+)\s+\d+\s+\d+\s')
MODULE = re.compile(r'in mod\s+(\d+)\s+(\S+)')


def readText(path, limit=MAX_SCAN_BYTES):
    """the file as text; a larger file is read from its end (the failure is at the end)"""
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        if size > limit:
            f.seek(size - limit)
        data = f.read()
    return data.decode('latin-1')


def headerOf(lines):
    header = {}
    for k, line in enumerate(lines[:60]):
        s = line.strip()
        if s.startswith('!  IDA Solver'):
            header['solver'] = s[1:].strip()
        elif s.startswith('!  Command line:') and k + 1 < len(lines):
            header['command_line'] = lines[k + 1].strip(' !\t\r\n')
        elif s.startswith('!  Input file:'):
            m = re.match(r'!\s+Input file:\s*(\S+)\s+Run at\s+(.+)', s)
            if m:
                header['input_file'], header['run_at'] = m.group(1), m.group(2).strip()
        elif s.startswith('* Created by'):
            header['created_by'] = s[1:].strip()
        elif s.startswith('* Source:'):
            # IDA cuts the path at 73 characters
            header['source'] = s.split(':', 1)[1].strip()
    return header


def parseScreen(text):
    """{'header', 'finished', 'last_step', 'last_module', 'findings', 'tail'} of a SCREEN.TXT"""
    lines = text.splitlines()
    findings, seen = [], set()
    last_step, last_module = None, None
    for k, line in enumerate(lines):
        m = STEP_ROW.match(line)
        if m:
            last_step = {'step': int(m.group(1)), 'time_h': float(m.group(2)), 'h': float(m.group(3)), 'line': k + 1}
        mm = MODULE.search(line)
        if mm:
            last_module = {'number': int(mm.group(1)), 'name': mm.group(2), 'line': k + 1}
        for category, pattern, hint in _COMPILED:
            if pattern.search(line):
                key = (category, line.strip())
                if key not in seen and len(findings) < MAX_FINDINGS:
                    seen.add(key)
                    findings.append({'category': category, 'line': k + 1, 'text': line.strip(),
                                     'context': [x.rstrip() for x in lines[k + 1:k + 1 + CONTEXT_LINES] if x.strip()],
                                     'step_before': last_step['step'] if last_step else None, 'hint': hint})
                break
    finished = any(line.strip() == 'Integration done' for line in lines[-200:])
    return {'header': headerOf(lines), 'finished': finished, 'last_step': last_step, 'last_module': last_module,
            'findings': findings, 'tail': [x.rstrip() for x in lines if x.strip()][-TAIL_LINES:]}


def screenFolders(version_dir, temp_dir):
    """IDA folders with a SCREEN.TXT, newest first: the user's %TEMP%/idamod* (runs started in QGIS) and the week
    folders of the version (period runs)"""
    found = glob.glob(os.path.join(temp_dir, 'idamod*', SCREEN)) if temp_dir else []
    if version_dir and os.path.isdir(version_dir):
        found += glob.glob(os.path.join(version_dir, '**', 'idamod*', SCREEN), recursive=True)
    folders = sorted({os.path.dirname(p) for p in found}, key=lambda d: os.path.getmtime(os.path.join(d, SCREEN)), reverse=True)
    return folders


def matchesVersion(source, version_dir):
    """the model of a SCREEN.TXT comes from the version: IDA writes the model's folder, cut at 73 characters"""
    if not source or not version_dir:
        return None
    a, b = os.path.normcase(source.rstrip('\\/ ')), os.path.normcase(os.path.normpath(version_dir))
    return a.startswith(b) or (len(a) >= 60 and b.startswith(a))


def solverExe(path_districts):
    for name in ('IDASolver.exe', 'IdaSolver.exe'):
        path = os.path.join(path_districts or '', 'bin', 'x64', name)
        if os.path.exists(path):
            return path
    return os.path.join(path_districts or '', 'bin', 'x64', 'IDASolver.exe')


def traceFile(folder, input_name=SOLVER_INPUT):
    """the trace of the debug command: <input>L.TRC (L/n), <input>.TRC for other trace options"""
    for name in (input_name + 'L.TRC', input_name + '.TRC'):
        hits = [p for p in glob.glob(os.path.join(folder, '*.TRC')) if os.path.basename(p).lower() == name.lower()]
        if hits:
            return hits[0]
    return None


def debugCommand(path_districts, folder, step=None, input_name=SOLVER_INPUT):
    """the solver started again on the input of the run, with a trace from step `step` into <input>L.TRC"""
    exe = solverExe(path_districts)
    trace = 'l/{}'.format(int(step)) if step is not None else 'l/<step>'
    return {'folder': folder, 'command': '"{}" i={} {}'.format(exe, input_name, trace),
            'powershell': 'Set-Location "{}"; & "{}" i={} {}'.format(folder, exe, input_name, trace),
            'trace_file': os.path.join(folder, input_name + 'L.TRC')}


DEBUG_GUIDE = (
    'Debugging a numerical problem of IDA Districts: (1) solver_log: the messages of SCREEN.TXT with their category, '
    'the last step before the failure and the module named last. (2) The debug run: IDASolver i=ida_lisp l/<step> in the '
    'IDA folder of the run (it reads the solver input ida_lisp.ida there), with <step> a few steps before the failure '
    '(NStepTot of the step table). It solves the model again and writes the Jacobian and the state of all variables from '
    'that step into ida_lispL.TRC. solver_debug starts it on a copy of the folder (<version>\\solver_debug\\idamod_<time>) '
    'in the background after the user agreed in QGIS; the user can also run the command shown. (3) solver_log with the '
    'copy\'s folder shows whether the run is still going; solver_trace searches the trace for a component or variable name: '
    'read the values around the failing step (NaN, very large values, zero flows, a variable at a limit). (4) Map the '
    'component name back to the model: Pipebundle_<id> is a line, the customer and plant names are the features of the '
    'version; check them with features, run_checks and template_components.')

# ---------------- debug run ----------------
DEBUG_DIR = 'solver_debug'
DEBUG_LOG = 'solver_debug.log'
DEBUG_TIMEOUT_S = 1800
# the copy needs the solver input and IDA's settings, not an old trace or IDA's autosave of the model
COPY_IGNORE = shutil.ignore_patterns('*.TRC', '*.trc', '[[]autosave[]]', 'footprint.txt')
_jobs: dict = {}
_lock = threading.Lock()


def copyForDebug(folder, version_dir, now=None):
    """a copy of the IDA folder of a run: the debug run neither overwrites it nor disturbs an IDA still using it"""
    stamp = (now or datetime.datetime.now()).strftime('%Y%m%d_%H%M%S')
    dest = os.path.join(version_dir, DEBUG_DIR, 'idamod_' + stamp)
    shutil.copytree(folder, dest, ignore=COPY_IGNORE)
    return dest


def runningJob():
    with _lock:
        for job in _jobs.values():
            if job['process'].poll() is None:
                return job
    return None


def killTree(pid):
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,  # nosec B603 B607
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def startDebug(exe, folder, step, timeout_s=DEBUG_TIMEOUT_S, input_name=SOLVER_INPUT):
    """starts the solver with a trace from `step` in `folder` and returns at once; one run at a time; the run is
    stopped after timeout_s"""
    if runningJob():
        raise RuntimeError('a debug run is still going')
    log = open(os.path.join(folder, DEBUG_LOG), 'w')
    try:
        process = subprocess.Popen([exe, 'i=' + input_name, 'l/{}'.format(int(step))], cwd=folder, stdout=log,  # nosec B603
                                   stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    finally:
        log.close()
    job = {'folder': folder, 'step': int(step), 'process': process, 'started': time.time(), 'timeout_s': timeout_s, 'timed_out': False}

    def stop():
        if process.poll() is None:
            job['timed_out'] = True
            killTree(process.pid)
    job['timer'] = threading.Timer(timeout_s, stop)
    job['timer'].daemon = True
    job['timer'].start()
    with _lock:
        _jobs[os.path.normcase(folder)] = job
    return job


def debugStatus(folder):
    """state of the debug run in `folder`, None when none was started there in this QGIS session"""
    with _lock:
        job = _jobs.get(os.path.normcase(folder))
    if not job:
        return None
    code = job['process'].poll()
    state = 'running' if code is None else ('timed_out' if job['timed_out'] else ('finished' if code == 0 else 'failed'))
    out = {'state': state, 'step': job['step'], 'exit_code': code, 'seconds': round(time.time() - job['started']),
           'timeout_s': job['timeout_s']}
    trace = traceFile(folder)
    if trace:
        out['trace_bytes'] = os.path.getsize(trace)
    log = os.path.join(folder, DEBUG_LOG)
    if os.path.exists(log):
        out['log_tail'] = [x.rstrip() for x in readText(log, 20000).splitlines() if x.strip()][-TAIL_LINES:]
    return out


def traceSearch(path, pattern=None, limit=200, context=2, max_bytes=MAX_SCAN_BYTES):
    """lines of a trace file that match pattern (regular expression, case-insensitive), with context lines; without a
    pattern its last lines. A trace can have hundreds of MB: the scan stops after max_bytes."""
    size = os.path.getsize(path)
    out = {'file': path, 'size_bytes': size, 'pattern': pattern, 'matches': [], 'cut': False}
    if not pattern:
        out['tail'] = [x.rstrip() for x in readText(path, 200_000).splitlines()[-limit:]]
        return out
    regex = re.compile(pattern, re.IGNORECASE)
    before, pending, scanned = [], 0, 0
    with open(path, 'rb') as f:
        for n, raw in enumerate(f, 1):
            scanned += len(raw)
            line = raw.decode('latin-1').rstrip()
            if regex.search(line):
                if len(out['matches']) >= limit:
                    out['cut'] = True
                    break
                out['matches'].append({'line': n, 'text': line, 'before': list(before), 'after': []})
                pending = context
            elif pending and out['matches']:
                out['matches'][-1]['after'].append(line)
                pending -= 1
            before = (before + [line])[-context:] if context else []
            if scanned > max_bytes:
                out['cut'] = True
                out['scanned_bytes'] = scanned
                break
    return out
