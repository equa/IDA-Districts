# coding=utf-8
"""Measurement import into the test DB (change measurement-import-fixes): values by header position, all or nothing,
normalised names, tables of an older import, index and id sequence, interpolation.

    python -m pytest test/test_measurement_import.py -v -s   (--keep-projects)
"""
import datetime
from types import SimpleNamespace

import pytest

from districts.ida_ph import addBaseVersion
from districts.ida_ph_dialog import IDA_Districts_NameDialog
from districts.measurement_import import WorkerImportMeasurements, indexName
from districts.utility_functions.files import loadProjectConfig
from districts.utility_functions.translations import tr

from .conftest import wait
from .test_workflow import DB_DEFAULTS, create_project, delete_project, project_name_for

pytestmark = [pytest.mark.e2e]


@pytest.fixture(scope='class')
def mi(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('measurements'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def settings(plugin, source, variables, **options):
    values = {'source': str(source), 'feature_type': 'customers',
              'variables': [{'name': v, 'alias': a, 'min': None, 'max': None} for v, a in variables],
              'dt_s': None, 'delete_all': False, 'delete_ids': False,
              'base_time': datetime.datetime(2024, 1, 1), 'srid': loadProjectConfig(plugin.config)['srid']}
    values.update(options)
    return values


def run(plugin, values, worker_hook=None):
    worker = WorkerImportMeasurements(plugin.config, values)
    if worker_hook:
        worker_hook(worker)
    results = []
    worker.signals.finished.connect(results.append)
    worker.run()
    assert worker.conn.closed
    return results[0]


def rows(plugin, table, column):
    plugin.cur.execute('SELECT id, fid, time, "{}" AS v FROM "{}"."{}" ORDER BY fid, time;'.format(  # nosec B608
        column, plugin.config['versionName'], table))
    return [(r['fid'], r['time'], float(r['v'])) for r in plugin.cur.fetchall()]


def write(folder, name, text):
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text, encoding='utf-8')
    return folder


@pytest.mark.incremental
class TestMeasurementImport:
    def test_create_project(self, mi, errors):
        plugin = mi.plugin
        create_project(plugin, errors, mi.project_name, DB_DEFAULTS)
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        v = plugin.config['versionName']
        assert v == 'base1'
        srid = loadProjectConfig(plugin.config)['srid']
        plugin.cur.execute('DELETE FROM "{v}".customers; INSERT INTO "{v}".customers (id, geom) VALUES '
                           '(1, ST_SetSRID(ST_MakePoint(0, 0, 0), {s})), (2, ST_SetSRID(ST_MakePoint(10, 0, 0), {s}));'.format(
                               v=v, s=srid))  # nosec B608

    def test_values_by_header_position(self, mi, tmp_path):
        plugin = mi.plugin
        folder = write(tmp_path / 'a', '1.prn', '# time a b\n0 1.0 2.0\n1 1.5 2.5\n')
        write(folder, '2.prn', '#Time B A\n0 20 10\n\n1 25 15\n')
        write(folder, 'readme.txt', 'not a measurement')
        result = run(plugin, settings(plugin, folder, [('a', 'a'), ('b', 'b')]))
        assert result['ok'], result
        assert result['files'] == 2 and result['values'] == 8
        t0, t1 = datetime.datetime(2024, 1, 1), datetime.datetime(2024, 1, 1, 1)
        assert rows(plugin, 'customer_m_a', '$a') == [(1, t0, 1.0), (1, t1, 1.5), (2, t0, 10.0), (2, t1, 15.0)]
        assert rows(plugin, 'customer_m_b', '$b') == [(1, t0, 2.0), (1, t1, 2.5), (2, t0, 20.0), (2, t1, 25.0)]
        plugin.cur.execute("SELECT indexdef FROM pg_indexes WHERE schemaname=%s AND indexname=%s;",
                           (plugin.config['versionName'], indexName('customer_m_a')))
        assert '(fid, "time")' in plugin.cur.fetchone()['indexdef']
        plugin.cur.execute('SELECT count(*) AS n FROM "{}"."customer_m_a" WHERE geom IS NOT NULL;'.format(plugin.config['versionName']))  # nosec B608
        assert plugin.cur.fetchone()['n'] == 4

    def test_bad_file_writes_nothing(self, mi, tmp_path):
        plugin = mi.plugin
        folder = write(tmp_path / 'b', '1.prn', '# time a\n0 100\n')
        write(folder, '2.prn', '# time a\n0 1\n1 2\n2 3\n3 x\n')
        write(folder, 'abc.prn', '# time a\n0 1\n')
        write(folder, '99.prn', '# time a\n0 1\n')
        before = rows(plugin, 'customer_m_a', '$a')
        result = run(plugin, settings(plugin, folder, [('a', 'a')], delete_all=True))
        assert not result['ok']
        text = '\n'.join(result['problems'])
        assert '2.prn, line 5' in text and 'abc' in text and '99' in text
        assert rows(plugin, 'customer_m_a', '$a') == before

    def test_write_error_rolls_back_the_truncate(self, mi, tmp_path):
        plugin = mi.plugin
        folder = write(tmp_path / 'c', '1.prn', '# time a\n0 100\n')
        write(folder, '2.prn', '# time a\n0 200\n')
        before = rows(plugin, 'customer_m_a', '$a')

        def failSecondCopy(worker):
            copy = worker.copy
            calls = []

            def failing(*args):
                calls.append(1)
                if len(calls) == 2:
                    raise RuntimeError('disk full')
                copy(*args)
            worker.copy = failing

        result = run(plugin, settings(plugin, folder, [('a', 'a')], delete_all=True), failSecondCopy)
        assert not result['ok'] and 'disk full' in result['problems'][0]
        assert rows(plugin, 'customer_m_a', '$a') == before

    def test_reimport_with_delete_existing_data(self, mi, tmp_path):
        plugin = mi.plugin
        folder = write(tmp_path / 'd', '1.prn', '# time a\n0 7\n')
        assert run(plugin, settings(plugin, folder, [('a', 'a')], delete_all=True))['ok']
        assert run(plugin, settings(plugin, folder, [('a', 'a')], delete_all=True))['ok']
        assert rows(plugin, 'customer_m_a', '$a') == [(1, datetime.datetime(2024, 1, 1), 7.0)]

    def test_delete_by_id_keeps_other_features(self, mi, tmp_path):
        plugin = mi.plugin
        assert run(plugin, settings(plugin, write(tmp_path / 'e', '2.prn', '# time a\n0 9\n'), [('a', 'a')]))['ok']
        assert run(plugin, settings(plugin, write(tmp_path / 'f', '1.prn', '# time a\n0 8\n'), [('a', 'a')],
                                    delete_ids=True))['ok']
        t0 = datetime.datetime(2024, 1, 1)
        assert rows(plugin, 'customer_m_a', '$a') == [(1, t0, 8.0), (2, t0, 9.0)]

    def test_table_of_an_older_import(self, mi, tmp_path):
        plugin = mi.plugin
        v = plugin.config['versionName']
        srid = loadProjectConfig(plugin.config)['srid']
        # what the old import created for the alias "Tsup": lowercase table, mixed-case column, ids without the sequence
        plugin.cur.execute('''CREATE TABLE "{v}".customer_m_tsup (id serial, fid INTEGER, time timestamp,
            geom geometry(PointZ,{s}), "$Tsup" numeric, CONSTRAINT customer_m_tsup_pkey PRIMARY KEY (id));
            INSERT INTO "{v}".customer_m_tsup (id, fid, time, "$Tsup") VALUES (1, 1, '2024-01-01', 5), (2, 1, '2024-01-01 01:00', 6);'''.format(
            v=v, s=srid))  # nosec B608
        folder = write(tmp_path / 'g', '1.prn', '# time T-Sup\n0 50\n')
        result = run(plugin, settings(plugin, folder, [('t_sup', 'tsup')]))
        assert not result['ok'] and 'customer_m_tsup' in result['problems'][0] and '$Tsup' in result['problems'][0]
        result = run(plugin, settings(plugin, folder, [('t_sup', 'tsup')], delete_all=True))
        assert result['ok'], result
        assert rows(plugin, 'customer_m_tsup', '$tsup') == [(1, datetime.datetime(2024, 1, 1), 50.0)]

    def test_ids_follow_an_older_table(self, mi, tmp_path):
        plugin = mi.plugin
        v = plugin.config['versionName']
        srid = loadProjectConfig(plugin.config)['srid']
        plugin.cur.execute('''CREATE TABLE "{v}".customer_m_old (id serial, fid INTEGER, time timestamp,
            geom geometry(PointZ,{s}), "$old" numeric, CONSTRAINT customer_m_old_pkey PRIMARY KEY (id));
            INSERT INTO "{v}".customer_m_old (id, fid, time, "$old") VALUES (1, 2, '2024-01-01', 1), (2, 2, '2024-01-01 01:00', 2);'''.format(
            v=v, s=srid))  # nosec B608
        assert run(plugin, settings(plugin, write(tmp_path / 'h', '1.prn', '# time old\n0 3\n1 4\n'), [('old', 'old')]))['ok']
        plugin.cur.execute('SELECT id FROM "{}".customer_m_old WHERE fid=1 ORDER BY id;'.format(v))  # nosec B608
        assert [r['id'] for r in plugin.cur.fetchall()] == [3, 4]

    def test_interpolation_and_limits(self, mi, tmp_path):
        plugin = mi.plugin
        folder = write(tmp_path / 'i', '1.prn', '# time a\n0 0\n1 10\n2 40\n')
        values = settings(plugin, folder, [('a', 'interp')], dt_s=1800, delete_all=True)
        values['variables'][0]['max'] = 30.0
        assert run(plugin, values)['ok']
        assert [r[2] for r in rows(plugin, 'customer_m_interp', '$interp')] == [0.0, 5.0, 10.0, 20.0, 30.0]
