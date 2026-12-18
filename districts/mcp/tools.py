# coding=utf-8
"""Tool registry of the AI connection (D3, D5). A tool of kind 'read' gets a cursor whose transaction is rolled back
(ToolContext.cursor), so it cannot change the project database, even through a helper that writes a temp table.
A tool of kind 'writes' (solver_debug, the jobs of OpenSpec ai-modelling-jobs) is refused while the project is
"Read only" and asks the user in QGIS before every start (ToolContext.confirm / ask), whichever client called it."""
import base64
import contextlib
import copy
import datetime
import decimal
import json
import os
import re

import psycopg2
import psycopg2.extras
from qgis.core import (
    QgsFeatureRequest, QgsMapRendererParallelJob, QgsMapSettings, QgsProject, QgsRasterLayer, QgsRectangle, QgsVectorLayer, QgsWkbTypes,
)
from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, QSize, QThreadPool

from ..utility_functions.db import dbConnect

MAX_FEATURES = 1000
MAX_SERIES_ROWS = 5000
# sql_query (ai-sql-query S3): the call blocks the QGIS main thread
SQL_TIMEOUT_MS = 15000
SQL_LOCK_TIMEOUT_MS = 2000
SQL_DEFAULT_ROWS = 100
SQL_MAX_CELL = 2000
SQL_LOG_CHARS = 2000
TOOLS = []
ASKING: list = []


class ToolError(Exception):
    """an error the AI can act on (no traceback)"""


@contextlib.contextmanager
def asking(what):
    """one question in QGIS at a time: the question's event loop serves further bridge requests, which must not open a
    second one"""
    if ASKING:
        raise ToolError('the user is being asked about {} already'.format(ASKING[0]))
    ASKING.append(what)
    try:
        yield
    finally:
        ASKING.clear()


def tool(name, description, properties=None, required=None, kind='read'):
    """kind 'writes': the tool changes data or starts a job; it asks the user in QGIS first and is refused while the
    project's "Read only" is on (OpenSpec ai-modelling-jobs J1, J2)"""
    assert kind in ('read', 'writes'), kind

    def register(handler):
        TOOLS.append({'name': name, 'description': description, 'handler': handler, 'kind': kind,
                      'input_schema': {'type': 'object', 'properties': properties or {}, 'required': required or []}})
        return handler
    return register


def toolKind(name):
    return next((t.get('kind', 'read') for t in TOOLS if t['name'] == name), 'read')


VERSION = {'version': {'type': 'string', 'description': 'version name (default: the loaded version)'}}


