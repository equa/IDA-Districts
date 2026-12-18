# coding=utf-8
"""Version comparison (OpenSpec change version-comparison): the ancestor chain, line pieces after a topology rebuild,
point matching, removed and changed elements, result differences and the parent diameters of the pipe diameter style,
on three hand-made generations in an own PostGIS database of the test server (no plugin project needed).

    python -m pytest test/test_version_comparison.py -v
"""
import datetime
import os
import time

import psycopg2
import psycopg2.extras
import pytest

from districts.utility_functions import version_comparison as vc

SRID = 2056
# g0: the mother; g1: topology rebuilt (new ids), lines re-segmented, a branch, a customer moved by 0.5 m, a new
# customer, a line and a customer removed; g2: the line removed in g1 back, a cooling line beside a heating line, a
# 1.5 m line along an old one
G0_LINES = [(1, 1, 1, [(0, 0), (100, 0)]), (2, 1, 1, [(100, 0), (200, 0)]), (3, 1, 1, [(200, 0), (200, -50)]),
            (4, 1, 1, [(0, 50), (30, 50)])]
G1_LINES = [(10, 1, 2, [(0, 0), (140, 0)]), (11, 1, 1, [(140, 0), (240, 0)]), (12, 1, 1, [(100, 0), (100, 120)])]
G2_LINES = G1_LINES + [(20, 1, 1, [(0, 50), (30, 50)]), (21, 2, 1, [(0, 0.3), (100, 0.3)]), (22, 1, 1, [(10, 0), (11.5, 0)])]
G0_CUSTOMERS = [(1, 1, (50, 10), 10000.0), (2, 1, (180, 10), 5000.0)]
G1_CUSTOMERS = [(7, 2, (50.5, 10), 10000.0), (8, 1, (100, 130), 20000.0)]
G2_CUSTOMERS = G1_CUSTOMERS
PLANTS = [(1, 1, (0, -5))]


def _connect(dbname):
    return psycopg2.connect(host=os.environ.get('DISTRICTS_TEST_DB_HOST', 'localhost'), port=os.environ.get('DISTRICTS_TEST_DB_PORT', '5432'),
                            user=os.environ['DISTRICTS_TEST_DB_USER'], password=os.environ['DISTRICTS_TEST_DB_PASSWORD'], dbname=dbname)


def _line(points):
    return 'SRID={};LINESTRING Z ({})'.format(SRID, ', '.join('{} {} 0'.format(x, y) for x, y in points))


def _point(p):
    return 'SRID={};POINT Z ({} {} 0)'.format(SRID, p[0], p[1])


def _version(cur, name, lines, customers, plants):
    cur.execute("""CREATE SCHEMA "{v}";
    CREATE TABLE "{v}".lines (id serial PRIMARY KEY, geom geometry(LineStringZ,{s}), network integer DEFAULT 1, pipe_bundle_type_id integer);
    CREATE TABLE "{v}".customers (id serial PRIMARY KEY, geom geometry(PointZ,{s}), template integer, network integer[], submodel integer, load_w numeric);
    CREATE TABLE "{v}".energy_plants (id serial PRIMARY KEY, geom geometry(PointZ,{s}), template integer, network integer[], submodel integer);
    CREATE INDEX ON "{v}".lines USING gist (geom);""".format(v=name, s=SRID))
    for lid, net, bundle, pts in lines:
        cur.execute('INSERT INTO "{}".lines (id, geom, network, pipe_bundle_type_id) VALUES (%s, ST_GeomFromEWKT(%s), %s, %s);'.format(name),
                    (lid, _line(pts), net, bundle))
    for cid, template, p, load in customers:
        cur.execute('INSERT INTO "{}".customers (id, geom, template, load_w) VALUES (%s, ST_GeomFromEWKT(%s), %s, %s);'.format(name),
                    (cid, _point(p), template, load))
    for pid, template, p in plants:
        cur.execute('INSERT INTO "{}".energy_plants (id, geom, template) VALUES (%s, ST_GeomFromEWKT(%s), %s);'.format(name), (pid, _point(p), template))


