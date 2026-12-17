# coding=utf-8
"""Free database queries of the AI (OpenSpec change ai-sql-query): the switch public.ai_settings.sql_query, the tools
sql_query (one statement, read-only transaction, limits, log) and db_schema.

    python -m pytest test/test_ai_sql.py -v -s   (--keep-projects)
"""
import contextlib
from types import SimpleNamespace

import psycopg2.extras
import pytest

from districts.ai import access
from districts.ida_ph import addBaseVersion
from districts.ida_ph_dialog import IDA_Districts_NameDialog
from districts.mcp import tools as mcp_tools
from districts.utility_functions.db import dbConnect
from districts.utility_functions.translations import tr

from .conftest import wait
from .test_workflow import DB_DEFAULTS, create_project, delete_project, project_name_for

ON = {'allowed': True, 'providers': ['anthropic'], 'disabled_tools': [], 'read_only': True, 'sql_query': True}


# ---------------- without a database ----------------
def test_one_statement_without_semicolon():
    assert mcp_tools.singleStatement('  SELECT 1 ;\n') == 'SELECT 1'
    for sql in ('SELECT 1; DELETE FROM line_types', "SELECT ';'", 'COMMIT; SELECT 1;', 'SELECT 1 -- a; b'):
        with pytest.raises(mcp_tools.ToolError, match='semicolon'):
            mcp_tools.singleStatement(sql)
    for empty in ('', ' ; ', None):
        with pytest.raises(mcp_tools.ToolError, match='empty'):
            mcp_tools.singleStatement(empty)


def test_switch_decides_for_both_tools():
    off = dict(ON, sql_query=False)
    for name in access.SQL_TOOLS:
        assert access.toolAllowed(ON, name) and not access.toolAllowed(off, name)
        assert not access.toolAllowed({k: v for k, v in ON.items() if k != 'sql_query'}, name), 'settings read before the column existed'
        # independent of "Read only", but not of the provider and the switched-off list
        assert access.toolAllowed(dict(ON, read_only=True), name) and access.toolAllowed(dict(ON, read_only=False), name)
        assert not access.toolAllowed(ON, name, 'openai') and not access.toolAllowed(dict(ON, disabled_tools=[name]), name)
        assert mcp_tools.toolKind(name) == 'read'
    assert access.toolAllowed(off, 'run_checks')
    assert access.emptySettings()['sql_query'] is False


def context(settings, client=None):
    ctx = mcp_tools.ToolContext(SimpleNamespace(config={'projectName': 'p', 'versionName': 'v'}, process_running=False), client=client)
    setattr(ctx, 'aiSettings', lambda: dict(settings))
    return ctx


def test_refused_and_not_offered_while_off():
    ctx = context(dict(ON, sql_query=False))
    for name in access.SQL_TOOLS:
        with pytest.raises(mcp_tools.ToolError, match='free database queries are switched off in project p.*tab AI assistant'):
            mcp_tools.callTool(ctx, name, {'sql': 'SELECT 1'})
    names = {t['name'] for t in mcp_tools.allowedTools(ctx)}
    assert not names & set(access.SQL_TOOLS) and 'run_checks' in names
    assert set(access.SQL_TOOLS) <= {t['name'] for t in mcp_tools.allowedTools(context(ON))}


class FakeCursor:
    def __init__(self, columns, rows):
        self.description = [(c,) for c in columns]
        self.rows, self.executed = rows, []

    def execute(self, sql, params=None):
        self.executed.append(sql)

    def fetchall(self):
        return self.rows


def fake_query(monkeypatch, columns, rows, **args):
    """sql_query on a fake cursor: (answer, statements sent, log lines)"""
    cur, logged = FakeCursor(columns, rows), []
    ctx = context(ON, client='claude-code')

    @contextlib.contextmanager
    def cursor(config, readOnly=False, plain=False):
        assert readOnly and plain
        yield cur
    setattr(ctx, 'cursor', cursor)
    monkeypatch.setattr(mcp_tools, 'logQuery', lambda c, config, sql, outcome: logged.append((c.client, sql, outcome)))
    return mcp_tools.callTool(ctx, 'sql_query', dict({'sql': 'SELECT a, b FROM t;'}, **args)), cur.executed, logged


