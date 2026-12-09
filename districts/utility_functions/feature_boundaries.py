# coding=utf-8
"""Boundary source of a connection (OpenSpec change plant-concepts, D1-D3): constant (the values of public.connections),
a source file (IDA .prn, columns picked by name) or the latest simulation run of the version. An invoked feature with a
time-series source reads a generated .prn (hour of the year, flow, temperature) through a SOURCE-FILE in its wrapper
model; the templates in the project stay unchanged. No Qt here."""
import datetime
import io
import locale
import os
import re

import numpy as np

MODES = ('constant', 'file', 'run')
COLUMNS = {'boundary_mode': "text DEFAULT 'constant'", 'boundary_file': 'text', 'boundary_col_flow': 'text',
           'boundary_col_temp': 'text'}
SUPPLY_TYPES = (1, 3, 5, 7, 9)  # as the constants of the wrapper (templateFiles.WriteTemplateFiles.writeIdm)
SOURCE_SUFFIX = '_src'


class BoundaryError(Exception):
    """A source that cannot feed the invoked model; the message names connection, file and period."""


def readModel(path):
    """(text with \\n, CRLF flag) of an IDA model file, in the system encoding as files.py writes it"""
    with open(path, 'rb') as handle:
        raw = handle.read()
    return raw.decode(locale.getpreferredencoding(False), errors='surrogateescape').replace('\r\n', '\n'), b'\r\n' in raw


def writeModel(path, text, crlf=True):
    # IDA fails on a rewritten model with a BOM or bare LF line ends ("No method in generic function VERSION ... NIL")
    data = text.replace('\r\n', '\n')
    if crlf:
        data = data.replace('\n', '\r\n')
    with open(path, 'wb') as handle:
        handle.write(data.encode(locale.getpreferredencoding(False), errors='surrogateescape'))


def ensureBoundaryColumns(cur):
    """Columns of the boundary source on public.connections; rows of older projects stay 'constant'."""
    for column, kind in COLUMNS.items():
        cur.execute('ALTER TABLE public.connections ADD COLUMN IF NOT EXISTS {} {};'.format(column, kind))
    cur.execute("UPDATE public.connections SET boundary_mode = 'constant' WHERE boundary_mode IS NULL;")


def connectionIdent(conn):
    return '{}_{}_{}_{}'.format(conn['conn_bundle_type_id'], conn['conn_type_seq'], conn['conn_type_id'], conn['conn_seq'])


def boundaryVariable(conn):
    """'P' for a pressure-controlled connection, 'M' for a mass-flow one (the order of writeIdm: a mass flow wins)"""
    return 'M' if conn.get('mdot') is not None else 'P'


def connectionMode(conn):
    mode = conn.get('boundary_mode') or 'constant'
    return mode if mode in MODES else 'constant'


def storedPath(path, project_dir):
    """relative to the project folder when inside it, so that a copied project keeps its files"""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(project_dir))
    except ValueError:  # another drive
        return path
    return path if rel.startswith('..') else rel


def resolvedPath(path, project_dir):
    return path if not path or os.path.isabs(path) else os.path.join(project_dir, path)


def prnHeader(path):
    """column names of a .prn file whose first line is a header ('# time a b' or 'time a b'), else []"""
    with open(path, encoding='utf-8', errors='replace') as handle:
        names = handle.readline().split()
    if names and names[0] == '#':
        names = names[1:]
    try:
        float(names[0]) if names else None
    except ValueError:
        return names
    return []


# IDA writes a three-digit exponent without its E (Fortran style: -4.47202+103)
_EXPONENT_WITHOUT_E = re.compile(r'(?<=[0-9.])([+-]\d{3})(?=\s|$)', re.MULTILINE)


def loadPrnData(path):
    """the numbers of an IDA .prn below its header line, one row per line"""
    with open(path, encoding='utf-8', errors='replace') as handle:
        handle.readline()
        text = _EXPONENT_WITHOUT_E.sub(r'E\1', handle.read())
    return np.loadtxt(io.StringIO(text), ndmin=2)