def _results(cur, schema, table, column, values_by_fid, steps):
    cur.execute('CREATE TABLE "{}"."{}" (id serial PRIMARY KEY, fid integer, time timestamp, geom geometry(PointZ,{}), "{}" numeric);'.format(
        schema, table, SRID, column))
    t0 = datetime.datetime(2025, 1, 1)
    for fid, values in values_by_fid.items():
        for k in range(steps):
            cur.execute('INSERT INTO "{}"."{}" (fid, time, "{}") VALUES (%s, %s, %s);'.format(schema, table, column),
                        (fid, t0 + datetime.timedelta(hours=k), values[k % len(values)]))


@pytest.fixture(scope='module')
def cur():
    if not os.environ.get('DISTRICTS_TEST_DB_USER') or os.environ.get('DISTRICTS_TEST_DB_PASSWORD') is None:
        pytest.skip('DISTRICTS_TEST_DB_USER / DISTRICTS_TEST_DB_PASSWORD not set')
    name = 'autotest_vc_' + time.strftime('%m%d%H%M%S')
    admin = _connect('postgres')
    admin.autocommit = True
    admin.cursor().execute('CREATE DATABASE "{}";'.format(name))
    conn = _connect(name)
    conn.autocommit = True
    c = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        c.execute('CREATE EXTENSION IF NOT EXISTS postgis;')
        c.execute("""CREATE TABLE public.versionhandling (id serial PRIMARY KEY, name text, id_base integer, description text);
        INSERT INTO public.versionhandling (id, name, id_base) VALUES (1, 'g0', 0), (2, 'g1', 1), (3, 'g2', 2), (4, 'lost', 0), (5, 'orphan', 4);
        CREATE TABLE public.pipes (id integer PRIMARY KEY, innerpipediameter numeric);
        CREATE TABLE public.bundle_pipes (pipe_bundle_type_id integer, pipe_id integer, sequence integer);
        INSERT INTO public.pipes VALUES (1, 0.05), (2, 0.08);
        INSERT INTO public.bundle_pipes VALUES (1, 1, 1), (2, 2, 1);""")
        _version(c, 'g0', G0_LINES, G0_CUSTOMERS, PLANTS)
        _version(c, 'g1', G1_LINES, G1_CUSTOMERS, PLANTS)
        _version(c, 'g2', G2_LINES, G2_CUSTOMERS, PLANTS)
        _version(c, 'orphan', [], [], [])
        # the mother with a rebuilt topology: the same lines and pipes under new ids
        _version(c, 'rebuilt', [(lid + 100, net, b, pts) for lid, net, b, pts in G0_LINES], [], [])
        # supply temperature at the customers: c7 (g2) 62 °C minimum, its partner c1 (g0... g1 in the pair) 65 °C
        _results(c, 'g2', 'customer_s_t$1_1_1_1', '$t', {7: [70.0, 62.0], 8: [60.0]}, 24)
        _results(c, 'g1', 'customer_s_t$1_1_1_1', '$t', {7: [70.0, 65.0], 8: [61.0]}, 24)
        _results(c, 'g2', 'customer_s_p$1_1_1_1', '$p', {7: [1.0]}, 24)
        _results(c, 'g1', 'customer_s_p$1_1_1_1', '$p', {7: [1.0]}, 48)
        _results(c, 'g2', 'line_s_qamb', '$qamb', {10: [100.0]}, 24)
        yield c
    finally:
        conn.close()
        admin.cursor().execute('DROP DATABASE IF EXISTS "{}" WITH (FORCE);'.format(name))
        admin.close()


def _length(pieces, generation):
    return round(sum(p['length'] for p in pieces if p['generation'] == generation), 3)


@pytest.mark.e2e
def test_chain_and_missing_schema(cur):
    assert vc.ancestorChain(cur, 'g2') == ['g1', 'g0']
    assert vc.generations(cur, 'g2', 'g0') == ['g0', 'g1', 'g2']
    assert vc.generations(cur, 'g2', 'g1') == ['g1', 'g2']
    # the mother's schema does not exist: no ancestor
    assert vc.ancestorChain(cur, 'orphan') == []
    assert vc.ancestorChain(cur, 'g0') == []
    with pytest.raises(ValueError):
        vc.generations(cur, 'g1', 'g2')


