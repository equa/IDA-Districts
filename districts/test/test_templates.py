# coding=utf-8
"""The project versions of the IDA Districts samples (<pathDistricts>\\Samples\\districts) and of the plugin's own
template heating_network (templates\\heating_network): create the project from the template (once per template), load
the version, build its network model, simulate one day and load the results.

    heating_network           base1                 heating network with an ideal heat source (plugin template)
    hc_network                base1                 heating 1/3 and cooling 2/4 (test_hc_network.py checks its bundles)
    low_temperature_network   ideal_heat_source     ideal heat source
                              borehole_field        borehole field
                              second_source_meshed  meshed network with a second source
                              ground_collector      ring trench collector (a GroundCollector line, needs GroundMo)
    secondary_network         secondary_network     secondary network 2 fed by a heat exchanger plant on network 1

These versions are also the models of the simulation tests (simulation_tests, folder 'combined systems' of the
cases): with --write-sim-cases DIR the built model of each version is written as the packed case DIR\\<case>.idm
(simulation_tests/pack_case.py) before it is simulated here; the reference values of an earlier case of that name are
kept as <case>.reference.json.bak. Afterwards new reference values:
    python -m pytest simulation_tests -k "combined" --update-references

    python -m pytest test/test_templates.py -v -s
    python -m pytest test/test_templates.py -v -s -k "ground_collector or secondary_network"
    python -m pytest test/test_templates.py -v -s --write-sim-cases "C:\\EQUA\\Projekte\\districts\\testing\\combined systems"
        -k "not run_simulation and not load_results"   (only the cases, without the simulation here)
    (DISTRICTS_TEST_TEMPLATES_TIMEOUT=7200 [s] per simulation, --keep-projects)
"""
import os
import re
from types import SimpleNamespace

import pytest
from qgis.PyQt.QtCore import QDateTime

from districts.dynamic_pipe_sizing import DATE_FORMAT
from districts.ida_mosim import buildModel, runModel
from districts.ida_ph import createNewProject, loadVersion
from districts.ida_rv import loadResults
from districts.utility_functions.dialog import checkState, closeDialog, uncheckState
from districts.utility_functions.translations import tr, tr_msg

from .conftest import wait_for_process
from .test_workflow import delete_project, project_name_for, table_names

pytestmark = [pytest.mark.e2e, pytest.mark.ida]

TIMEOUT = int(os.environ.get('DISTRICTS_TEST_TEMPLATES_TIMEOUT', '7200'))
PERIOD = ('2026-01-01 00:00:00', '2026-01-02 00:00:00')  # calculation and start-up period of the simulation here
CASE_PERIOD = ('2026-01-01', '2027-01-01')  # calculation period of the simulation cases written (a full year)

# (template, version, name of the simulation case, pipe sequences with results,
#  case whose footprint a new case starts from: the hand-wired macro 'footprint', see simulation_tests/pack_case.py)
CASES = [
    ('heating_network', 'base1', 'heating_network', (1, 2), 'low_temperature_network_ideal_heat_source'),
    ('hc_network', 'base1', 'hc_network', (1, 2, 3, 4), 'heating_network'),
    ('low_temperature_network', 'ideal_heat_source', 'low_temperature_network_ideal_heat_source', (1, 2), None),
    ('low_temperature_network', 'borehole_field', 'low_temperature_network_boreholefield', (1, 2), None),
    ('low_temperature_network', 'second_source_meshed', 'low_temperature_network_second_source_meshed', (1, 2), None),
    ('low_temperature_network', 'ground_collector', 'low_temperature_network_ground_collector', (1, 2),
     'low_temperature_network_boreholefield'),
    ('secondary_network', 'secondary_network', 'secondary_network', (1, 2), None),
]


def ida_installed(plugin):
    return os.path.exists(os.path.join(plugin.config['pathDistricts'], 'bin', 'ida-districts.exe'))


def sample_dir(plugin, template):
    """folder of the template: one of the plugin's own templates, otherwise an IDA Districts sample"""
    own = os.path.join(plugin.plugin_dir, 'templates', template)
    return own if os.path.isdir(own) else os.path.join(plugin.config['pathDistricts'], 'Samples', 'districts', template)


def one(plugin, sql, args=None):
    plugin.cur.execute(sql, args)
    return plugin.cur.fetchone()


def version_dir(plugin):
    return os.path.join(plugin.config['pathProjects'] + plugin.config['projectName'], 'versions', plugin.config['versionName'])


def submodels(plugin):
    """submodels of the version's lines (the column holds an array of submodels)"""
    plugin.cur.execute('SELECT DISTINCT submodel FROM "{}".lines;'.format(plugin.config['versionName']))  # nosec B608
    found = set()
    for row in plugin.cur.fetchall():
        value = row['submodel']
        found.update(value if isinstance(value, (list, tuple)) else [value])
    return [str(s) for s in sorted(s for s in found if s is not None)]