def readPrnColumns(path, col_flow, col_temp):
    """(hours, flow, temp) of a .prn: the first column is the hour of the year, the others picked by header name"""
    names = prnHeader(path)
    lower = [n.lower() for n in names]
    missing = [c for c in (col_flow, col_temp) if not c or c.lower() not in lower]
    if missing:
        raise BoundaryError('column {} not in {}'.format(', '.join(str(m) for m in missing), path))
    data = loadPrnData(path)
    return data[:, 0], data[:, lower.index(col_flow.lower())], data[:, lower.index(col_temp.lower())]


def hoursOfYear(times):
    start = datetime.datetime(times[0].year, 1, 1)
    return np.array([(t - start).total_seconds() / 3600 for t in times])


def runTable(kind, ident, period=None, feature_type='energy_plant'):
    return '{}_s_{}${}{}'.format(feature_type, kind, ident, '_period{}'.format(period) if period else '')


def seriesFromRun(cur, schema, conn, fid, period=None, feature_type='energy_plant'):
    """(hours, flow, temp) of a feature's connection from the version's result tables. The results count the supply
    leaving the plant positive and the return entering negative; the wrapper's mux sees the opposite sign (its term_b
    meets the plant's mux), a pressure is the same on both sides."""
    ident = connectionIdent(conn)
    variable = boundaryVariable(conn)
    kind, column = ('mdot', '$mdot') if variable == 'M' else ('p', '$p')
    values = {}
    for name, col in ((kind, column), ('temp', '$temp')):
        table = runTable(name, ident, period, feature_type)
        cur.execute('SELECT to_regclass(%s) IS NOT NULL AS ok;', ('"{}"."{}"'.format(schema, table),))
        if not cur.fetchone()['ok']:
            raise BoundaryError('no results of connection {} ({}): simulate the network first'.format(ident, table))
        cur.execute('SELECT time, "{}" AS v FROM "{}"."{}" WHERE fid = %s ORDER BY time;'.format(col, schema, table), (fid,))  # nosec B608
        rows = cur.fetchall()
        if not rows:
            raise BoundaryError('no results of connection {} for feature {}'.format(ident, fid))
        values[name] = rows
    times = [r['time'] for r in values[kind]]
    temps = {r['time']: r['v'] for r in values['temp']}
    flow = np.array([float(r['v'] or 0.0) for r in values[kind]])
    if variable == 'M':
        flow = -flow
    temp = np.array([float(temps.get(t) or 0.0) for t in times])
    return hoursOfYear(times), flow, temp


def seriesFromFile(path, conn):
    """(hours, flow, temp) of the connection's source file; a mass flow given positive like the connection's design
    value gets the wrapper's sign (negative on a supply)"""
    hours, flow, temp = readPrnColumns(path, conn.get('boundary_col_flow'), conn.get('boundary_col_temp'))
    if boundaryVariable(conn) == 'M' and conn.get('type') in SUPPLY_TYPES:
        flow = -flow
    return hours, flow, temp


def coveredSeries(hours, flow, temp, start_h, end_h, startup_h=None, label=''):
    """the series over [start_h, end_h]; hours of the start-up before the data (representative periods) repeat the
    first day; a gap at either end of the calculation period is refused"""
    hours, flow, temp = (np.asarray(a, dtype=float) for a in (hours, flow, temp))
    tol = 1e-6
    if not len(hours) or hours[0] > start_h + tol or hours[-1] < end_h - tol:
        raise BoundaryError('{} covers hours {} to {}, the simulation needs {} to {}'.format(
            label, round(float(hours[0]), 2) if len(hours) else '-', round(float(hours[-1]), 2) if len(hours) else '-',
            round(start_h, 2), round(end_h, 2)))
    if startup_h is not None and startup_h < hours[0] - tol:
        day = hours < hours[0] + 24 - tol
        days = int(np.ceil((hours[0] - startup_h) / 24 - tol))
        hours = np.concatenate([hours[day] - 24 * k for k in range(days, 0, -1)] + [hours])
        flow = np.concatenate([flow[day]] * days + [flow])
        temp = np.concatenate([temp[day]] * days + [temp])
    return hours, flow, temp