def test_stage_labels():
    starts = vc.stageStarts([{'version': 'g0', 'start': 0}, {'version': 'g1', 'start': 2030}, {'version': 'x', 'start': 1}], ['g0', 'g1'])
    assert starts == {'g0': 0, 'g1': 2030}
    assert vc.generationLabel(1, 'g1', starts) == 'g1 (2030)'
    assert vc.generationLabel(2, 'g2', starts) == 'g2 g2'


@pytest.mark.e2e
def test_extension_after_a_rebuild(cur):
    pieces = vc.linePieces(cur, ['g0', 'g1'])
    # the mother's 200 m keep g0 although every id changed; the branch (120 m) and the 40 m beyond the old end are new
    assert _length(pieces, 0) == pytest.approx(200, abs=0.01)
    assert _length(pieces, 1) == pytest.approx(160, abs=0.01)
    assert _length(pieces, 0) + _length(pieces, 1) == pytest.approx(360, abs=0.01)
    # the re-segmented line 11 (140..240): 60 m old, 40 m new
    line11 = sorted((round(p['length'], 2), p['generation']) for p in pieces if p['lid'] == 11)
    assert line11 == [(40.0, 1), (60.0, 0)]


@pytest.mark.e2e
def test_removed_and_added_again_and_cooling_beside_heating(cur):
    pieces = vc.linePieces(cur, ['g0', 'g1', 'g2'])
    by_line = {}
    for p in pieces:
        by_line.setdefault(p['lid'], set()).add(p['generation'])
    # line 20 lies where line 4 of g0 was, but g1 did not have it: new in g2
    assert by_line[20] == {2}
    # the cooling line (network 2) 0.3 m beside the heating line is not matched to it
    assert by_line[21] == {2}
    assert by_line[12] == {1}
    # a line shorter than 4 tol along an old one is old
    assert by_line[22] == {0}


@pytest.mark.e2e
def test_points_and_removed_elements(cur):
    result = vc.compare(cur, ['g0', 'g1'])
    customers = {p['id']: p['generation'] for p in result['points'] if p['kind'] == 'customers'}
    # c7 lies 0.5 m from c1 (another id): matched; c8 is new
    assert customers == {7: 0, 8: 1}
    assert {p['id']: p['generation'] for p in result['points'] if p['kind'] == 'energy_plants'} == {1: 0}
    removed = {(r['kind'], r['id']) for r in result['removed']}
    assert ('customers', 2) in removed and ('lines', 3) in removed and ('lines', 4) in removed
    line3 = sum(r['length'] for r in result['removed'] if r['kind'] == 'lines' and r['id'] == 3)
    assert line3 == pytest.approx(50, abs=0.01)
    assert all(r['generation'] == 1 for r in result['removed'])
    row = result['summary'][1]
    assert row['trench_added_m'] == pytest.approx(160, abs=0.1)
    assert row['trench_removed_m'] == pytest.approx(80, abs=0.1)
    assert (row['customers_added'], row['customers_removed'], row['plants_added']) == (1, 1, 0)
    assert row['load_added_kw'] == 20.0
    assert result['network_length'] == [280.0, 360.0]


@pytest.mark.e2e
def test_changed_elements(cur):
    changed = {(c['kind'], c['id']): c for c in vc.changes(cur, 'g1', 'g0')}
    # line 10 (DN80 inner 80 mm) on line 1 of g0 (50 mm)
    assert changed[('lines', 10)]['partner'] == 1 and changed[('lines', 10)]['delta_d_mm'] == 30.0
    assert ('lines', 11) not in changed and ('lines', 12) not in changed
    assert changed[('customers', 7)]['what'] == 'template'
    assert ('customers', 8) not in changed