class ToolContext:
    """access of the tools to the plugin: its settings (never the credentials) and read-only cursors"""

    def __init__(self, plugin, client=None, provider='anthropic'):
        """client: the MCP client's name (clientInfo), provider: where it sends the tool results (None: unknown)"""
        self.plugin = plugin
        self.client = client
        self.provider = provider

    def config(self, version=None):
        config = copy.deepcopy(self.plugin.config)
        if not config.get('projectName'):
            raise ToolError('no project selected in the Districts Modeler')
        if version:
            config['versionName'] = version
        if not config.get('versionName'):
            raise ToolError('no version loaded; pass a version name or load a version in the Districts Modeler')
        return config

    @contextlib.contextmanager
    def cursor(self, config, readOnly=False, plain=False):
        """readOnly: PostgreSQL refuses every write (the tools that run the AI's own SQL); plain: rows as tuples"""
        conn = dbConnect(config, False)
        if not conn:
            raise ToolError('no connection to the project database {}'.format(config.get('projectName')))
        try:
            if readOnly:
                conn.set_session(readonly=True, autocommit=False)
            else:
                conn.autocommit = False
            cur = conn.cursor() if plain else conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            if config.get('versionName'):
                cur.execute('SELECT 1 FROM public.versionhandling WHERE name = %s;', (config['versionName'],))
                if not cur.fetchone():
                    raise ToolError('version {} does not exist in project {}'.format(config['versionName'], config['projectName']))
            yield cur
        finally:
            conn.rollback()
            conn.close()

    def aiSettings(self):
        from ..ai.access import loadAiSettings
        with self.cursor(dict(copy.deepcopy(self.plugin.config), versionName='')) as cur:
            return loadAiSettings(cur)

    def confirm(self, text):
        """the user's yes in QGIS; MCP clients cannot answer it themselves"""
        from qgis.PyQt.QtWidgets import QMessageBox
        from qgis.utils import iface
        from ..utility_functions.translations import tr_msg
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        answer = QMessageBox.question(iface.mainWindow() if iface else None, tr_msg('AI assistant'), text, buttons,
                                      QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def ask(self, text, choices):
        """the user's choice in QGIS among choices [(key, label)], the last one being the cancel; None when cancelled"""
        from qgis.PyQt.QtWidgets import QMessageBox
        from qgis.utils import iface
        from ..utility_functions.translations import tr_msg
        box = QMessageBox(QMessageBox.Icon.Question, tr_msg('AI assistant'), text, QMessageBox.StandardButton.NoButton,
                          iface.mainWindow() if iface else None)
        buttons = {}
        for k, (key, label) in enumerate(choices):
            role = QMessageBox.ButtonRole.RejectRole if k == len(choices) - 1 else QMessageBox.ButtonRole.AcceptRole
            buttons[box.addButton(label, role)] = key
        cancel = [b for b, key in buttons.items() if key == choices[-1][0]][0]
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        key = buttons.get(box.clickedButton())
        return None if key in (None, choices[-1][0]) else key

    def jobRunning(self):
        return bool(getattr(self.plugin, 'process_running', False)) or QThreadPool.globalInstance().activeThreadCount() > 0


def listTools():
    # the kind as MCP's standard tool annotations, which clients show or use for their own confirmation
    return [{'name': t['name'], 'description': t['description'], 'inputSchema': t['input_schema'],
             'annotations': {'readOnlyHint': t.get('kind', 'read') == 'read', 'destructiveHint': False}} for t in TOOLS]


def callTool(ctx, name, args):
    for t in TOOLS:
        if t['name'] == name:
            checkPermission(ctx, name)
            return t['handler'](ctx, args or {})
    raise ToolError('unknown tool {}'.format(name))


def checkPermission(ctx, name):
    """the project's permission (public.ai_settings, OpenSpec ai-chat-panel D3) for the chat and the MCP bridge alike;
    without a selected project the tool reports that itself"""
    from ..ai.access import PROVIDERS, SQL_TOOLS, providerAllowed, toolAllowed
    if not ctx.plugin.config.get('projectName'):
        return
    settings = ctx.aiSettings()
    kind = toolKind(name)
    if not toolAllowed(settings, name, ctx.provider, kind):
        project = ctx.plugin.config['projectName']
        if toolAllowed(settings, name, ctx.provider):
            raise ToolError('read only is on in project {}: {} changes data or starts a job; the user can switch "Read only" '
                            'off in the Districts Modeler, tab AI assistant'.format(project, name))
        if not providerAllowed(settings, ctx.provider):
            if ctx.provider is None:
                raise ToolError('the AI client {} is unknown: project {} allows it only when every AI provider is allowed '
                                '(Districts Modeler, tab AI assistant, Permission ...)'.format(ctx.client or '(no name)', project))
            raise ToolError('the AI assistant is not allowed for {} in project {} (Districts Modeler, tab AI assistant, Permission ...)'.format(
                PROVIDERS[ctx.provider], project))
        if name in SQL_TOOLS and not settings.get('sql_query'):
            raise ToolError('free database queries are switched off in project {}: the user can switch on "Free database queries" in '
                            'the Districts Modeler, tab AI assistant; until then use the other tools'.format(project))
        raise ToolError('the tool {} is switched off in project {}'.format(name, project))


def allowedTools(ctx):
    """the tool definitions the project allows"""
    from ..ai.access import toolAllowed
    settings = ctx.aiSettings()
    return [t for t in listTools() if toolAllowed(settings, t['name'], ctx.provider, toolKind(t['name']))]


# ---------------- state ----------------
@tool('project_state', 'State of the Districts Modeler: project, versions, loaded version, templates, networks, feature counts, '
      'whether a job (simulation, sizing, optimization) is running and whether free database queries (sql_query, db_schema) '
      'are switched on in the project.', VERSION)
def projectState(ctx, args):
    from ..network_pumps_dialog import projectTemplates
    base = ctx.plugin.config
    if not base.get('projectName'):
        raise ToolError('no project selected in the Districts Modeler')
    config = ctx.config(args.get('version')) if (args.get('version') or base.get('versionName')) else None
    out = {'project': base['projectName'], 'loaded_version': base.get('versionName') or None, 'job_running': ctx.jobRunning(),
           'free_queries': bool(ctx.aiSettings().get('sql_query'))}
    with ctx.cursor(dict(copy.deepcopy(base), versionName='')) as cur:
        cur.execute('SELECT id, id_base, name, description FROM public.versionhandling ORDER BY id;')
        out['versions'] = [{'id': r['id'], 'parent_id': r['id_base'], 'name': r['name'], 'description': r['description']} for r in cur.fetchall()]
        out['templates'] = projectTemplates(cur)
    if config:
        with ctx.cursor(config) as cur:
            counts = {}
            for table in ('customers', 'energy_plants', 'lines', 'junctions', 'buildings', 'streets'):
                cur.execute('SELECT to_regclass(%s) IS NOT NULL AS ok;', ('"{}"."{}"'.format(config['versionName'], table),))
                if cur.fetchone()['ok']:
                    cur.execute('SELECT count(*) AS n FROM "{}"."{}";'.format(config['versionName'], table))  # nosec B608
                    counts[table] = cur.fetchone()['n']
            out['version'] = config['versionName']
            out['feature_counts'] = counts
            if counts.get('lines'):
                cur.execute('SELECT DISTINCT network FROM "{}".lines ORDER BY network;'.format(config['versionName']))  # nosec B608
                out['networks'] = [r['network'] for r in cur.fetchall()]
    return out


@tool('layers', 'Layers of the QGIS project: name, id, type, feature count, visibility, CRS.')
def layers(ctx, args):
    project = QgsProject.instance()
    root = project.layerTreeRoot()
    out = []
    for layer in project.mapLayers().values():
        node = root.findLayer(layer.id())
        entry = {'name': layer.name(), 'id': layer.id(), 'visible': bool(node and node.isVisible()), 'crs': layer.crs().authid(),
                 'provider': layer.providerType()}
        if isinstance(layer, QgsVectorLayer):
            entry.update(type='vector', geometry=QgsWkbTypes.displayString(layer.wkbType()), feature_count=layer.featureCount(),
                         fields=[f.name() for f in layer.fields()])
        else:
            entry['type'] = 'raster' if isinstance(layer, QgsRasterLayer) else type(layer).__name__
        out.append(entry)
    return {'layers': sorted(out, key=lambda e: e['name'])}


def findLayer(name):
    project = QgsProject.instance()
    layer = project.mapLayer(name) or next(iter(project.mapLayersByName(name)), None)
    if not isinstance(layer, QgsVectorLayer):
        raise ToolError('no vector layer {} in the QGIS project (see the tool layers)'.format(name))
    return layer


@tool('features', 'Features of a vector layer: attributes and a geometry summary, optionally filtered with a QGIS expression.',
      {'layer': {'type': 'string', 'description': 'layer name or id'},
       'filter': {'type': 'string', 'description': 'QGIS expression, e.g. "id" IN (3, 7)'},
       'fields': {'type': 'array', 'items': {'type': 'string'}},
       'limit': {'type': 'integer', 'description': 'at most {} (default 100)'.format(MAX_FEATURES)},
       'geometry': {'type': 'boolean', 'description': 'include the geometry as WKT (default false: centroid only)'}}, ['layer'])
def features(ctx, args):
    layer = findLayer(args['layer'])
    limit = max(1, min(int(args.get('limit') or 100), MAX_FEATURES))
    request = QgsFeatureRequest()
    if args.get('filter'):
        request.setFilterExpression(args['filter'])
    names = args.get('fields') or [f.name() for f in layer.fields()]
    unknown = [n for n in names if layer.fields().indexOf(n) < 0]
    if unknown:
        raise ToolError('unknown fields {} of layer {}'.format(', '.join(unknown), layer.name()))
    out, cut = [], False
    for k, feature in enumerate(layer.getFeatures(request)):
        if k >= limit:
            cut = True
            break
        entry = {'fid': feature.id(), 'attributes': {n: jsonValue(feature[n]) for n in names}}
        geom = feature.geometry()
        if geom and not geom.isNull():
            entry['geometry'] = geom.asWkt(2) if args.get('geometry') else {'centroid': geom.centroid().asWkt(2), 'length': round(geom.length(), 2)}
        out.append(entry)
    if request.filterExpression() and request.filterExpression().hasParserError():
        raise ToolError('filter: ' + request.filterExpression().parserErrorString())
    return {'layer': layer.name(), 'features': out, 'cut': cut, 'limit': limit}


def jsonValue(value):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, decimal.Decimal):
        return round(float(value), 6)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat(sep=' ') if isinstance(value, datetime.datetime) else value.isoformat()
    if hasattr(value, 'isNull') and value.isNull():
        return None
    return str(value)