def writeBoundaryPrn(path, hours, flow, temp):
    """hour of the year, flow (kg/s or Pa), temperature (deg C); no header, as IDA's climate files"""
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        for h, f, t in zip(hours, flow, temp):
            handle.write('{:.6f}\t{:.9g}\t{:.6g}\n'.format(h, f, t))


def sourceFileBlock(ident, path):
    escaped = path.replace('\\', '\\\\')
    return ('\n((SOURCE-FILE :DOCUMENT-PATH "{p}" :SF "{p}" :N "{n}" :T SOURCE-FILE :COL T)\n'
            ' (:VAR :N FLOW :T GENERIC :U || :S (:DEFAULT T 2) :AS 2)\n'
            ' (:VAR :N TEMP :T GENERIC :U || :S (:DEFAULT T 2) :AS 3))').format(p=escaped, n=ident + SOURCE_SUFFIX)


def sourceFrame(ident, k):
    return ('\n(EQUATION-FRAME :AT ((450 {y})) :R (20 20) :ICON "sys:source-file.ids" :SLOT ("{n}") :NAME "{n}" '
            ':DATA SOURCE-FILE :D "SOURCE-FILE")').format(y=30 + k * 48, n=ident + SOURCE_SUFFIX)


def sfMacroWithSources(idm, idc, sources):
    """the feature's sf-macro (idm, idc) with a SOURCE-FILE per connection of `sources` {ident: (prn path, ...)}: IDA
    takes source files in a macro, not in the wrapper document (error 'No method in generic function VERSION')"""
    for k, (ident, (path, _)) in enumerate(sorted(sources.items()), 1):
        idm = idm.rstrip() + sourceFileBlock(ident, path) + '\n'
        idc = idc.rstrip() + sourceFrame(ident, k) + '\n'
    return idm, idc


def formWithoutConstants(text, idents):
    """the wrapper's form (.idc) without the frames and lines of the replaced constants: IDA stops reading a model
    whose form draws an object that no longer exists (error 'No method in generic function VERSION ... NIL')"""
    names = {'"{}_{}"'.format(ident, v) for ident in idents for v in 'MP'}
    kept = []
    for line in text.splitlines(keepends=True):
        frame = line.startswith('(EQUATION-FRAME') and any(':NAME {} '.format(n) in line for n in names)
        link = line.startswith('(CONNECTION-LINE') and any(':LAST-LINK ({} '.format(n) in line or ':FIRST-LINK ({} '.format(n) in line for n in names)
        if not (frame or link):
            kept.append(line)
    return ''.join(kept)


def wrapperWithSources(text, sources):
    """the invoked wrapper model (written by WriteTemplateFiles.writeIdm) with the connections in `sources`
    {ident: (prn path, 'M'|'P')} bound to their SOURCE-FILE in the feature's sf-macro instead of their constant and
    fixed inflow temperature"""
    for ident, (path, variable) in sources.items():
        src = '(:SYSTEM "sf-macro" "{}{}"'.format(ident, SOURCE_SUFFIX)
        mux = re.compile(r'\(\(MODEL :N "{}" :T PMT2\\m\\u\\x\)(.*?)\)\)\)'.format(re.escape(ident)), re.S)
        match = mux.search(text)
        if not match:
            raise BoundaryError('the invoked model has no boundary of connection {}'.format(ident))
        body = match.group(1)
        # a model saved by IDA holds the current value too: (:VAR :N |M_var| :V -0.1 :B (-1 M 0))
        var = re.compile(r'\(:VAR :N \|[MP]_var\|( :V [^\s()]+)? :B \(-1 [MP] 0\)\)')
        if not var.search(body):
            raise BoundaryError('the boundary of connection {} is not a constant mass flow or pressure'.format(ident))
        body = var.sub(lambda m: '(:VAR :N |{}_var|{} :B {} FLOW))'.format(variable, m.group(1) or '', src), body, count=1)
        body = re.sub(r'(\|inStream\(T\)\|(?: :V [^\s()]+)? :B )[^)\s]+', lambda m: m.group(1) + src + ' TEMP)', body, count=1)
        new_mux = '((MODEL :N "{}" :T PMT2\\m\\u\\x){})))'.format(ident, body)
        text = text[:match.start()] + new_mux + text[match.end():]
        const = re.compile(r'\n?\(\(SOURCE-CONSTANT :N "{}_[MP]" :T CONSTANT\)\s*\(:PAR :N X :V [^)]*\)\)[ \t]*'.format(re.escape(ident)))
        text = const.sub('', text, count=1)
        link = re.compile(r'\n?\s*\(\("{0}" [MP]\) \("{0}_[MP]" LINK\) 0 0 NIL\)'.format(re.escape(ident)))
        text = link.sub('', text, count=1)
    return text