def check_all(combo):
    """check every item of a checkable combo except 'check all'"""
    for i in range(combo.count()):
        if combo.itemText(i) != tr('@default', 'check_all_items'):
            combo.setItemChecked(i, True)


@pytest.fixture(scope='session')
def template_projects(request, districts_plugin, errors):
    """{template: project name}: each template is created once, all are deleted at the end of the session"""
    projects = {}
    yield projects
    if not request.config.getoption('--keep-projects'):
        for name in projects.values():
            delete_project(districts_plugin, errors, name)


def create_template_project(plugin, errors, template, project_name):
    plugin.showCreateNewProject()
    dlg = plugin.dlg_createNewProject
    dlg.project_name.setText(project_name)
    index = dlg.selectTemplate.findData(template)
    assert index >= 0, 'template {} not offered'.format(template)
    dlg.selectTemplate.setCurrentIndex(index)
    dlg.checkbox_db_defaultValues.setCheckState(uncheckState())
    dlg.checkbox_invokedFeatures.setCheckState(checkState())
    dlg.checkbox_prn.setCheckState(checkState())
    dlg.checkbox_DBResults.setCheckState(uncheckState())
    createNewProject(dlg, plugin)
    wait_for_process(dlg, timeout=300)
    wait_for_process(plugin.dlg, timeout=300)  # templates with a version base1 load it
    errors.check()
    assert plugin.config['projectName'] == project_name


def activate_project(plugin, project_name):
    """make an existing project the active one (like its choice in the main dialog)"""
    if plugin.config['projectName'] == project_name:
        return
    plugin.dlg.selectProject.blockSignals(True)
    plugin.dlg.selectProject.setCurrentText(project_name)
    plugin.dlg.selectProject.blockSignals(False)
    plugin.config['projectName'] = project_name
    plugin.config['versionName'] = ''
    plugin.loadProject()


@pytest.fixture(scope='class', params=CASES, ids=['{}-{}'.format(c[0], c[1]) for c in CASES])
def tv(request, districts_plugin, template_projects):
    plugin = districts_plugin
    template, version, case, sequences, footprint_from = request.param
    if not ida_installed(plugin):
        pytest.skip('IDA Districts not installed in {}'.format(plugin.config['pathDistricts']))
    if not os.path.isdir(sample_dir(plugin, template)):
        pytest.skip('template {} not found'.format(template))
    return SimpleNamespace(plugin=plugin, template=template, version=version, case=case, sequences=sequences,
                           footprint_from=footprint_from, projects=template_projects)