@tool('render_map', 'Image (PNG) of the map with the visible layers, of a layer\'s extent or a given extent.',
      {'layer': {'type': 'string', 'description': 'zoom to this layer (name or id)'},
       'extent': {'type': 'array', 'items': {'type': 'number'}, 'description': '[xmin, ymin, xmax, ymax] in the project CRS'},
       'width': {'type': 'integer'}, 'height': {'type': 'integer'}})
def renderMap(ctx, args):
    project = QgsProject.instance()
    visible = [layer for layer in project.layerTreeRoot().checkedLayers()]
    if not visible:
        raise ToolError('no visible layer in the QGIS project')
    settings = QgsMapSettings()
    settings.setLayers(visible)
    settings.setDestinationCrs(project.crs())
    width, height = min(int(args.get('width') or 800), 2000), min(int(args.get('height') or 600), 2000)
    settings.setOutputSize(QSize(width, height))
    if args.get('extent'):
        settings.setExtent(QgsRectangle(*[float(v) for v in args['extent']]))
    elif args.get('layer'):
        layer = findLayer(args['layer'])
        settings.setExtent(settings.layerExtentToOutputExtent(layer, layer.extent()).buffered(10))
    else:
        canvas = getattr(getattr(ctx.plugin, 'iface', None), 'mapCanvas', lambda: None)()
        settings.setExtent(canvas.extent() if canvas else visible[0].extent())
    job = QgsMapRendererParallelJob(settings)
    job.start()
    job.waitForFinished()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    job.renderedImage().save(buffer, 'PNG')
    return {'image_png_base64': base64.b64encode(bytes(data)).decode('ascii'), 'width': width, 'height': height}


# ---------------- raw data ----------------
@tool('result_tables', 'Result tables of a version (customers, energy plants, lines, KPIs), the simulated time range, the '
      'results basis (full year, representative periods) and whether a job is running (results may be incomplete).', VERSION)
def resultTablesTool(ctx, args):
    from ..utility_functions.version_kpis import resultsBasis
    config = ctx.config(args.get('version'))
    with ctx.cursor(config) as cur:
        cur.execute("""SELECT c.relname AS name, c.reltuples::bigint AS rows FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relkind = 'r' AND (c.relname LIKE '%%\\_s\\_%%' OR c.relname LIKE 'kpi\\_%%') ORDER BY c.relname;""",
                    (config['versionName'],))
        tables = [{'table': r['name'], 'rows_estimate': max(0, r['rows'])} for r in cur.fetchall()]
        basis = resultsBasis(cur, config)
    out = {'version': config['versionName'], 'tables': tables, 'results_basis': basis, 'job_running': ctx.jobRunning()}
    if out['job_running']:
        out['note'] = 'a job is running: the result tables may be incomplete, figures are provisional'
    return out


AGGREGATIONS = ('summary', 'day', 'raw')


@tool('result_series', 'Values of a result table: per feature min/max/mean (summary), daily min/max/mean (day) or the raw '
      'time steps (raw, limited). Tables: see result_tables.',
      dict(VERSION, table={'type': 'string'}, feature_ids={'type': 'array', 'items': {'type': 'integer'}},
           time_from={'type': 'string', 'description': 'yyyy-mm-dd hh:mm:ss'}, time_to={'type': 'string'},
           aggregation={'type': 'string', 'enum': list(AGGREGATIONS)}, limit={'type': 'integer'}), ['table'])
def resultSeries(ctx, args):
    config = ctx.config(args.get('version'))
    schema = config['versionName']
    aggregation = args.get('aggregation') or 'summary'
    if aggregation not in AGGREGATIONS:
        raise ToolError('aggregation must be one of ' + ', '.join(AGGREGATIONS))
    with ctx.cursor(config) as cur:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s;", (schema, args['table']))
        columns = [r['column_name'] for r in cur.fetchall()]
        if not columns:
            raise ToolError('no table {} in version {} (see result_tables)'.format(args['table'], schema))
        values = [c for c in columns if c.startswith('$')]
        if not values or 'time' not in columns:
            raise ToolError('{} is not a result table with a time column'.format(args['table']))
        keys = [c for c in ('fid', 'component', 'carrier', 'pump') if c in columns]
        where, params = ['true'], []
        if args.get('feature_ids'):
            where.append('fid = ANY(%s)')
            params.append([int(i) for i in args['feature_ids']])
        for key, op in (('time_from', '>='), ('time_to', '<=')):
            if args.get(key):
                where.append('time {} %s'.format(op))
                params.append(args[key])
        table = '"{}"."{}"'.format(schema, args['table'])
        value = '"{}"'.format(values[0])
        group = ', '.join(keys)
        if aggregation == 'summary':
            sql = 'SELECT {g}{c} min({v}) AS min, max({v}) AS max, avg({v}) AS mean, count(*) AS n, min(time) AS t0, max(time) AS t1 FROM {t} WHERE {w}{gb} ORDER BY 1'.format(
                g=group, c=', ' if group else '', v=value, t=table, w=' AND '.join(where), gb=' GROUP BY ' + group if group else '')
        elif aggregation == 'day':
            sql = "SELECT {g}{c} date_trunc('day', time) AS day, min({v}) AS min, max({v}) AS max, avg({v}) AS mean FROM {t} WHERE {w} GROUP BY {g}{c} day ORDER BY {g}{c} day".format(
                g=group, c=', ' if group else '', v=value, t=table, w=' AND '.join(where))
        else:
            # segments of a line are averaged
            sql = 'SELECT {g}{c} time, avg({v}) AS value FROM {t} WHERE {w} GROUP BY {g}{c} time ORDER BY {g}{c} time'.format(
                g=group, c=', ' if group else '', v=value, t=table, w=' AND '.join(where))
        limit = max(1, min(int(args.get('limit') or 1000), MAX_SERIES_ROWS))
        cur.execute(sql + ' LIMIT %s;', params + [limit + 1])  # nosec B608
        rows = [{k: jsonValue(v) for k, v in r.items()} for r in cur.fetchall()]
    return {'table': args['table'], 'column': values[0], 'aggregation': aggregation, 'rows': rows[:limit], 'cut': len(rows) > limit,
            'job_running': ctx.jobRunning()}


