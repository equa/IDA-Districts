# coding=utf-8
"""Pipe potential with the DB (OpenSpec change pipe-potential): the table SQL equals DB_versionTablesDefault.txt; on a
project from the template heating_network the upgrade of an old version, the calculation of the stored results,
missing pressures, a cancelled calculation, a period run as source, the state file and the out-of-date marker, and
the dialog with its layer group, selection and ΔT change.

    python -m pytest test/test_pipe_potential_db.py -v -s   (--keep-projects)
"""
import json
import os
from types import SimpleNamespace

import psycopg2.extras
import pytest
from qgis.PyQt.QtWidgets import QComboBox
from qgis.core import QgsApplication

from districts.utility_functions import pipe_potential_db as ppd
from districts.utility_functions import pipe_potential_layers as ppl

from .conftest import wait_until
from .test_workflow import HEATING, create_project, delete_project, project_name_for

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- without DB
def test_default_sql_contains_the_table_and_the_plant_limit():
    with open(os.path.join(PLUGIN_DIR, 'DB_versionTablesDefault.txt'), encoding='utf-8') as f:
        text = f.read().replace('\r\n', '\n')
    assert ppd.POTENTIAL_TABLE_SQL in text
    plants = text[text.index('CREATE TABLE "$versionName$".energy_plants'):]
    assert 'dp_max_bar numeric' in plants[:plants.index(');')]


def test_out_of_date_reasons():
    limits = ppd.defaultLimits()
    pairs = [{'supply': 1, 'return': 2, 'dt': 30.0}]
    state = {'calculation': ppd.calculationRecord(limits, pairs, [11, 12])}
    assert ppd.outOfDate(state, limits, pairs, [11, 12]) == []
    assert ppd.outOfDate(state, limits, pairs, [11, 13]) == ['results loaded after the calculation']
    changed = dict(limits, v_max={'value': 2.0, 'source': ppd.SOURCE_PROJECT})
    assert ppd.outOfDate(state, changed, pairs, [11, 12]) == ['limits changed']
    # ΔT only redraws
    assert ppd.outOfDate(state, limits, [dict(pairs[0], dt=20.0)], [11, 12]) == []
    assert ppd.outOfDate({'calculation': None}, limits, pairs, []) == ['not calculated']


def test_layer_sql_converts_with_the_pair_delta_t():
    sql = ppl.layerSql('v1', 'kW', {1: 30.0, 3: 5.0})
    assert 'WHEN 1 THEN {!r}'.format(30.0 * 4190 / 1000) in sql and 'WHEN 3 THEN {!r}'.format(5.0 * 4190 / 1000) in sql
    assert 'p.margin * 1.0' in ppl.layerSql('v1', 'kg/s', {1: 30.0})
    with pytest.raises(ValueError):
        ppl.layerSql('v1"; DROP SCHEMA public; --', 'kW', {})


# ---------------------------------------------------------------- e2e
@pytest.fixture(scope='class')
def potential(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('pipe_potential'))
    yield state
    dlg = getattr(districts_plugin, 'dlg_pipePotential', None)
    if dlg is not None:
        dlg.close()
    ppl.removePipePotentialLayers()
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def one(plugin, sql, args=None):
    plugin.cur.execute(sql, args)
    return plugin.cur.fetchone()


def count(plugin, v, where=''):
    return one(plugin, 'SELECT count(*) AS n FROM "{}".pipe_potential {};'.format(v, where))['n']  # nosec B608