def test_answer_limit_cut_cells_and_log(monkeypatch):
    secret = 'Musterstrasse 1'
    rows = [(k, secret) for k in range(5)]
    out, executed, logged = fake_query(monkeypatch, ['id', 'id'], rows, limit=4)
    assert out['columns'] == ['id', 'id'] and out['rows'] == [[k, secret] for k in range(4)], 'two columns of one name stay two values'
    assert out['row_count'] == 4 and out['cut'] is True and out['cut_columns'] == [] and out['version'] == 'v'
    assert executed[1] == 'DECLARE districts_ai NO SCROLL CURSOR FOR SELECT a, b FROM t' and executed[2].startswith('FETCH 5 ')
    assert logged == [('claude-code', 'SELECT a, b FROM t', '4 rows (more exist)')] and secret not in str(logged)

    long = 'x' * (mcp_tools.SQL_MAX_CELL + 10)
    out, _, _ = fake_query(monkeypatch, ['id', 'geom', 'raw'], [(1, long, memoryview(b'\x01\xff'))])
    assert out['cut'] is False and out['cut_columns'] == ['geom'] and 'ST_AsText' in out['note']
    assert len(out['rows'][0][1]) == mcp_tools.SQL_MAX_CELL + 1 and out['rows'][0][2] == '\\x01ff'
    # the limit has a ceiling
    _, executed, _ = fake_query(monkeypatch, ['id'], [], limit=10 ** 6)
    assert executed[2].startswith('FETCH {} '.format(mcp_tools.MAX_FEATURES + 1))


def test_refused_query_is_logged(monkeypatch):
    logged = []
    ctx = context(ON)
    monkeypatch.setattr(mcp_tools, 'logQuery', lambda c, config, sql, outcome: logged.append((sql, outcome)))
    with pytest.raises(mcp_tools.ToolError, match='semicolon'):
        mcp_tools.callTool(ctx, 'sql_query', {'sql': 'SELECT 1; DELETE FROM line_types'})
    assert logged[0][0] == 'SELECT 1; DELETE FROM line_types' and logged[0][1].startswith('error: a query must not contain a semicolon')


def test_log_line(qgis_app):
    from qgis.core import QgsApplication
    lines = []
    log = QgsApplication.messageLog()
    signal = getattr(log, 'messageReceivedWithFormat', log.messageReceived)

    def received(message, tag, *rest):
        lines.append((tag, message))
    signal.connect(received)
    try:
        mcp_tools.logQuery(context(ON, client='claude-code'), {'projectName': 'p', 'versionName': 'v'}, 'SELECT ' + 'x' * 5000, '3 rows')
    finally:
        signal.disconnect(received)
    tag, message = lines[-1]
    assert tag == 'Districts' and 'claude-code' in message and 'project p' in message and message.endswith('→ 3 rows')
    assert len(message) < mcp_tools.SQL_LOG_CHARS + 200