@tool('run_log', 'Errors of the IDA runs of a version (result.json) and the end of the newest runner.log.', VERSION)
def runLog(ctx, args):
    from ..utility_functions.model_checks import versionDir
    import json
    config = ctx.config(args.get('version'))
    root = versionDir(config)
    errors, logs = [], []
    for folder, _, files in os.walk(root):
        if 'result.json' in files:
            try:
                with open(os.path.join(folder, 'result.json')) as f:
                    result = json.load(f)
                errors.append({'folder': os.path.relpath(folder, root), 'ok': result.get('ok'), 'errors': result.get('errors') or []})
            except (OSError, ValueError) as e:
                errors.append({'folder': os.path.relpath(folder, root), 'unreadable': str(e)})
        if 'runner.log' in files:
            logs.append(os.path.join(folder, 'runner.log'))
    out = {'version': config['versionName'], 'results': errors}
    if logs:
        newest = max(logs, key=os.path.getmtime)
        with open(newest, errors='replace') as f:
            out['runner_log'] = {'file': os.path.relpath(newest, root), 'tail': f.read()[-4000:]}
    return out


def solverFolders(ctx, args):
    import tempfile
    from ..utility_functions.model_checks import versionDir
    from ..utility_functions.solver_log import screenFolders
    config = ctx.config(args.get('version'))
    return config, versionDir(config), screenFolders(versionDir(config), tempfile.gettempdir())


def chosenFolder(args, folders, version_dir):
    """the folder of args['folder'] (a path listed by solver_log); default: the newest run of the version, else the newest"""
    from ..utility_functions.solver_log import SCREEN, headerOf, matchesVersion, readText
    if not folders:
        raise ToolError('no IDA solver output (SCREEN.TXT in %TEMP%\\idamod* or in the version folder): run the simulation first')
    wanted = args.get('folder')
    if wanted:
        for folder in folders:
            if os.path.normcase(os.path.normpath(folder)) == os.path.normcase(os.path.normpath(wanted)):
                return folder
        raise ToolError('{} is not an IDA folder of this version; pass one of the folders listed by solver_log'.format(wanted))
    runs = [f for f in folders if not isDebugCopy(f)] or folders
    for folder in runs:
        source = headerOf(readText(os.path.join(folder, SCREEN), 20000).splitlines()).get('source')
        if matchesVersion(source, version_dir):
            return folder
    return runs[0]


def isDebugCopy(folder):
    from ..utility_functions.solver_log import DEBUG_DIR
    return os.path.basename(os.path.dirname(os.path.normpath(folder))).lower() == DEBUG_DIR


@tool('solver_log', 'IDA solver output of a run (SCREEN.TXT): solver messages by category (boundary values, connections, '
      'singular matrix, initial values, Newton, step size, files, license) with a hint each, the last step and module before '
      'the end, the end of the log, and the debug command that traces a step into ida_lispL.TRC; includes the procedure '
      'for debugging numerical problems.',
      dict(VERSION, folder={'type': 'string', 'description': 'IDA folder listed in folders (default: the newest run of the version)'}))
def solverLogTool(ctx, args):
    import datetime as dt
    from ..utility_functions.solver_log import (
        DEBUG_GUIDE, SCREEN, debugCommand, debugStatus, headerOf, matchesVersion, parseScreen, readText, traceFile,
    )
    config, version_dir, folders = solverFolders(ctx, args)
    listed = []
    for folder in folders:
        screen = os.path.join(folder, SCREEN)
        source = headerOf(readText(screen, 20000).splitlines()).get('source')
        listed.append({'folder': folder, 'modified': dt.datetime.fromtimestamp(os.path.getmtime(screen)).isoformat(timespec='seconds'),
                       'source': source, 'matches_version': matchesVersion(source, version_dir), 'debug_copy': isDebugCopy(folder)})
    folder = chosenFolder(args, folders, version_dir)
    parsed = parseScreen(readText(os.path.join(folder, SCREEN)))
    step = parsed['last_step']['step'] if parsed['last_step'] else None
    trace = traceFile(folder)
    return {'version': config['versionName'], 'folders': listed, 'folder': folder, **parsed,
            'debug': dict(debugCommand(config.get('pathDistricts'), folder, None if step is None else max(0, step - 3)),
                          trace_exists=bool(trace), guide=DEBUG_GUIDE),
            'debug_run': debugStatus(folder)}


@tool('solver_trace', 'Search the solver trace ida_lispL.TRC of an IDA folder (written by the debug command of solver_log): lines '
      'matching a component or variable name (regular expression), with context lines; without a pattern the end of the trace.',
      dict(VERSION, folder={'type': 'string', 'description': 'IDA folder listed by solver_log (default: the folder with the newest trace)'},
           pattern={'type': 'string', 'description': 'regular expression, case-insensitive, e.g. a component name Pipebundle_1905'},
           limit={'type': 'integer', 'description': 'maximum number of matches (default 100, at most 500)'},
           context={'type': 'integer', 'description': 'lines before and after each match (default 2, at most 10)'}))