@pytest.mark.incremental
class TestTemplateVersion:
    def test_load_version(self, tv, errors):
        plugin = tv.plugin
        if tv.template not in tv.projects:
            tv.projects[tv.template] = project_name_for(tv.template)
            create_template_project(plugin, errors, tv.template, tv.projects[tv.template])
        activate_project(plugin, tv.projects[tv.template])
        plugin.config['versionName'] = tv.version
        loadVersion(main=plugin)
        wait_for_process(plugin.dlg, timeout=300)
        errors.check()
        assert plugin.config['versionName'] == tv.version
        v = tv.version
        assert one(plugin, 'SELECT count(*) AS n FROM "{}".lines;'.format(v))['n'] > 0  # nosec B608
        assert one(plugin, 'SELECT count(*) AS n FROM "{}".customers;'.format(v))['n'] > 0  # nosec B608
        assert one(plugin, 'SELECT count(*) AS n FROM "{}".energy_plants;'.format(v))['n'] > 0  # nosec B608
        if tv.version == 'secondary_network':
            networks = one(plugin, 'SELECT array_agg(DISTINCT network ORDER BY network) AS n FROM "{}".lines;'.format(v))['n']  # nosec B608
            assert networks == [1, 2]
            # the heat exchanger plant connects the secondary network 2 to the primary network 1
            plugin.cur.execute('SELECT network FROM "{}".energy_plants;'.format(v))  # nosec B608
            assert any(sorted(row['network']) == [1, 2] for row in plugin.cur.fetchall())
        if tv.version == 'ground_collector':
            assert one(plugin, """SELECT count(*) AS n FROM "{}".lines l JOIN public.line_types t ON t.id = l.type
            WHERE t.ground_collector_id IS NOT NULL;""".format(v))['n'] > 0  # nosec B608

    def test_build_network_model(self, tv, errors, monkeypatch):
        plugin = tv.plugin
        if tv.version == 'ground_collector':
            from districts.utility_functions import ground_collectors as gc
            from districts.utility_functions.ground_collector_contract import CONTRACT_VERSION
            if gc.groundMoContractVersion(plugin.config['pathDistricts']) != CONTRACT_VERSION:
                pytest.skip('GroundMo with contract version {} not installed'.format(CONTRACT_VERSION))
            # the template does not request the collector results (Line_coll_<lid>.prn, tables line_s_coll_*);
            # requested outputs are per project, versions without collector lines log nothing more
            from districts.utility_functions.files import loadRequestedOutputs, writeRequestedOutputs
            requested = loadRequestedOutputs(plugin.plugin_dir, plugin.config)
            requested['coll_lines'] = True
            writeRequestedOutputs(plugin.config, requested)
        plugin.showBuildModel()
        dlg = plugin.dlg_buildModel
        check_all(dlg.combo_network_models)
        check_all(dlg.combo_submodels)
        buildModel(dlg, plugin)
        wait_for_process(dlg, timeout=900)
        closeDialog(dlg)
        errors.check()
        for submodel in submodels(plugin):
            path = os.path.join(version_dir(plugin), 'network_{}.idm'.format(submodel))
            assert os.path.exists(path), path
        idm = open(os.path.join(version_dir(plugin), 'network_1.idm'), encoding='utf-8', errors='replace').read()
        if tv.version == 'ground_collector':
            plugin.cur.execute("""SELECT l.id FROM "{}".lines l JOIN public.line_types t ON t.id = l.type
            WHERE t.ground_collector_id IS NOT NULL;""".format(tv.version))  # nosec B608
            for row in plugin.cur.fetchall():
                assert re.search(r'\(MODEL :N "Collector_{}" :T \|GroundCollector\|\)'.format(row['id']), idm)
                assert re.search(r'\(MODEL :N "CollectorSurface_{}" :T \|GroundSurface\|\)'.format(row['id']), idm)

    def test_write_sim_case(self, tv, request):
        """--write-sim-cases DIR: the built model as the simulation test case DIR\\<case>.idm, with the footprint
        of the case it replaces (or of its donor case)"""
        cases_dir = request.config.getoption('--write-sim-cases')
        if not cases_dir:
            pytest.skip('no --write-sim-cases')
        from districts.simulation_tests.pack_case import write_case
        plugin = tv.plugin
        if len(submodels(plugin)) > 1:
            pytest.fail('{}: more than one submodel, a simulation case holds one model'.format(tv.version))
        case_file = os.path.join(cases_dir, tv.case + '.idm')
        donor = os.path.join(cases_dir, tv.footprint_from + '.idm') if tv.footprint_from else None
        info = write_case(os.path.join(version_dir(plugin), 'network_1.idm'), case_file, plugin.config['pathDistricts'],
                          footprint_from=donor, period=CASE_PERIOD)
        with open(case_file, 'rb') as f:
            assert f.read(2) == b'7z', 'not a packed IDA document: {}'.format(case_file)
        print('simulation case written: {} (footprint from {}, old reference values: {})'.format(
            case_file, info['footprint'], info['backup']))
        assert info['footprint'], '{}: written without the macro footprint (no case {} or {} with one): ' \
            'add it in IDA, the simulation tests compare its values'.format(case_file, case_file, donor)
        assert not info['missing'], '{}: the footprint (from {}) reads objects the new model lacks, wire them again ' \
            'in IDA:\n{}'.format(case_file, info['footprint'], '\n'.join(info['missing']))

    def test_run_simulation(self, tv, errors):
        plugin = tv.plugin
        plugin.showRunModel()
        dlg = plugin.dlg_runModel
        check_all(dlg.combo_submodels)
        for edit in (dlg.dateedit_calcFrom, dlg.dateedit_startupFrom):
            edit.setDateTime(QDateTime.fromString(PERIOD[0], DATE_FORMAT))
        for edit in (dlg.dateedit_calcTo, dlg.dateedit_startupTo):
            edit.setDateTime(QDateTime.fromString(PERIOD[1], DATE_FORMAT))
        runModel(dlg, plugin.plugin_dir, plugin.config)
        wait_for_process(dlg, timeout=TIMEOUT)
        errors.check()
        assert dlg.status_bar.currentMessage() == tr_msg('Simulation finished'), \
            "simulation status: '{}'".format(dlg.status_bar.currentMessage())

    def test_load_results(self, tv, errors):
        plugin = tv.plugin
        plugin.showLoadResults()
        dlg = plugin.dlg_loadResults
        check_all(dlg.combo_submodels)
        loadResults(dlg, plugin)
        wait_for_process(dlg, timeout=900)
        closeDialog(dlg)
        errors.check()
        v = tv.version
        tables = set(table_names(plugin, 'line\\_s\\_%'))
        missing = {'line_s_temp${}'.format(seq) for seq in tv.sequences}
        assert not missing - tables, sorted(missing - tables)
        if tv.version == 'secondary_network':
            # results on the lines of both networks
            networks = one(plugin, """SELECT array_agg(DISTINCT l.network ORDER BY l.network) AS n FROM "{0}"."line_s_temp$1" r
            JOIN "{0}".lines l ON l.id = r.fid;""".format(v))['n']  # nosec B608
            assert networks == [1, 2]
        if tv.version == 'ground_collector':
            assert 'line_s_coll_qextracted' in tables
            assert one(plugin, 'SELECT count(*) AS n FROM "{}".line_s_coll_qextracted;'.format(v))['n'] > 0  # nosec B608