@pytest.mark.e2e
def test_result_differences(cur):
    config = {'pathProjects': os.path.join(os.path.dirname(__file__), 'no_projects'), 'projectName': 'none'}
    assert set(vc.sharedQuantities(cur, 'g2', 'g1')) == {'customer_s_t$1_1_1_1', 'customer_s_p$1_1_1_1'}
    out = vc.resultDifference(cur, config, 'g2', 'g1', 'customer_s_t$1_1_1_1')
    assert out['statistic'] == 'min'
    items = {i['id']: i for i in out['items']}
    assert items[7]['delta'] == pytest.approx(-3.0)
    assert items[8]['delta'] == pytest.approx(-1.0)
    # the heat loss is only in g2
    assert 'reason' in vc.resultDifference(cur, config, 'g2', 'g1', 'line_s_qamb')
    # different simulated periods
    reason = vc.resultDifference(cur, config, 'g2', 'g1', 'customer_s_p$1_1_1_1')['reason']
    assert reason.startswith('different simulated periods')


def test_comparable_rules():
    a = {'steps': 24, 'days': 1.0}
    assert vc.comparable(a, dict(a)) is None
    assert vc.comparable(a, dict(a), [10, 100], [10, 100]) is None
    assert vc.comparable(a, dict(a), [10, 100], [10, 101]) == 'different representative periods'
    assert vc.comparable(a, {'steps': 0, 'days': 0}) == 'no results'


@pytest.mark.e2e
def test_parent_diameters_by_geometry(cur):
    # the pipe diameter style's parent comparison: the partners of g1's lines in g0, not by id
    cur.execute(vc.parentDiameterSql('g1', 'g0'), (1,))
    assert {r['id']: float(r['d']) for r in cur.fetchall()} == {10: 0.05, 11: 0.05}


@pytest.mark.e2e
def test_large_network_within_the_time_budget(cur):
    """a 30 x 30 grid of 50 m lines (1860 lines); the child splits every line in two and adds 30 branches of 20 m"""
    cur.execute("""DROP SCHEMA IF EXISTS big0 CASCADE; DROP SCHEMA IF EXISTS big1 CASCADE;
    INSERT INTO public.versionhandling (id, name, id_base) VALUES (10, 'big0', 0), (11, 'big1', 10);""")
    _version(cur, 'big0', [], [], [])
    _version(cur, 'big1', [], [], [])
    cur.execute("""INSERT INTO big0.lines (geom, network, pipe_bundle_type_id)
        SELECT ST_SetSRID(ST_MakeLine(ST_MakePoint(i * 50, j * 50, 0), ST_MakePoint((i + 1) * 50, j * 50, 0)), {s}), 1, 1
            FROM generate_series(0, 29) i, generate_series(0, 30) j
        UNION ALL
        SELECT ST_SetSRID(ST_MakeLine(ST_MakePoint(i * 50, j * 50, 0), ST_MakePoint(i * 50, (j + 1) * 50, 0)), {s}), 1, 1
            FROM generate_series(0, 30) i, generate_series(0, 29) j;
    INSERT INTO big1.lines (geom, network, pipe_bundle_type_id)
        SELECT ST_LineSubstring(geom, a, a + 0.5), 1, 1 FROM big0.lines, (VALUES (0.0), (0.5)) h(a)
        UNION ALL
        SELECT ST_SetSRID(ST_MakeLine(ST_MakePoint(i * 50 + 25, 0, 0), ST_MakePoint(i * 50 + 25, -20, 0)), {s}), 1, 1 FROM generate_series(0, 29) i;
    ANALYZE big0.lines; ANALYZE big1.lines;""".format(s=SRID))
    started = time.monotonic()
    result = vc.compare(cur, ['big0', 'big1'])
    elapsed = time.monotonic() - started
    assert _length(result['pieces'], 1) == pytest.approx(30 * 20, abs=0.1)
    assert _length(result['pieces'], 0) == pytest.approx(1860 * 50, abs=1.0)
    assert result['summary'][1]['trench_removed_m'] == pytest.approx(0, abs=0.1)
    assert elapsed < 60, '{:.1f} s'.format(elapsed)