def solverTraceTool(ctx, args):
    from ..utility_functions.solver_log import debugCommand, traceFile, traceSearch
    config, version_dir, folders = solverFolders(ctx, args)
    traced = sorted((f for f in folders if traceFile(f)), key=lambda f: os.path.getmtime(traceFile(f)), reverse=True)
    folder = chosenFolder(args, folders, version_dir) if args.get('folder') or not traced else traced[0]
    trace = traceFile(folder)
    if not trace:
        raise ToolError('no trace in {}: run the debug command first ({})'.format(folder, debugCommand(config.get('pathDistricts'), folder)['command']))
    try:
        re.compile(args.get('pattern') or '')
    except re.error as e:
        raise ToolError('pattern is no regular expression: {}'.format(e)) from e
    limit = max(1, min(int(args.get('limit') or 100), 500))
    context = max(0, min(int(args['context']) if args.get('context') is not None else 2, 10))
    return dict(traceSearch(trace, args.get('pattern'), limit, context), folder=folder, version=config['versionName'])


@tool('solver_debug', 'Start the debug run of the IDA solver (asks the user in QGIS first, every time): copies the IDA folder of a '
      'run to <version>/solver_debug/idamod_<time> and starts IDASolver i=ida_lisp l/<step> there in the background; it '
      'writes the Jacobian and the state of all variables from that step into ida_lispL.TRC. Returns at once: follow it with '
      'solver_log (folder = the copy, debug_run) and read the trace with solver_trace. One run at a time, stopped after the time limit.',
      dict(VERSION, folder={'type': 'string', 'description': 'IDA folder listed by solver_log (default: the newest run of the version)'},
           step={'type': 'integer', 'description': 'time step (NStepTot) to start the trace at (default: 3 steps before the last step of SCREEN.TXT)'},
           timeout_min={'type': 'integer', 'description': 'time limit in minutes (default 30, at most 120)'}), kind='writes')
def solverDebugTool(ctx, args):
    from ..utility_functions.solver_log import SCREEN, copyForDebug, parseScreen, readText, runningJob, solverExe, startDebug
    from ..utility_functions.translations import tr_msg
    config, version_dir, folders = solverFolders(ctx, args)
    folder = chosenFolder(args, folders, version_dir)
    running = runningJob()
    if running:
        raise ToolError('a debug run is still going in {}; follow it with solver_log'.format(running['folder']))
    exe = solverExe(config.get('pathDistricts'))
    if not os.path.exists(exe):
        raise ToolError('IDA solver not found: {}'.format(exe))
    if args.get('step') is not None:
        step = max(0, int(args['step']))
    else:
        last = parseScreen(readText(os.path.join(folder, SCREEN)))['last_step']
        if not last:
            raise ToolError('SCREEN.TXT of {} has no step; pass the step'.format(folder))
        step = max(0, last['step'] - 3)
    timeout_min = max(1, min(int(args.get('timeout_min') or 30), 120))
    question = tr_msg('The AI asks to run the IDA solver again to debug a simulation:\n\n{}\n\nfrom time step {}, on a copy in '
                      '{}, for at most {} minutes. The trace can take several hundred MB.\n\nStart the debug run?')
    with asking('a debug run'):
        agreed = ctx.confirm(question.format(folder, step, os.path.join(version_dir, 'solver_debug'), timeout_min))
    if not agreed:
        raise ToolError('the user declined the debug run')
    copy_dir = copyForDebug(folder, version_dir)
    try:
        startDebug(exe, copy_dir, step, timeout_min * 60)
    except (OSError, RuntimeError) as e:
        raise ToolError('the debug run did not start: {}'.format(e)) from e
    return {'version': config['versionName'], 'started': True, 'folder': copy_dir, 'source_folder': folder, 'step': step,
            'timeout_min': timeout_min, 'next': 'solver_log with folder = {} shows the run; solver_trace reads the trace'.format(copy_dir)}


# ---------------- jobs (OpenSpec ai-modelling-jobs) ----------------
JOB_NOTE = (' Kind writes: refused while the project is "Read only"; QGIS asks the user first (Run, Run on a copy, Cancel). '
            'Runs on the loaded version (or its copy <version>_ai<k>), returns at once with a job id: follow it with job_status.')
NAMES = {'type': 'array', 'items': {'type': 'string'}}


def startJobTool(ctx, args, name):
    """checks, the dialog set up, the question, then the job in the background"""
    from ..utility_functions.translations import tr_msg
    from .jobs import KINDS, currentJob, openConfigured, startJob
    from ..utility_functions.dialog import closeDialog
    kind = KINDS[name]
    config = ctx.config(None)
    if args.get('version') and args['version'] != config['versionName']:
        raise ToolError('jobs run on the loaded version {}; ask the user to load {} first'.format(config['versionName'], args['version']))
    running = currentJob()
    if running:
        raise ToolError('job {} ({}) is still {}; follow it with job_status'.format(running.id, running.kind.name, running.state))
    if ctx.jobRunning():
        raise ToolError('a job is running in the Districts Modeler; wait until it has finished')
    try:
        dlg = openConfigured(ctx.plugin, kind, args)
    except ToolError:
        raise
    except Exception as e:
        raise ToolError(str(e)) from e
    try:
        question = tr_msg('The AI asks to run a job in version {}:\n\n{}\n\n{}\n\nRun it here, or on a copy (a new child version '
                          '{}_ai<k>, loaded in its place)?').format(config['versionName'], kind.title(), kind.overwrites(ctx.plugin, dlg),
                                                                    config['versionName'])
        with asking(kind.title()):
            choice = ctx.ask(question, [('run', tr_msg('Run')), ('copy', tr_msg('Run on a copy')), ('cancel', tr_msg('Cancel'))])
    except BaseException:
        closeDialog(dlg)
        raise
    if choice is None:
        closeDialog(dlg)
        raise ToolError('the user declined the job')
    if choice == 'copy':
        # the dialog belongs to this version: the copy opens its own
        closeDialog(dlg)
        job = startJob(ctx.plugin, kind, args, True)
    else:
        job = startJob(ctx.plugin, kind, args, False, dlg)
    out = job.status()
    out['next'] = 'job_status with job = {} until the state is finished, failed or stopped'.format(job.id)
    return out


@tool('run_pipe_laying', 'Pipe laying along the streets for the loaded version, saved into it (the button Pipe laying).' + JOB_NOTE,
      dict(VERSION, heating={'type': 'boolean', 'description': 'lay a heating network (default: as the dialog was last set)'},
           cooling={'type': 'boolean', 'description': 'lay a cooling network'},
           network={'type': 'string', 'description': 'network number'},
           heating_customer_template={'type': 'string', 'description': 'template of the connected heating customers'},
           cooling_customer_template={'type': 'string', 'description': 'template of the connected cooling customers'}), kind='writes')