NTP_EPOCH = datetime.datetime(1900, 1, 1)
PHASES = ('STARTUP-PHASE', 'CALCULATION-PHASE')


def ntpToDatetime(seconds):
    return NTP_EPOCH + datetime.timedelta(seconds=float(seconds))


def datetimeToNtp(moment):
    return int((moment - NTP_EPOCH).total_seconds())


def _phase(name):
    # a FROM-TIME may carry more attributes after its value (":IE 3.85E9" in a calculation phase)
    return re.compile(r'(\(\(SIMULATION_PHASE :N {}\).*?:N FROM-TIME :V )(\d+)([^)]*\).*?:N TO-TIME :V )(\d+)'.format(name), re.S)


def simulationPeriod(text):
    """{'startup': (from, to), 'calc': (from, to)} datetimes of the SIMULATION_DATA of a model, None without it"""
    period = {}
    for key, name in zip(('startup', 'calc'), PHASES):
        match = _phase(name).search(text)
        if not match:
            return None
        period[key] = (ntpToDatetime(match.group(2)), ntpToDatetime(match.group(4)))
    return period


def withSimulationPeriod(text, period):
    for key, name in zip(('startup', 'calc'), PHASES):
        start, end = period[key]
        text, count = _phase(name).subn(lambda m: '{}{}{}{}'.format(m.group(1), datetimeToNtp(start), m.group(3), datetimeToNtp(end)),
                                        text, count=1)
        if not count:
            raise BoundaryError('the invoked model has no {}'.format(name.lower()))
    return text


def hourOfYear(moment):
    return (moment - datetime.datetime(moment.year, 1, 1)).total_seconds() / 3600


def featureConnections(cur, config, feature_type, fid, template=None):
    """the connections of a feature's template (or of another template of its type) with their boundary source"""
    if template is None:
        from .topology import getConnBundleByFeature
        bundle = getConnBundleByFeature(feature_type, fid, cur, config)
    else:
        cur.execute('SELECT conn_bundle_type FROM public.{}_templates WHERE template = %s;'.format(feature_type), (int(template),))  # nosec B608
        bundle = cur.fetchone()['conn_bundle_type']
    cur.execute("""SELECT b.conn_bundle_type_id, b.sequence AS conn_type_seq, b.conn_type_id, ct.sequence AS conn_seq,
        c.temp, c.p, c.mdot, c.type, c.id AS conn_id, c.p_ctrl, c.boundary_mode, c.boundary_file, c.boundary_col_flow,
        c.boundary_col_temp
        FROM public.connections c, public.bundle_type_conns b, public.connection_type_connections ct
        WHERE b.conn_bundle_type_id = %s AND ct.connection_id = c.id AND b.conn_type_id = ct.connection_type_id
        ORDER BY b.sequence, ct.sequence;""", (bundle,))
    return cur.fetchall()