@pytest.mark.e2e
def test_parallel_lines_take_the_closest_partner(cur):
    # two lines 0.3 m apart in one network (both within the tolerance of each other) with different pipes
    lines = [(1, 1, 1, [(0, 0), (100, 0)]), (2, 1, 2, [(0, 0.3), (100, 0.3)])]
    cur.execute('DROP SCHEMA IF EXISTS par0 CASCADE; DROP SCHEMA IF EXISTS par1 CASCADE;')
    _version(cur, 'par0', lines, [], [])
    _version(cur, 'par1', [(lid + 10, net, b, pts) for lid, net, b, pts in lines], [], [])
    cur.execute(vc.parentDiameterSql('par1', 'par0'), (1,))
    assert {r['id']: float(r['d']) for r in cur.fetchall()} == {11: 0.05, 12: 0.08}


@pytest.mark.e2e
def test_rebuilt_child_has_no_diameter_difference(cur):
    cur.execute(vc.parentDiameterSql('rebuilt', 'g0'), (1,))
    parent = {r['id']: float(r['d']) for r in cur.fetchall()}
    assert set(parent) == {101, 102, 103, 104}
    assert all(d == 0.05 for d in parent.values())


def test_identifiers_are_checked():
    with pytest.raises(ValueError):
        vc.partnerSql('g1"; DROP SCHEMA public; --', 'g0')


def test_delta_classes():
    assert [vc.deltaClass(d, 3.0) for d in (-3.0, -1.0, 0.2, 1.4, 3.0, None)] == [-3, -1, 0, 1, 3, None]
    assert vc.deltaClass(5.0, 0) == 0
    assert vc.deltaClassKey(None, 3.0) == 'new'
    assert vc.deltaClassLabel(0, 3.0) == 'Δ ≈ 0'
    assert vc.deltaClassLabel(3, 3.0, 'Δd_i', 'mm') == 'Δd_i +2.5 … +3 mm'


def test_npv_reasons():
    assert vc._npvReason({'missing': ['line_s_temp']}) == 'not simulated'
    assert vc._npvReason({'short': 3.0}) == 'results too short'
    assert vc._npvReason({'error': 'no economic scenario'}) == 'no economic scenario'


# ---------------------------------------------------------------- the dialog on a plugin project
CHILD = 'base1_c'


def _relations(plugin):
    plugin.cur.execute("SELECT count(*) AS n FROM pg_class WHERE relkind IN ('r', 'v', 'm', 'S', 'i', 'p');")
    return plugin.cur.fetchone()['n']


def _value_table(plugin, version, values):
    """a line result table of one value per line and hour (both versions get the same hours)"""
    plugin.cur.execute('DROP TABLE IF EXISTS "{0}"."line_s_vc$1"; CREATE TABLE "{0}"."line_s_vc$1" (id serial, fid integer, time timestamp, '
                       'geom geometry, "$vc" numeric);'.format(version))
    for fid, value in values.items():
        plugin.cur.execute('INSERT INTO "{}"."line_s_vc$1" (fid, time, "$vc") SELECT %s, timestamp \'2026-01-01\' + h * interval \'1 hour\', %s '
                           'FROM generate_series(0, 23) h;'.format(version), (fid, value))


def _load(plugin, version):
    from districts.ida_ph import getVersionData, importData, loadVersion
    from districts.utility_functions.utility import write_plugin_settings
    from .conftest import wait
    # a version made by createChildVersion is not in the version tree yet (as the AI job "run on a copy")
    importData(plugin.model, getVersionData(plugin.cur))
    plugin.config['versionName'] = version
    write_plugin_settings(plugin.config)
    loadVersion(main=plugin)
    wait(3000)


@pytest.fixture(scope='class')
def comp(request, districts_plugin, errors):
    from types import SimpleNamespace
    from districts.version_comparison_dialog import removeComparisonLayers
    from .test_workflow import delete_project, project_name_for
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('comparison'), dlg=None)
    yield state
    if state.dlg is not None:
        state.dlg.close()
    removeComparisonLayers()
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