def runPipeLayingTool(ctx, args):
    return startJobTool(ctx, args, 'run_pipe_laying')


@tool('run_topology', 'Network topology of the loaded version (junctions, connections, cleanup), saved into it (the button Generate '
      'topology).' + JOB_NOTE,
      dict(VERSION, networks=dict(NAMES, description='networks to process (default: as the dialog shows)'),
           delete_network_ends={'type': 'boolean'}, connect_customers={'type': 'boolean'}, connect_plants={'type': 'boolean'},
           delete_unconnected_customers={'type': 'boolean'}, delete_unconnected_lines={'type': 'boolean'}), kind='writes')
def runTopologyTool(ctx, args):
    return startJobTool(ctx, args, 'run_topology')


@tool('run_pipe_sizing', 'Pipe sizing of the loaded version, saved into it (the button Pipe sizing). Uses the circuits the sizing '
      'dialog remembers for the version; circuits replaces them.' + JOB_NOTE,
      dict(VERSION, network={'type': 'string', 'description': 'network model'},
           circuits={'type': 'array', 'description': 'liquid circuits (default: the remembered ones)', 'items': {
               'type': 'object', 'properties': {'supply': {'type': 'string', 'description': 'supply sequence'},
                                                'supply_temperature': {'type': 'number'},
                                                'return': {'type': 'string', 'description': 'return sequence'},
                                                'return_temperature': {'type': 'number'},
                                                'load_column': {'type': 'string', 'description': 'numeric customer column with the load'}},
               'required': ['supply', 'supply_temperature', 'return', 'return_temperature', 'load_column']}}), kind='writes')
def runPipeSizingTool(ctx, args):
    return startJobTool(ctx, args, 'run_pipe_sizing')


@tool('build_model', 'Build the IDA Districts network model of the loaded version (the button Build network model).' + JOB_NOTE,
      dict(VERSION, networks=dict(NAMES, description='networks (default: as the dialog shows)'),
           submodels=dict(NAMES, description='submodels (default: as the dialog shows)')), kind='writes')
def buildModelTool(ctx, args):
    return startJobTool(ctx, args, 'build_model')


@tool('run_simulation', 'Simulate built submodels of the loaded version with IDA Districts (the button Run model). On failure read '
      'solver_log first.' + JOB_NOTE,
      dict(VERSION, submodels=dict(NAMES, description='submodels (default: as the dialog shows)')), kind='writes')
def runSimulationTool(ctx, args):
    return startJobTool(ctx, args, 'run_simulation')


@tool('load_results', 'Load the simulation results of the loaded version into its result tables (the button Load results).' + JOB_NOTE,
      dict(VERSION, submodels=dict(NAMES, description='submodels (default: as the dialog shows)')), kind='writes')
def loadResultsTool(ctx, args):
    return startJobTool(ctx, args, 'load_results')


@tool('job_status', 'State of a job started by run_pipe_laying, run_topology, run_pipe_sizing, build_model, run_simulation or '
      'load_results: copying, running, saving, finished, failed or stopped, its messages and, at the end, its result. Without job: '
      'the latest job.', {'job': {'type': 'string', 'description': 'job id (default: the latest)'}})
def jobStatusTool(ctx, args):
    from .jobs import CURRENT, JOBS
    if args.get('job'):
        job = JOBS.get(args['job'])
        if job is None:
            raise ToolError('unknown job {} (jobs of this QGIS session: {})'.format(args['job'], ', '.join(JOBS) or 'none'))
    else:
        job = CURRENT[0] if CURRENT else None
        if job is None:
            raise ToolError('no job was started in this QGIS session')
    return job.status()


# ---------------- free queries (OpenSpec ai-sql-query) ----------------
def singleStatement(sql):
    """the query without its closing semicolon. psycopg2 sends the simple protocol, where 'COMMIT; DELETE ...' in one
    text would leave the rolled-back transaction: no semicolon at all, also not in a literal or a comment"""
    text = (sql or '').strip()
    if text.endswith(';'):
        text = text[:-1].rstrip()
    if not text:
        raise ToolError('sql is empty')
    if ';' in text:
        raise ToolError('a query must not contain a semicolon (one statement per call; also not inside a text literal or a '
                        'comment: write chr(59) where a text needs one)')
    return text


def sqlCell(value):
    """(JSON value, cut?)"""
    if isinstance(value, (bytes, memoryview)):
        value = '\\x' + bytes(value).hex()
    elif isinstance(value, (list, dict)):
        value = json.dumps(value, default=str)
    value = jsonValue(value)
    if isinstance(value, str) and len(value) > SQL_MAX_CELL:
        return value[:SQL_MAX_CELL] + '…', True
    return value, False


def logQuery(ctx, config, sql, outcome):
    """what the AI ran is traceable in QGIS (S6); never a value of the result"""
    from qgis.core import QgsMessageLog
    from ..utility_functions.compat import MessageInfo
    text = sql if len(sql) <= SQL_LOG_CHARS else sql[:SQL_LOG_CHARS] + '…'
    QgsMessageLog.logMessage('AI query ({}, project {}, version {}): {} → {}'.format(
        ctx.client or 'AI assistant tab', config.get('projectName'), config.get('versionName') or '-', text, outcome), 'Districts', MessageInfo)


def sqlConfig(ctx, version):
    """the loaded version by default; without one the query sees only public"""
    base = ctx.plugin.config
    if not base.get('projectName'):
        raise ToolError('no project selected in the Districts Modeler')
    return dict(copy.deepcopy(base), versionName=version or base.get('versionName') or '')


def quoteIdent(name):
    return '"{}"'.format(str(name).replace('"', '""'))