def seed_results(plugin, v, pair, hours=24):
    """one day of hourly synthetic line results (mdot, temp, p, qamb) of a tree fed by the first plant: flows are the
    customers' demands summed downstream, pressures fall along the supply and rise along the return by the friction
    loss; a fresh project has no results and the e2e tests start no IDA"""
    import datetime
    from collections import defaultdict, deque

    import numpy as np

    from districts.utility_functions.flow_tracing import getNetworkGraph
    from districts.utility_functions.pipe_potential import specificLoss, waterProperties

    s, r = pair
    graph = getNetworkGraph(plugin.cur, plugin.config)
    pipes = ppd.linePipeData(plugin.cur, v)
    adjacent = defaultdict(list)
    for lid, (a, b) in graph.items():
        adjacent[a].append((lid, b))
        adjacent[b].append((lid, a))
    root = next(node for ends in graph.values() for node in ends if node[0] == 'ep')
    parent: dict = {root: None}
    order, queue = [], deque([root])
    while queue:
        node = queue.popleft()
        order.append(node)
        for lid, other in adjacent[node]:
            if other not in parent:
                parent[other] = (lid, node)
                queue.append(other)
    t = np.arange(hours)
    demand = 0.3 + 0.2 * np.sin(2 * np.pi * t / hours)
    load = {node: demand.copy() if node[0] == 'c' else np.zeros(hours) for node in order}
    for node in reversed(order[1:]):
        load[parent[node][1]] += load[node]
    flow, p_sup, p_ret = {}, {root: np.full(hours, 6.0e5)}, {root: np.full(hours, 2.0e5)}
    for node in order[1:]:
        lid, up = parent[node]
        m = load[node]
        flow[lid] = m if graph[lid][0] == up else -m
        for seq, temp, pressure, sign in ((s, 70.0, p_sup, -1), (r, 40.0, p_ret, 1)):
            pipe = pipes.get((lid, seq))
            if pipe is None:
                drop = np.zeros(hours)
            else:
                rho, mu = waterProperties(np.full(hours, temp))
                drop = specificLoss(m, pipe['d'], pipe['k'], rho, mu) * pipe['length']
            pressure[node] = pressure[up] + sign * drop
    times = [datetime.datetime(2026, 1, 15) + datetime.timedelta(hours=int(h)) for h in t]
    tables = {}
    for seq, sign, temp, pressure in ((s, 1, 70.0, p_sup), (r, -1, 40.0, p_ret)):
        tables['line_s_mdot${}'.format(seq)] = ('$mdot', [(lid, k, 1, float(sign * flow[lid][k])) for lid in flow for k in range(hours)])
        tables['line_s_temp${}'.format(seq)] = ('$temp', [(lid, k, g, temp) for lid in flow for k in range(hours) for g in (1, 2)])
        tables['line_s_p${}'.format(seq)] = ('$p', [(lid, k, g + 1, float(pressure[end][k])) for lid in flow
                                                    for g, end in enumerate(graph[lid]) for k in range(hours)])
    tables['line_s_qamb'] = ('$qamb', [(lid, k, 1, 0.0) for lid in flow for k in range(hours)])
    for table, (column, rows) in tables.items():
        plugin.cur.execute('DROP TABLE IF EXISTS "{0}"."{1}"; CREATE TABLE "{0}"."{1}" (fid integer, time timestamp, segment integer, "{2}" double precision);'.format(v, table, column))
        psycopg2.extras.execute_values(plugin.cur, 'INSERT INTO "{}"."{}" VALUES %s;'.format(v, table),  # nosec B608
                                       [(lid, times[k], g, value) for lid, k, g, value in rows])