@pytest.mark.e2e
@pytest.mark.incremental
class TestComparisonDialog:
    def test_create_project_and_child(self, comp, errors):
        from districts.ida_ph import addBaseVersion
        from districts.ida_ph_dialog import IDA_Districts_NameDialog
        from districts.utility_functions.hydraulic_balancing import createChildVersion
        from districts.utility_functions.translations import tr
        from .conftest import wait
        from .test_network_cost_data import synthetic_results
        from .test_workflow import DB_DEFAULTS, create_project
        plugin = comp.plugin
        create_project(plugin, errors, comp.project_name, DB_DEFAULTS)
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        from districts.utility_functions.files import loadProjectConfig
        srid = loadProjectConfig(plugin.config)['srid']
        # the mother: two lines of 100 m
        plugin.cur.execute("""DELETE FROM base1.lines; INSERT INTO base1.lines (id, geom, pipe_bundle_type_id) VALUES
            (1, ST_SetSRID(ST_MakeLine(ST_MakePoint(0, 0, 400), ST_MakePoint(100, 0, 400)), {s}), 1),
            (2, ST_SetSRID(ST_MakeLine(ST_MakePoint(100, 0, 400), ST_MakePoint(200, 0, 400)), {s}), 1);
            SELECT setval(pg_get_serial_sequence('base1.lines', 'id'), 2);""".format(s=srid))
        createChildVersion(plugin.cur, plugin.config, plugin.plugin_dir, CHILD, 'extension')
        # the child: a 50 m branch from the end of line 1 and a customer at its end
        plugin.cur.execute('SELECT ST_EndPoint(geom) AS p, network FROM "{}".lines ORDER BY id LIMIT 1;'.format(CHILD))
        row = plugin.cur.fetchone()
        plugin.cur.execute('INSERT INTO "{0}".lines (geom, network) VALUES (ST_MakeLine(%s::geometry, ST_Translate(%s::geometry, 0, 50)), %s) RETURNING id;'
                           'INSERT INTO "{0}".customers (geom) VALUES (ST_Translate(%s::geometry, 0, 50));'.format(CHILD),
                           (row['p'], row['p'], row['network'], row['p']))
        _value_table(plugin, 'base1', {1: 10.0, 2: 10.0})
        _load(plugin, CHILD)
        assert plugin.config['versionName'] == CHILD
        # results only in the child: the mother is "not simulated"
        synthetic_results(plugin, 8760)
        plugin.cur.execute('SELECT id FROM "{}".lines ORDER BY id;'.format(CHILD))
        _value_table(plugin, CHILD, {r['id']: 12.0 for r in plugin.cur.fetchall()[:2]})
        errors.check()

    def test_dialog_offers_the_parent(self, comp):
        plugin = comp.plugin
        plugin.showCompareVersions()
        comp.dlg = plugin.dlg_compareVersions
        assert comp.dlg.combo_ancestor.currentData() == 'base1'
        assert comp.dlg.btn_run.isEnabled() and not comp.dlg.btn_report.isEnabled()

    def test_run_shows_the_extension_and_writes_nothing(self, comp):
        from districts.version_comparison_dialog import LAYER_PROPERTY
        from qgis.core import QgsProject
        from .conftest import wait_until
        plugin, dlg = comp.plugin, comp.dlg
        before = _relations(plugin)
        assert dlg.run()
        wait_until(lambda: dlg.result is not None or 'Error' in dlg.label_state.text(), 300, lambda: dlg.label_state.text())
        assert dlg.result is not None, dlg.label_state.text()
        layers = {l.customProperty(LAYER_PROPERTY): l for l in QgsProject.instance().mapLayers().values() if l.customProperty(LAYER_PROPERTY)}
        new_length = sum(f['length'] for f in layers['extension'].getFeatures() if f['generation'] == 1)
        assert new_length == pytest.approx(50, abs=0.01)
        assert [f['generation'] for f in layers['customers'].getFeatures() if f['generation'] > 0] == [1]
        rows = dlg.result['table']
        assert [r['version'] for r in rows] == ['base1', CHILD]
        assert rows[1]['trench_added_m'] == pytest.approx(50, abs=0.1) and rows[1]['customers_added'] == 1
        assert dlg.table.rowCount() == 2
        assert _relations(plugin) == before
        comp.extension_id = layers['extension'].id()

    def test_npv_as_version_npv_and_mother_not_simulated(self, comp):
        from districts.cost_optimization import versionNpvRow
        from districts.version_comparison_dialog import npvInputs
        from districts.version_npv_dialog import VersionNpvDialog
        plugin, rows = comp.plugin, comp.dlg.result['table']
        assert rows[0]['npv'] is None and rows[0]['npv_reason'] == 'not simulated'
        parms, settings, prices, required, _ = npvInputs(plugin.cur, plugin.config, plugin.plugin_dir, 'base1')
        npv_dlg = VersionNpvDialog(plugin)
        try:
            shown = npv_dlg.parameters()
        finally:
            npv_dlg.close()
        for key in ('scenario', 'submodel', 'price_kh', 'tolerance', 'price_kwh', 'unmet_tolerance', 'mode_deadband_pct'):
            assert parms[key] == shown[key], key
        direct = versionNpvRow(plugin.cur, plugin.config, parms, settings, prices, required)
        assert rows[1]['npv'] == direct.get('npv')

    def test_second_run_leaves_one_group(self, comp):
        from districts.version_comparison_dialog import GROUP_PROPERTY
        from qgis.core import QgsProject
        from .conftest import wait_until
        dlg = comp.dlg
        dlg.result = None
        assert dlg.run()
        wait_until(lambda: dlg.result is not None or 'Error' in dlg.label_state.text(), 300, lambda: dlg.label_state.text())
        groups = [g for g in QgsProject.instance().layerTreeRoot().findGroups(True) if g.customProperty(GROUP_PROPERTY)]
        assert len(groups) == 1
        comp.extension_id = next(n.layer().id() for n in groups[0].findLayers() if n.layer().customProperty('districts_version_comparison_layer') == 'extension')

    def test_quantity_change_only_redraws_the_results(self, comp):
        from districts.version_comparison_dialog import LAYER_PROPERTY
        from qgis.core import QgsProject
        from .conftest import wait_until
        dlg = comp.dlg
        index = dlg.combo_quantity.findData('line_s_vc$1')
        assert index > 0, [dlg.combo_quantity.itemData(i) for i in range(dlg.combo_quantity.count())]
        dlg.combo_quantity.setCurrentIndex(index)
        assert dlg.combo_statistic.currentData() == 'min'
        assert dlg.runPair()
        wait_until(lambda: dlg.btn_pair.isEnabled(), 120, lambda: dlg.label_pair.text())
        layers = {l.customProperty(LAYER_PROPERTY): l for l in QgsProject.instance().mapLayers().values() if l.customProperty(LAYER_PROPERTY)}
        assert layers['extension'].id() == comp.extension_id
        deltas = {f['id']: (f['delta'], f['cls']) for f in layers['results'].getFeatures()}
        assert sorted(d for d, _ in deltas.values() if d is not None) == [2.0, 2.0]
        assert [c for d, c in deltas.values() if d is None] == ['new']

    def test_report(self, comp):
        from districts.utility_functions.iteration_report import writeReport
        plugin = comp.plugin
        path = writeReport(plugin.cur, plugin.config, 'comparison')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        assert os.path.basename(path).startswith('comparison_') and CHILD in text and 'base1' in text and 'line_s_vc$1' in text

    def test_mcp_tool_equals_the_dialog(self, comp):
        from districts.ai.access import saveAiSettings
        from districts.mcp import tools as mcp_tools
        plugin = comp.plugin
        saveAiSettings(plugin.cur, ['anthropic', 'openai'], [])
        out = mcp_tools.callTool(mcp_tools.ToolContext(plugin), 'compare_version_chain', {})
        assert [g['version'] for g in out['generations']] == ['base1', CHILD]
        for a, b in zip(out['table'], comp.dlg.result['table']):
            for key in ('trench_added_m', 'customers_added', 'npv', 'network_length_m'):
                assert a[key] == b[key], key