@tool('sql_query', 'One read-only SQL query (SELECT, VALUES or WITH ... SELECT) on the project database, for questions no other tool '
      'answers. Tables of the version and of public need no schema prefix. Call db_schema first for table and column names. Select '
      'only the columns needed, aggregate result tables (columns "$<variable>", time) in SQL, and never select a geometry as stored '
      '(use ST_AsText(ST_Centroid(geom)), ST_Length(geom)). No semicolon inside the query; statements that write are refused. '
      'Limits: {} s, {} rows by default (at most {}), cells cut at {} characters.'.format(
          SQL_TIMEOUT_MS // 1000, SQL_DEFAULT_ROWS, MAX_FEATURES, SQL_MAX_CELL),
      dict(VERSION, sql={'type': 'string', 'description': 'one query, without a semicolon inside'},
           limit={'type': 'integer', 'description': 'rows returned, at most {} (default {})'.format(MAX_FEATURES, SQL_DEFAULT_ROWS)}), ['sql'])
def sqlQueryTool(ctx, args):
    config = sqlConfig(ctx, args.get('version'))
    raw = str(args.get('sql') or '')
    limit = max(1, min(int(args.get('limit') or SQL_DEFAULT_ROWS), MAX_FEATURES))
    try:
        text = singleStatement(raw)
        with ctx.cursor(config, readOnly=True, plain=True) as cur:
            path = ', '.join(([quoteIdent(config['versionName'])] if config['versionName'] else []) + ['public'])
            cur.execute("SELECT set_config('statement_timeout', %s, true), set_config('lock_timeout', %s, true), set_config('search_path', %s, true);",
                        (str(int(SQL_TIMEOUT_MS)), str(int(SQL_LOCK_TIMEOUT_MS)), path))
            try:
                # DECLARE takes only a query (no COMMIT, SET, COPY, DDL, DML, no data-modifying WITH): the server's parser is the filter
                cur.execute('DECLARE districts_ai NO SCROLL CURSOR FOR ' + text)  # nosec B608
                cur.execute('FETCH {} FROM districts_ai;'.format(limit + 1))
                columns = [d[0] for d in cur.description]
                fetched = cur.fetchall()
            except psycopg2.Error as e:
                message = str(e).strip()
                if isinstance(e, psycopg2.extensions.QueryCanceledError):
                    message += ' (limit {} s: aggregate, filter or select fewer rows)'.format(SQL_TIMEOUT_MS // 1000)
                raise ToolError(message) from e
    except ToolError as e:
        logQuery(ctx, config, raw.strip(), 'error: {}'.format(e))
        raise
    rows, cut_columns = [], set()
    for record in fetched[:limit]:
        row = []
        for name, value in zip(columns, record):
            value, cut = sqlCell(value)
            if cut:
                cut_columns.add(name)
            row.append(value)
        rows.append(row)
    more = len(fetched) > limit
    logQuery(ctx, config, text, '{} rows{}'.format(len(rows), ' (more exist)' if more else ''))
    out = {'columns': columns, 'rows': rows, 'row_count': len(rows), 'cut': more, 'cut_columns': sorted(cut_columns),
           'version': config['versionName'] or None, 'job_running': ctx.jobRunning()}
    if cut_columns:
        out['note'] = 'cells longer than {} characters were cut: select ST_AsText(ST_Centroid(geom)), ST_Length(geom) or left(text, n)'.format(SQL_MAX_CELL)
    return out


RELATION_KINDS = {'r': 'table', 'p': 'table', 'v': 'view', 'm': 'view', 'f': 'table'}


def schemaTables(cur, schema):
    cur.execute("""SELECT c.relname AS name, c.relkind AS kind, c.reltuples::bigint AS rows FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relkind = ANY(%s) ORDER BY c.relname;""",
                (schema, list(RELATION_KINDS)))
    return [{'table': r['name'], 'kind': RELATION_KINDS[r['kind']], 'rows_estimate': max(0, r['rows'])} for r in cur.fetchall()]


def tableDescription(cur, schema, table):
    cur.execute("""SELECT column_name, CASE WHEN data_type IN ('USER-DEFINED', 'ARRAY') THEN udt_name ELSE data_type END AS type, is_nullable
        FROM information_schema.columns WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position;""", (schema, table))
    columns = [{'name': r['column_name'], 'type': r['type'], 'nullable': r['is_nullable'] == 'YES'} for r in cur.fetchall()]
    if not columns:
        return None
    out = {'schema': schema, 'table': table, 'columns': columns}
    cur.execute("""SELECT con.contype AS kind, pg_get_constraintdef(con.oid) AS definition FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = %s AND c.relname = %s AND con.contype IN ('p', 'f') ORDER BY con.contype DESC, con.conname;""", (schema, table))
    constraints = cur.fetchall()
    out['primary_key'] = next((r['definition'] for r in constraints if r['kind'] == 'p'), None)
    out['foreign_keys'] = [r['definition'] for r in constraints if r['kind'] == 'f']
    cur.execute("SELECT to_regclass('public.geometry_columns') IS NOT NULL AS ok;")
    if cur.fetchone()['ok']:
        cur.execute('SELECT f_geometry_column AS col, type, srid FROM public.geometry_columns WHERE f_table_schema = %s AND f_table_name = %s;',
                    (schema, table))
        out['geometry'] = [{'column': r['col'], 'type': r['type'], 'srid': r['srid']} for r in cur.fetchall()]
    return out


@tool('db_schema', 'Structure of the project database, without rows: no arguments: the schemas (public and one per version) with '
      'their table counts and the tables of public and of the loaded version; schema: the tables of that schema; table: its columns '
      'with types, primary key, foreign keys and geometry type. Call it before the first sql_query.',
      dict(VERSION, schema={'type': 'string', 'description': 'schema name (public or a version name)'},
           table={'type': 'string', 'description': 'table name; looked up in schema, else in the version, then in public'}))
def dbSchemaTool(ctx, args):
    config = sqlConfig(ctx, args.get('version'))
    version = config['versionName']
    with ctx.cursor(config, readOnly=True) as cur:
        if args.get('table'):
            for schema in ([args['schema']] if args.get('schema') else [s for s in (version, 'public') if s]):
                out = tableDescription(cur, schema, args['table'])
                if out:
                    return out
            raise ToolError('no table {} in {}: call db_schema without table for the list'.format(
                args['table'], args.get('schema') or ' or '.join(s for s in (version, 'public') if s)))
        if args.get('schema'):
            tables = schemaTables(cur, args['schema'])
            if not tables:
                raise ToolError('no schema {} with tables: call db_schema without arguments for the list'.format(args['schema']))
            return {'schema': args['schema'], 'tables': tables}
        cur.execute("""SELECT n.nspname AS schema, count(c.oid) AS tables FROM pg_namespace n
            LEFT JOIN pg_class c ON c.relnamespace = n.oid AND c.relkind = ANY(%s)
            WHERE n.nspname = 'public' OR n.nspname IN (SELECT name FROM public.versionhandling) GROUP BY n.nspname ORDER BY n.nspname;""",
                    (list(RELATION_KINDS),))
        out = {'schemas': [{'schema': r['schema'], 'tables': r['tables']} for r in cur.fetchall()], 'loaded_version': version or None,
               'tables': {schema: schemaTables(cur, schema) for schema in ('public', version) if schema}}
    return out


@tool('template_components', 'Components of a customer or energy plant template (IDA .idm): component, type and variables.',
      {'feature': {'type': 'string', 'enum': ['customer', 'energy_plant']}, 'template': {'type': 'string', 'description': 'template name <number>_<name>'}},
      ['feature', 'template'])
def templateComponentsTool(ctx, args):
    from ..utility_functions.network_pumps import templatePath
    from ..utility_functions.template_graph import templateComponents
    if args['feature'] not in ('customer', 'energy_plant') or not re.match(r'^[\w\- .]+$', args['template']):
        raise ToolError('feature must be customer or energy_plant and template a template name')
    path = templatePath(ctx.config(), args['feature'], args['template'])
    if not os.path.exists(path):
        raise ToolError('template file not found: {}'.format(path))
    return {'template': args['template'], 'components': [{'component': c, 'type': t, 'variables': v[:60]} for c, (t, v) in sorted(templateComponents(path).items())]}


# ---------------- checks, guidance, figures ----------------
@tool('run_checks', 'Model checks of a version: findings {rule, severity, feature, values with threshold and source, text} for the QGIS '
      'model, the IDA templates, the results and the data the cost optimization needs (scope cost_optimization: mapping expressions, '
      'costs, pairs, required loads, climate file, pump and energy-use lists). Thresholds can be given (else the documented defaults).',
      dict(VERSION, scope={'type': 'string', 'enum': ['all', 'qgis', 'templates', 'results', 'cost_optimization']},
           thresholds={'type': 'object', 'description': 'delta_t_heating_k, delta_t_cooling_k, substation_dp_min_bar, v_max_m_s, dp_spec_max_pa_m'}))
def runChecksTool(ctx, args):
    from ..utility_functions.model_checks import DEFAULTS, runChecks
    config = ctx.config(args.get('version'))
    thresholds = args.get('thresholds') or {}
    unknown = [k for k in thresholds if k not in DEFAULTS]
    if unknown:
        raise ToolError('unknown thresholds {}; known: {}'.format(', '.join(unknown), ', '.join(DEFAULTS)))
    with ctx.cursor(config) as cur:
        result = runChecks(cur, config, args.get('scope') or 'all', thresholds, ctx.plugin.plugin_dir)
    result['job_running'] = ctx.jobRunning()
    return result


@tool('workflow_state', 'Workflow steps of a version in order, each done, missing or stale with the reason, its wiki pages and check rules.', VERSION)
def workflowStateTool(ctx, args):
    from .guidance import workflowState
    config = ctx.config(args.get('version'))
    with ctx.cursor(config) as cur:
        return workflowState(cur, config)


@tool('search_help', 'Search the IDA Districts wiki (XWiki space IDA_Districts): titles, page names, URLs.',
      {'query': {'type': 'string'}, 'limit': {'type': 'integer'}}, ['query'])
def searchHelpTool(ctx, args):
    from .guidance import searchHelp
    return searchHelp(args['query'], int(args.get('limit') or 10))


@tool('read_help_page', 'Read a page of the IDA Districts wiki: title, URL and content (xwiki/2.1).',
      {'page': {'type': 'string', 'description': 'full page name, e.g. IDA_Districts.Districts_GS.Districts_Modeler_GS.Sizing_network.WebHome'}}, ['page'])
def readHelpPageTool(ctx, args):
    from .guidance import readHelpPage
    return readHelpPage(args['page'])


def kpisOf(ctx, version, scenario):
    from ..utility_functions.files import loadModellingSettings
    from ..utility_functions.version_kpis import pricesDir, versionKpis
    config = ctx.config(version)
    try:
        settings = loadModellingSettings(ctx.plugin.plugin_dir, config) or {}
    except Exception:
        settings = {}
    with ctx.cursor(config) as cur:
        return versionKpis(cur, config, scenario, settings, pricesDir(config))


SCENARIO = {'scenario_id': {'type': 'integer', 'description': 'economic scenario id (default: the active scenario of the project)'}}


@tool('version_kpis', 'Key figures of a version, the same as in the network report: heat delivered, peak load, length, linear heat '
      'density, losses, pump energy, energy and costs per plant and carrier, NPV, NPV per MWh delivered, results basis.', dict(VERSION, **SCENARIO))
def versionKpisTool(ctx, args):
    out = kpisOf(ctx, args.get('version'), args.get('scenario_id'))
    out['job_running'] = ctx.jobRunning()
    return out


@tool('compare_versions', 'Key figures of two versions and their differences (b - a), with a note when the results bases differ.',
      dict({'a': {'type': 'string'}, 'b': {'type': 'string'}}, **SCENARIO), ['a', 'b'])
def compareVersionsTool(ctx, args):
    from ..utility_functions.version_kpis import compareVersions
    return compareVersions(kpisOf(ctx, args['a'], args.get('scenario_id')), kpisOf(ctx, args['b'], args.get('scenario_id')))


@tool('compare_version_chain', 'A version compared with its ancestors back to ancestor (default: its parent version), lines by geometry (ids '
      'change when the topology is rebuilt): per version the network length, the trench, customers and plants added and removed, the '
      'connected load added, the results basis, the heat delivered and the NPV with the scenario and the loaded version\'s NPV inputs, each '
      'version as its own network. Takes several seconds per version.',
      dict(VERSION, ancestor={'type': 'string', 'description': 'oldest version of the comparison (default: the parent version)'}, **SCENARIO))
def compareVersionChainTool(ctx, args):
    from ..utility_functions import version_comparison as vc
    from ..version_comparison_dialog import npvInputs
    config = ctx.config(args.get('version'))
    with ctx.cursor(config) as cur:
        return vc.chainComparison(cur, config, ctx.plugin.plugin_dir, args.get('ancestor'), args.get('scenario_id'), npvInputs)