@pytest.mark.e2e
@pytest.mark.incremental
class TestPipePotential:
    def test_create(self, potential, errors):
        create_project(potential.plugin, errors, potential.project_name, HEATING)
        potential.version = potential.plugin.config['versionName']
        potential.pairs = ppd.defaultPairs(potential.plugin.cur, potential.plugin.config)
        assert potential.pairs
        seed_results(potential.plugin, potential.version, (potential.pairs[0]['supply'], potential.pairs[0]['return']))

    def test_old_version_is_upgraded(self, potential):
        plugin, v = potential.plugin, potential.version
        lines = one(plugin, 'SELECT count(*) AS n FROM "{}".lines;'.format(v))['n']  # nosec B608
        plugin.cur.execute('DROP TABLE "{0}".pipe_potential; ALTER TABLE "{0}".energy_plants DROP COLUMN dp_max_bar;'.format(v))
        ppd.ensurePipePotential(plugin.cur, v)
        assert count(plugin, v) == 0
        assert one(plugin, 'SELECT count(*) AS n FROM "{}".energy_plants WHERE dp_max_bar IS NOT NULL;'.format(v))['n'] == 0  # nosec B608
        assert one(plugin, 'SELECT count(*) AS n FROM "{}".lines;'.format(v))['n'] == lines  # nosec B608

    def test_calculation_of_the_stored_results(self, potential):
        plugin, v = potential.plugin, potential.version
        summary = ppd.runCalculation(plugin.cur, plugin.config, ppd.defaultLimits(), potential.pairs)
        assert summary['rows'] > 0 and not summary['skipped']
        results = ppd.readResults(plugin.cur, v)
        assert results and all({'a', 'b1', 'b2', 'b3'} <= set(levels) for levels in results.values())
        assert any(levels['a']['mdot_kg_s'] is not None for levels in results.values())
        # no plant limit in the template
        assert all(levels['b3']['reason'] == 'no plant limit' for levels in results.values())
        potential.rows = summary['rows']

    def test_plant_limit_gives_b3(self, potential):
        plugin, v = potential.plugin, potential.version
        if 'p_lines' in (ppd.loadInputs(plugin.cur, plugin.config, (potential.pairs[0]['supply'], potential.pairs[0]['return'])) or {}).get('missing', []):
            pytest.skip('the template has no line pressures')
        plugin.cur.execute('UPDATE "{}".energy_plants SET dp_max_bar = 20;'.format(v))  # nosec B608
        ppd.runCalculation(plugin.cur, plugin.config, ppd.defaultLimits(), potential.pairs)
        assert count(plugin, v, "WHERE level = 'b3' AND mdot_kg_s IS NOT NULL") > 0

    def test_missing_pressures(self, potential):
        plugin, v = potential.plugin, potential.version
        pair = (potential.pairs[0]['supply'], potential.pairs[0]['return'])
        tables = [t for seq in pair for t in ('line_s_p${}'.format(seq),) if ppd.tableExists(plugin.cur, v, t)]
        for t in tables:
            plugin.cur.execute('ALTER TABLE "{0}"."{1}" RENAME TO "{1}_hidden";'.format(v, t))
        try:
            data = ppd.loadInputs(plugin.cur, plugin.config, pair)
            assert 'p_lines' in data['missing'] and data['pressure'] is None
            ppd.runCalculation(plugin.cur, plugin.config, ppd.defaultLimits(), potential.pairs[:1])
            assert count(plugin, v, "WHERE level = 'b2' AND reason = 'outputs missing: p_lines'") > 0
        finally:
            for t in tables:
                plugin.cur.execute('ALTER TABLE "{0}"."{1}_hidden" RENAME TO "{1}";'.format(v, t))

    def test_cancel_keeps_the_previous_rows(self, potential):
        plugin, v = potential.plugin, potential.version
        ppd.runCalculation(plugin.cur, plugin.config, ppd.defaultLimits(), potential.pairs)
        before = count(plugin, v)
        assert ppd.runCalculation(plugin.cur, plugin.config, ppd.defaultLimits(), potential.pairs, cancelled=lambda: True) is None
        assert count(plugin, v) == before

    def test_period_run_as_source(self, potential):
        plugin, v, config = potential.plugin, potential.version, potential.plugin.config
        s, r = potential.pairs[0]['supply'], potential.pairs[0]['return']
        copies = [t for seq in (s, r) for t in ('line_s_mdot${}'.format(seq), 'line_s_temp${}'.format(seq), 'line_s_p${}'.format(seq))
                  if ppd.tableExists(plugin.cur, v, t)] + ['line_s_qamb']
        path = os.path.join(config['pathProjects'] + config['projectName'], 'versions', v, 'periods.json')
        steps = ppd.timeSteps(plugin.cur, v, 'line_s_mdot${}'.format(s))
        hours = sorted({int((t - t.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)).total_seconds() // 3600) for t in steps})
        backup = open(path, encoding='utf-8').read() if os.path.exists(path) else None
        for t in copies:
            plugin.cur.execute('CREATE TABLE "{0}"."{1}_period1" AS SELECT * FROM "{0}"."{1}";'.format(v, t))
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'annual': False, 'hours': [[1, h, 1.0] for h in hours]}, f)
        try:
            _, period_run = ppd.resultSources(plugin.cur, config)
            assert period_run
            data = ppd.loadInputs(plugin.cur, config, (s, r))
            assert data['times'] and set(data['periods']) == {1}
            ppd.runCalculation(plugin.cur, config, ppd.defaultLimits(), potential.pairs[:1])
            assert count(plugin, v, "WHERE level = 'a' AND period = 1") > 0
        finally:
            if backup is None:
                os.remove(path)
            else:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(backup)
            for t in copies:
                plugin.cur.execute('DROP TABLE IF EXISTS "{}"."{}_period1";'.format(v, t))

    def test_state_file_and_reloaded_results(self, potential):
        plugin, v, config = potential.plugin, potential.version, potential.plugin.config
        pairs = [(p['supply'], p['return']) for p in potential.pairs]
        limits = dict(ppd.defaultLimits(), v_max={'value': 2.0, 'source': ppd.SOURCE_PROJECT})
        state = ppd.loadState(config)
        state.update(limits=limits, pairs=potential.pairs,
                     calculation=ppd.calculationRecord(limits, potential.pairs, ppd.resultFingerprint(plugin.cur, config, pairs)))
        ppd.saveState(config, state)
        loaded = ppd.loadState(config)
        assert loaded['limits']['v_max'] == {'value': 2.0, 'source': ppd.SOURCE_PROJECT}
        assert ppd.outOfDate(loaded, limits, potential.pairs, ppd.resultFingerprint(plugin.cur, config, pairs)) == []
        # loading results again recreates the tables
        t = 'line_s_mdot${}'.format(pairs[0][0])
        plugin.cur.execute('CREATE TABLE "{0}"."{1}_copy" AS SELECT * FROM "{0}"."{1}"; DROP TABLE "{0}"."{1}"; '
                           'ALTER TABLE "{0}"."{1}_copy" RENAME TO "{1}";'.format(v, t))
        reasons = ppd.outOfDate(loaded, limits, potential.pairs, ppd.resultFingerprint(plugin.cur, config, pairs))
        assert reasons == ['results loaded after the calculation']

    def test_dialog_without_version(self, potential, monkeypatch):
        plugin = potential.plugin
        messages = []
        monkeypatch.setattr(plugin.iface.messageBar(), 'pushMessage', lambda *a, **k: messages.append(a))
        monkeypatch.setitem(plugin.config, 'versionName', '')
        previous = getattr(plugin, 'dlg_pipePotential', None)
        plugin.showPipePotential()
        assert messages and getattr(plugin, 'dlg_pipePotential', None) is previous

    def test_dialog_calculates_and_loads_the_layers(self, potential, errors):
        plugin = potential.plugin
        plugin.showPipePotential()
        dlg = potential.dlg = plugin.dlg_pipePotential
        assert dlg.isVisible() and dlg.table_pairs.rowCount() >= 1
        assert dlg.calculate()
        wait_until(lambda: dlg.task is None, 120, 'pipe potential task')
        errors.check()
        layers = ppl.resultLayers()
        assert set(layers) == set(ppl.KINDS) and all(layer.isValid() for layer in layers.values())
        assert layers[ppl.CAP_FIXED].featureCount() == dlg.table_results.rowCount() > 0
        assert ppd.loadState(plugin.config)['calculation'] is not None
        assert not dlg.showState()

    def test_selection_in_the_list_selects_on_the_map(self, potential):
        layer = potential.dlg.showLine(0)
        assert layer is ppl.resultLayers()[ppl.CAP_FIXED] and layer.selectedFeatureCount() == 1

    def test_delta_t_change_redraws_without_calculation(self, potential):
        dlg = potential.dlg
        at = ppd.loadState(potential.plugin.config)['calculation']['at']
        dlg.combo_unit.setCurrentText('kW')
        supply = int(dlg.table_pairs.cellWidget(0, 0).currentData())
        margin = {f['lid']: f['value_margin'] for f in ppl.resultLayers()[ppl.MARGIN].getFeatures() if f['supply'] == supply}
        dt = float(dlg.table_pairs.item(0, 2).text())
        dlg.table_pairs.item(0, 2).setText('{:g}'.format(dt / 2))
        halved = {f['lid']: f['value_margin'] for f in ppl.resultLayers()[ppl.MARGIN].getFeatures() if f['supply'] == supply}
        lid = next(k for k, value in halved.items() if value)
        assert halved[lid] == pytest.approx(margin[lid] / 2, rel=1e-6)
        assert ppd.loadState(potential.plugin.config)['calculation']['at'] == at
        assert QgsApplication.taskManager().countActiveTasks() == 0

    def test_pairs_are_chosen_from_the_sequences(self, potential):
        dlg = potential.dlg
        combo = dlg.table_pairs.cellWidget(0, 1)
        assert isinstance(combo, QComboBox) and combo.count() >= 2
        supply = dlg.table_pairs.cellWidget(0, 0).currentData()
        original = combo.currentIndex()
        combo.setCurrentIndex(combo.findData(supply))
        assert dlg.outOfDate() == ['invalid pair']
        combo.setCurrentIndex(original)
        assert 'invalid pair' not in dlg.outOfDate()