def runPeriod(config, plugin_dir=None):
    """the start-up and calculation period of the version's latest network run (networkSimData.txt)"""
    from .files import loadNetworkSimData
    data = loadNetworkSimData(plugin_dir, config) or {}
    parse = lambda key: datetime.datetime.strptime(data[key], '%Y-%m-%d %H:%M:%S')  # noqa: E731
    try:
        return {'startup': (parse('startup_time_from'), parse('startup_time_to')),
                'calc': (parse('calc_time_from'), parse('calc_time_to'))}
    except (KeyError, TypeError, ValueError):
        raise BoundaryError('the version has no simulation period of a network run')


def invokedWrapperPath(config, feature_type, fid):
    name = '{}_{}'.format(feature_type.capitalize(), fid)
    folder = os.path.join(config['pathProjects'] + config['projectName'], 'versions', config['versionName'], 'invoked_{}s'.format(feature_type))
    return os.path.join(folder, name + '.idm'), folder, name


def applyBoundarySources(cur, config, feature_type, fid, force_run=False, period=None, period_index=None, plugin_dir=None,
                         template=None):
    """Binds the connections of an invoked feature whose source is a file or the latest run (all of them with
    force_run) to generated .prn files. A run sets the invoked model's period to `period` or to the version's run;
    period_index reads the tables of a representative period. template: the feature invoked on another template (a
    plant concept): its connections take the run's series of the feature's connection of the same type and sequence.
    Returns {ident: prn path}."""
    path, folder, name = invokedWrapperPath(config, feature_type, fid)
    text, crlf = readModel(path)
    conns = featureConnections(cur, config, feature_type, fid, template)
    own = {(c['conn_type_id'], c['conn_seq']): c for c in featureConnections(cur, config, feature_type, fid)} if template is not None else {}
    modes = {connectionIdent(c): 'run' if force_run else connectionMode(c) for c in conns}
    if all(m == 'constant' for m in modes.values()):
        return {}
    if 'run' in modes.values():
        text = withSimulationPeriod(text, period or runPeriod(config, plugin_dir))
    model_period = simulationPeriod(text)
    if model_period is None:
        raise BoundaryError('the invoked model {} has no simulation period'.format(name))
    start_h, end_h = (hourOfYear(t) for t in model_period['calc'])
    startup_h = hourOfYear(model_period['startup'][0])
    project_dir = config['pathProjects'] + config['projectName']
    sources, files = {}, {}
    for conn in conns:
        ident = connectionIdent(conn)
        if modes[ident] == 'constant':
            continue
        if modes[ident] == 'run':
            label = 'the run at connection {}'.format(ident)
            # the series of the feature's own connection, controlled (mass flow or pressure) as the invoked template's
            run_conn = own.get((conn['conn_type_id'], conn['conn_seq']), conn)
            series = seriesFromRun(cur, config['versionName'], dict(run_conn, mdot=conn['mdot'], p=conn['p']), fid, period_index, feature_type)
        else:
            source = resolvedPath(conn.get('boundary_file'), project_dir)
            label = 'the file {} of connection {}'.format(source, ident)
            if not source or not os.path.exists(source):
                raise BoundaryError('the source file {} of connection {} does not exist'.format(source, ident))
            series = seriesFromFile(source, conn)
        hours, flow, temp = series
        series = coveredSeries(hours, flow, temp, start_h, end_h, startup_h=min(startup_h, start_h), label=label)
        prn = os.path.join(folder, '{}_{}.prn'.format(name, ident))
        writeBoundaryPrn(prn, *series)
        sources[ident] = (prn, boundaryVariable(conn))
        files[ident] = prn
    text = wrapperWithSources(text, sources)
    writeModel(path, text, crlf)
    form = path[:-4] + '.idc'
    if os.path.exists(form):
        form_text, form_crlf = readModel(form)
        writeModel(form, formWithoutConstants(form_text, sources), form_crlf)
    sf = os.path.join(folder, name, 'sf-macro')
    contents = [readModel(sf + ext) for ext in ('.idm', '.idc')]
    for ext, content, (_, sf_crlf) in zip(('.idm', '.idc'), sfMacroWithSources(contents[0][0], contents[1][0], sources), contents):
        writeModel(sf + ext, content, sf_crlf)
    return files