# ---------------- on a project ----------------
@pytest.fixture(scope='class')
def sql(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('ai_sql'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def query(state, text, **args):
    return mcp_tools.callTool(mcp_tools.ToolContext(state.plugin, client='test'), 'sql_query', dict({'sql': text}, **args))


def count(state, table):
    state.plugin.cur.execute('SELECT count(*) AS n FROM {};'.format(table))
    return state.plugin.cur.fetchone()['n']


@pytest.mark.e2e
@pytest.mark.incremental
class TestFreeQueries:
    def test_old_project_gets_the_column_switched_off(self, sql, errors):
        from districts.upgrade import upgradeProjectDB
        plugin = sql.plugin
        create_project(plugin, errors, sql.project_name, DB_DEFAULTS)
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        access.saveAiSettings(plugin.cur, ['anthropic'], [])
        plugin.cur.execute('ALTER TABLE public.ai_settings DROP COLUMN sql_query;')
        assert access.loadAiSettings(plugin.cur)['sql_query'] is False
        upgradeProjectDB(plugin.cur)
        settings = access.loadAiSettings(plugin.cur)
        assert settings['sql_query'] is False and settings['providers'] == ['anthropic']
        ctx = mcp_tools.ToolContext(plugin)
        with pytest.raises(mcp_tools.ToolError, match='free database queries are switched off'):
            mcp_tools.callTool(ctx, 'sql_query', {'sql': 'SELECT 1'})
        assert not {t['name'] for t in mcp_tools.allowedTools(ctx)} & set(access.SQL_TOOLS)
        assert mcp_tools.callTool(ctx, 'project_state', {})['free_queries'] is False

    def test_switched_on_for_a_second_connection(self, sql):
        plugin = sql.plugin
        assert access.saveSqlQuery(plugin.cur, True)
        conn = dbConnect(dict(plugin.config), False)
        try:
            settings = access.loadAiSettings(conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))
        finally:
            conn.close()
        assert settings['sql_query'] is True and settings['read_only'] is True and settings['changed_by']
        ctx = mcp_tools.ToolContext(plugin)
        assert set(access.SQL_TOOLS) <= {t['name'] for t in mcp_tools.allowedTools(ctx)}
        assert mcp_tools.callTool(ctx, 'project_state', {})['free_queries'] is True
        # "Read only" is on: the tools that start jobs stay refused
        with pytest.raises(mcp_tools.ToolError, match='read only'):
            mcp_tools.checkPermission(ctx, 'build_model')
        from districts.mcp.bridge import Bridge
        with pytest.raises(mcp_tools.ToolError, match='OpenAI'):
            mcp_tools.callTool(Bridge(plugin, state_file='unused.json').clientContext('codex-mcp-client'), 'sql_query', {'sql': 'SELECT 1'})

    def test_query_with_and_without_prefix(self, sql):
        assert sql.plugin.config['versionName'] == 'base1'
        n = count(sql, 'public.line_types')
        out = query(sql, 'SELECT count(*) AS n FROM line_types;')
        assert out == dict(out, columns=['n'], rows=[[n]], row_count=1, cut=False, version='base1')
        assert query(sql, 'SELECT count(*) FROM lines')['rows'] == query(sql, 'SELECT count(*) FROM "base1".lines')['rows']
        assert query(sql, 'SELECT count(*) FROM base1.lines', version='base1')['rows'] == [[count(sql, '"base1".lines')]]
        with pytest.raises(mcp_tools.ToolError, match='does not exist'):
            query(sql, 'SELECT 1', version='no_such_version')

    def test_limit_and_duplicate_columns(self, sql):
        out = query(sql, 'SELECT g AS id, g * 2 AS id FROM generate_series(1, 5000) g ORDER BY g', limit=10)
        assert out['columns'] == ['id', 'id'] and out['rows'][9] == [10, 20] and out['row_count'] == 10 and out['cut'] is True
        out = query(sql, "SELECT repeat('a', 5000) AS t, ST_GeomFromText('POINT(1 2)', 4326) AS geom")
        assert out['cut_columns'] == ['t'] and isinstance(out['rows'][0][1], str)

    def test_nothing_writes(self, sql):
        plugin = sql.plugin
        before = count(sql, 'public.line_types')
        assert before > 0, 'the test needs rows that a write would change'
        plugin.cur.execute('CREATE SEQUENCE IF NOT EXISTS public.ai_sql_test_seq;')
        plugin.cur.execute("SELECT nextval('public.ai_sql_test_seq') AS v;")
        value = plugin.cur.fetchone()['v']
        for text in ('DELETE FROM line_types',
                     "UPDATE line_types SET type_name = 'x'",
                     'WITH d AS (DELETE FROM line_types RETURNING *) SELECT count(*) FROM d',
                     "SELECT nextval('public.ai_sql_test_seq')",
                     'SELECT * FROM line_types FOR UPDATE',
                     'SELECT * INTO public.ai_sql_copy FROM line_types',
                     'CREATE TABLE public.ai_sql_copy (id int)',
                     'DROP TABLE line_types',
                     'COMMIT',
                     "SET default_transaction_read_only = off",
                     "COPY line_types TO STDOUT"):
            with pytest.raises(mcp_tools.ToolError):
                query(sql, text)
        with pytest.raises(mcp_tools.ToolError, match='semicolon'):
            query(sql, 'SELECT 1; DELETE FROM line_types')
        with pytest.raises(mcp_tools.ToolError, match='read-only'):
            query(sql, "SELECT nextval('public.ai_sql_test_seq')")
        assert count(sql, 'public.line_types') == before
        plugin.cur.execute("SELECT to_regclass('public.ai_sql_copy') IS NULL AS gone, last_value FROM public.ai_sql_test_seq;")
        row = plugin.cur.fetchone()
        assert row['gone'] and row['last_value'] == value
        plugin.cur.execute('DROP SEQUENCE public.ai_sql_test_seq;')

    def test_slow_query_is_cancelled(self, sql, monkeypatch):
        import time
        monkeypatch.setattr(mcp_tools, 'SQL_TIMEOUT_MS', 500)
        start = time.time()
        with pytest.raises(mcp_tools.ToolError, match='statement timeout'):
            query(sql, 'SELECT pg_sleep(30)')
        assert time.time() - start < 10

    def test_db_schema(self, sql):
        ctx = mcp_tools.ToolContext(sql.plugin)
        out = mcp_tools.callTool(ctx, 'db_schema', {})
        assert [s['schema'] for s in out['schemas']] == ['base1', 'public'] and all(s['tables'] > 0 for s in out['schemas'])
        assert out['loaded_version'] == 'base1' and set(out['tables']) == {'public', 'base1'}
        assert {'table': 'line_types', 'kind': 'table'}.items() <= next(t for t in out['tables']['public'] if t['table'] == 'line_types').items()
        assert 'lines' in [t['table'] for t in out['tables']['base1']]
        assert mcp_tools.callTool(ctx, 'db_schema', {'schema': 'base1'})['tables'] == out['tables']['base1']

        lines = mcp_tools.callTool(ctx, 'db_schema', {'table': 'lines'})
        assert lines['schema'] == 'base1' and lines['primary_key'].startswith('PRIMARY KEY')
        assert {c['name'] for c in lines['columns']} >= {'id', 'geom'} and all(c['type'] for c in lines['columns'])
        assert lines['geometry'] and lines['geometry'][0]['column'] == 'geom' and lines['geometry'][0]['srid']
        assert mcp_tools.callTool(ctx, 'db_schema', {'table': 'line_types'})['schema'] == 'public'
        assert 'sensors(id)' in mcp_tools.callTool(ctx, 'db_schema', {'table': 'sensor_source'})['foreign_keys'][0]
        with pytest.raises(mcp_tools.ToolError, match='db_schema without table'):
            mcp_tools.callTool(ctx, 'db_schema', {'table': 'no_such_table'})
        with pytest.raises(mcp_tools.ToolError, match='db_schema without arguments'):
            mcp_tools.callTool(ctx, 'db_schema', {'schema': 'no_such_schema'})

    def test_superuser_is_recognised(self, sql):
        cur = sql.plugin.cur
        cur.execute("SELECT current_setting('is_superuser') = 'on' AS su;")
        expected = cur.fetchone()['su']
        assert access.isSuperuser(cur) is expected
