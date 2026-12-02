# coding=utf-8
"""Cost data and economic evaluation (OpenSpec change network-cost-data) on a project from the template db_default_values with the default
resources: example values of the pipes, the scenario 'base', street surfaces, trench lengths per surface, copying a
scenario, the electricity profile, the evaluation of synthetic full-year results, the upgrade of an old project.

    python -m pytest test/test_network_cost_data.py -v -s   (--keep-projects)
"""
import os
from types import SimpleNamespace

import pytest

from districts.economic_scenarios_dialog import copyScenario, setProfile
from districts.ida_ph import addBaseVersion
from districts.ida_ph_dialog import IDA_Districts_NameDialog
from districts.upgrade import upgradeVersionDB
from districts.utility_functions.economic_data import loadScenario
from districts.utility_functions.files import loadProjectConfig
from districts.utility_functions.network_economics import evaluateVersion, trenchLengths
from districts.utility_functions.reports import economicsRows
from districts.utility_functions.translations import tr, tr_msg

from .conftest import wait, wait_until
from .test_workflow import DB_DEFAULTS, create_project, delete_project, project_name_for

pytestmark = [pytest.mark.e2e]

SETTINGS = {'ground_lambda': '1.2', 'ground_model': 'Constant', 'ground_temp': '10', 'duct_temp': '20'}


@pytest.fixture(scope='class')
def cost(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('costs'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def base_id(plugin):
    plugin.cur.execute("SELECT id FROM public.economic_scenarios WHERE name = 'base';")
    return plugin.cur.fetchone()['id']


def synthetic_results(plugin, hours, t_pipe=70.0, p_pump=500.0):
    """result tables of one line (id 1, sequences 1/2) and one pump, hourly from 1 January"""
    v = plugin.config['versionName']
    srid = loadProjectConfig(plugin.config)['srid']
    sql = """
DROP TABLE IF EXISTS "{v}".energy_plant_s_ppump, "{v}"."line_s_temp$1", "{v}"."line_s_temp$2", "{v}".line_s_qamb, "{v}"."energy_plant_s_temp$1_1_1_1";
CREATE TABLE "{v}".energy_plant_s_ppump (id serial, fid integer, pump text, kind text, time timestamp, geom geometry(PointZ,{srid}), "$ppump" numeric);
INSERT INTO "{v}".energy_plant_s_ppump (fid, pump, kind, time, "$ppump")
    SELECT 1, 'PUMP2', 'variable', timestamp '2026-01-01' + h * interval '1 hour', {p} FROM generate_series(0, {n}) h;
CREATE TABLE "{v}"."line_s_temp$1" (id serial, fid integer, time timestamp, geom geometry(LineStringZ,{srid}), segment integer, "$temp" numeric);
INSERT INTO "{v}"."line_s_temp$1" (fid, time, segment, "$temp") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', 1, {t} FROM generate_series(0, {n}) h;
CREATE TABLE "{v}"."line_s_temp$2" (LIKE "{v}"."line_s_temp$1" INCLUDING ALL);
INSERT INTO "{v}"."line_s_temp$2" (fid, time, segment, "$temp") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', 1, 40 FROM generate_series(0, {n}) h;
CREATE TABLE "{v}".line_s_qamb (id serial, fid integer, time timestamp, geom geometry(LineStringZ,{srid}), "$qamb" numeric);
INSERT INTO "{v}".line_s_qamb (fid, time, "$qamb") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', 1000 FROM generate_series(0, {n}) h;
CREATE TABLE "{v}"."energy_plant_s_temp$1_1_1_1" (id serial, fid integer, time timestamp, geom geometry(PointZ,{srid}), "$temp" numeric);
INSERT INTO "{v}"."energy_plant_s_temp$1_1_1_1" (fid, time, "$temp") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', 70 FROM generate_series(0, {n}) h;
""".format(v=v, srid=srid, n=hours - 1, t=t_pipe, p=p_pump)  # nosec B608
    plugin.cur.execute(sql)


@pytest.mark.incremental
class TestNetworkCostData:
    def test_create_project(self, cost, errors):
        plugin = cost.plugin
        create_project(plugin, errors, cost.project_name, DB_DEFAULTS)
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        assert plugin.config['versionName'] == 'base1'

    def test_example_values(self, cost):
        plugin = cost.plugin
        plugin.cur.execute("SELECT count(*) AS n, count(*) FILTER (WHERE costs > 0 AND maintenance_pct = 1 AND lifetime_a = 40 AND p_max_bar = 16 AND example) AS ok "
                           "FROM public.pipes WHERE series IN ('Isoplus DRE Standard', 'Isoplus DRD Standard');")
        row = plugin.cur.fetchone()
        assert row['n'] > 0 and row['ok'] == row['n']
        # the flexible pipes of change pipe-series-catalog have no costs
        plugin.cur.execute("SELECT count(*) AS n FROM public.pipes WHERE name LIKE 'isoplus %' AND (costs IS NOT NULL OR example);")
        assert plugin.cur.fetchone()['n'] == 0
        scenario = loadScenario(plugin.cur, base_id(plugin))
        assert scenario['scenario']['example'] and set(scenario['trench']) == {'paved', 'unpaved'}
        assert set(scenario['groups']) == {'electricity', 'heat', 'cold', 'maintenance', 'investment', 'fuel', 'purchased_heat'}
        # every carrier the energy-use list detects has an example price (cost-sensitivity D10)
        assert float(scenario['groups']['fuel']['start_price']) == 0.10 and float(scenario['groups']['purchased_heat']['start_price']) == 0.04

    def test_trench_lengths_per_surface(self, cost):
        plugin = cost.plugin
        v = plugin.config['versionName']
        srid = loadProjectConfig(plugin.config)['srid']
        plugin.cur.execute("""DELETE FROM "{v}".lines; DELETE FROM "{v}".streets;
            INSERT INTO "{v}".lines (id, geom, pipe_bundle_type_id) VALUES (1, ST_SetSRID(ST_MakeLine(ST_MakePoint(0, 0, 0), ST_MakePoint(100, 0, 0)), {s}), 1);
            INSERT INTO "{v}".streets (geom, surface) VALUES (ST_SetSRID(ST_MakeLine(ST_MakePoint(0, 0), ST_MakePoint(60, 0)), {s}), 'unpaved');""".format(v=v, s=srid))  # nosec B608
        lengths = trenchLengths(plugin.cur, v, 'paved')
        assert lengths[1] == pytest.approx({'unpaved': 60.0, 'paved': 40.0})

    def test_copy_scenario_and_profile(self, cost, tmp_path):
        plugin = cost.plugin
        new_id = copyScenario(plugin.cur, base_id(plugin), 'high electricity')
        plugin.cur.execute("UPDATE public.price_groups SET start_price = start_price * 2 WHERE scenario_id = %s AND cost_group = 'electricity';", (new_id,))
        assert loadScenario(plugin.cur, base_id(plugin))['groups']['electricity']['start_price'] == pytest.approx(0.25)
        assert loadScenario(plugin.cur, new_id)['groups']['electricity']['start_price'] == pytest.approx(0.5)
        profile = tmp_path / 'tariff.csv'
        profile.write_text('\n'.join(str(1.0 + (h % 24 > 16)) for h in range(8760)), encoding='utf-8')
        assert setProfile(plugin.cur, plugin.config, new_id, str(profile)) == 'tariff.csv'
        short = tmp_path / 'short.csv'
        short.write_text('\n'.join('1' for _ in range(8000)), encoding='utf-8')
        with pytest.raises(ValueError):
            setProfile(plugin.cur, plugin.config, new_id, str(short))

    def test_missing_and_short_results(self, cost):
        plugin = cost.plugin
        evaluation = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert evaluation['missing']
        synthetic_results(plugin, 24)
        evaluation = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert 'short' in evaluation
        rows = economicsRows(evaluation)
        assert rows[-1][0] == tr_msg('Results needed')

    def test_full_year(self, cost):
        plugin = cost.plugin
        synthetic_results(plugin, 8760, t_pipe=70.0, p_pump=500.0)
        evaluation = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert 'missing' not in evaluation and 'short' not in evaluation
        # 500 W all year
        assert evaluation['energy']['pump_kwh'] == pytest.approx(4380, rel=1e-3)
        assert evaluation['costs']['pump_energy'] == pytest.approx(4380 * 0.25, rel=1e-3)
        # the supply pipe at 70 °C and the return at 40 °C lose heat into the ground at 10 °C
        assert evaluation['energy']['heat_kwh'] > 0 and evaluation['costs']['heat_losses'] > 0
        assert evaluation['example'] and evaluation['npv']['npv'] > 0
        labels = [row[0] for row in economicsRows(evaluation)]
        assert tr_msg('Net present value') in labels and tr_msg('Annuity') in labels
        # the simulated 1 kW per line does not match the calculated loss
        assert 1 in evaluation['loss_check']

    def test_version_npv(self, cost):
        """the NPV of the version in the results tab: the same as an iteration of the cost optimization (evaluation plus the
        comfort violations), saved, shown in the dialog and in its report"""
        from districts.cost_optimization import penaltySplit, versionNpvRow
        from districts.utility_functions.iteration_report import loadVersionNpv, saveVersionNpv, versionNpvReport, writeReport
        from districts.version_npv_dialog import VersionNpvDialog
        plugin = cost.plugin
        parms = {'scenario': base_id(plugin), 'submodel': 'default', 'price_kh': 0.5, 'tolerance': 0.5, 'price_kwh': 1.0, 'unmet_tolerance': 2.0,
                 'mode_deadband_pct': 5.0, 'stages': [{'version': plugin.config['versionName'], 'start': 0}]}
        row = versionNpvRow(plugin.cur, plugin.config, parms, SETTINGS, None, [])
        evaluation = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert row['npv'] == pytest.approx(penaltySplit(evaluation, {}, parms)[2])
        assert row['npv'] == pytest.approx(evaluation['npv']['npv'])  # no customer results: no comfort violations
        assert row['split']['penalties'] == 0 and row['economics']['terms'] and 1 in {int(k) for k in row['state']}
        # a comfort violation of 100 Kh a year costs 50 € a year over the period
        violated = penaltySplit(evaluation, {7: (100.0, 0.0)}, parms)
        assert violated[0] == pytest.approx(50.0) and violated[2] > row['npv']

        saveVersionNpv(plugin.config, dict(parms, scenario_name='base'), row)
        assert loadVersionNpv(plugin.config)['row']['npv'] == pytest.approx(row['npv'])
        page = versionNpvReport(plugin.cur, plugin.config).html()
        for text in ('Net present value of the version – report', 'Economic scenario', 'Price curves heat and cold', 'Pipes in use',
                     'Net present value per part [€]', 'Net present value: equations', 'Net present value: calculation per iteration',
                     'Investment per pipe and surface [€]', 'Comfort violations', 'Price of a degree hour [€/Kh]'):
            assert text in page, text
        assert 'Iteration 0' not in page and 'The sum of the terms differs' not in page
        assert os.path.basename(writeReport(plugin.cur, plugin.config, 'npv')).startswith('net_present_value_')
        # economic-scenario-ui D5: a deleted scenario is named, the saved terms are still shown
        saveVersionNpv(plugin.config, dict(parms, scenario=999999, scenario_name='gone'), row)
        page = versionNpvReport(plugin.cur, plugin.config).html()
        assert 'deleted scenario (ID 999999)' in page and 'Net present value: calculation per iteration' in page
        saveVersionNpv(plugin.config, dict(parms, scenario_name='base'), row)

        dlg = VersionNpvDialog(plugin)
        try:
            # the inputs of the last calculation, its parts in the table
            assert dlg.spin_price_kh.value() == pytest.approx(0.5) and dlg.combo_scenario.currentData() == base_id(plugin)
            assert dlg.btn_report.isEnabled() and dlg.table_result.rowCount() >= 2
            assert dlg.text_info.toPlainText() and 'version_npv_info' not in dlg.text_info.toPlainText()
            assert dlg.calculate()
            wait_until(lambda: dlg.btn_calculate.isEnabled(), 120, lambda: dlg.log_edit.toPlainText())
            assert 'Error' not in dlg.log_edit.toPlainText(), dlg.log_edit.toPlainText()
            # the dialog takes the project's modelling settings and price profiles, as a run of the cost optimization
            from districts.utility_functions.files import loadModellingSettings
            settings = dict(loadModellingSettings(plugin.plugin_dir, plugin.config), mode_deadband_pct=parms['mode_deadband_pct'])
            prices = os.path.join(plugin.config['pathProjects'] + plugin.config['projectName'], 'prices')
            expected = versionNpvRow(plugin.cur, plugin.config, dlg.parameters(), settings, prices, dlg.requiredEntries())
            assert loadVersionNpv(plugin.config)['row']['npv'] == pytest.approx(expected['npv'])
        finally:
            dlg.close()

    def test_heating_and_cooling_from_the_plants(self, cost, monkeypatch):
        """a low-temperature year: the plant puts heat into the network in the first half, takes it out in the second;
        the same pipe losses are a heat cost in the heating hours and a cold credit in the cooling hours (D23)"""
        plugin = cost.plugin
        # the template has no energy plant: one with the supply 1 and the return 2
        monkeypatch.setattr('districts.utility_functions.network_economics.plantConnections',
                            lambda cur, schema: [{'conn_seq': 1, 'type': 1, 'temp': 70}, {'conn_seq': 2, 'type': 2, 'temp': 40}])
        v = plugin.config['versionName']
        synthetic_results(plugin, 8760)
        heating_only = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert heating_only['modes']['1/2']['source'] == 'template' and heating_only['costs']['cold_losses'] == 0
        srid = loadProjectConfig(plugin.config)['srid']
        plugin.cur.execute("""
CREATE TABLE "{v}"."energy_plant_s_temp$1_1_1_2" (LIKE "{v}"."energy_plant_s_temp$1_1_1_1" INCLUDING ALL);
INSERT INTO "{v}"."energy_plant_s_temp$1_1_1_2" (fid, time, "$temp")
    SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', CASE WHEN h < 4380 THEN 40 ELSE 90 END FROM generate_series(0, 8759) h;
CREATE TABLE "{v}"."energy_plant_s_mdot$1_1_1_1" (id serial, fid integer, time timestamp, geom geometry(PointZ,{srid}), "$mdot" numeric);
INSERT INTO "{v}"."energy_plant_s_mdot$1_1_1_1" (fid, time, "$mdot") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', 1 FROM generate_series(0, 8759) h;
CREATE TABLE "{v}"."energy_plant_s_mdot$1_1_1_2" (LIKE "{v}"."energy_plant_s_mdot$1_1_1_1" INCLUDING ALL);
INSERT INTO "{v}"."energy_plant_s_mdot$1_1_1_2" (fid, time, "$mdot") SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', -1 FROM generate_series(0, 8759) h;
""".format(v=v, srid=srid))  # nosec B608
        try:
            both = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
            modes = both['modes']['1/2']
            assert modes['source'] == 'plants'
            assert modes['heat_h'] == pytest.approx(4380, abs=2) and modes['cold_h'] == pytest.approx(4380, abs=2)
            assert both['energy']['heat_kwh'] == pytest.approx(heating_only['energy']['heat_kwh'] / 2, rel=0.2)
            assert both['costs']['heat_losses'] < heating_only['costs']['heat_losses']
            # losses of a cooling network are a gain for it: a credit at the cold price
            assert both['costs']['cold_losses'] < 0
            # both pipes (70 / 40 °C) are warmer than the ground: everything is given off, nothing taken up
            e = both['energy']
            assert e['heat_out_kwh'] == pytest.approx(e['heat_kwh']) and e['heat_in_kwh'] == pytest.approx(0, abs=1e-6)
            assert e['cold_out_kwh'] == pytest.approx(e['cold_kwh']) and e['cold_out_eur'] == pytest.approx(both['costs']['cold_losses'])
        finally:
            plugin.cur.execute('DROP TABLE IF EXISTS "{v}"."energy_plant_s_temp$1_1_1_2", "{v}"."energy_plant_s_mdot$1_1_1_1", '
                               '"{v}"."energy_plant_s_mdot$1_1_1_2";'.format(v=v))  # nosec B608

    def test_upgrade_of_an_old_project(self, cost):
        plugin = cost.plugin
        plugin.cur.execute("""UPDATE public.pipes SET costs = 77 WHERE id = 1;
            ALTER TABLE public.pipes DROP COLUMN maintenance_pct, DROP COLUMN lifetime_a, DROP COLUMN p_max_bar, DROP COLUMN example;
            DROP TABLE public.economic_scenarios, public.price_groups, public.price_levels, public.price_curves, public.trench_costs, public.component_costs, public.component_cost_points;
            ALTER TABLE "{}".streets DROP COLUMN surface;
            ALTER TABLE public.pipe_bundle_types ADD COLUMN invest_costs numeric, ADD COLUMN operation_costs numeric;""".format(plugin.config['versionName']))  # nosec B608
        upgradeVersionDB(plugin.cur, plugin.config)
        upgradeVersionDB(plugin.cur, plugin.config)  # a second load changes nothing
        plugin.cur.execute('SELECT costs, example, maintenance_pct FROM public.pipes WHERE id = 1;')
        row = plugin.cur.fetchone()
        assert (float(row['costs']), row['example'], row['maintenance_pct']) == (77.0, False, None)
        plugin.cur.execute("SELECT count(*) AS n FROM public.economic_scenarios WHERE name = 'base';")
        assert plugin.cur.fetchone()['n'] == 1
        plugin.cur.execute("SELECT count(*) AS n FROM information_schema.columns WHERE table_schema = %s AND table_name = 'streets' AND column_name = 'surface';",
                           (plugin.config['versionName'],))
        assert plugin.cur.fetchone()['n'] == 1
        # the unused costs of the pipe bundles are removed
        plugin.cur.execute("SELECT count(*) AS n FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'pipe_bundle_types' "
                           "AND column_name IN ('invest_costs', 'operation_costs');")
        assert plugin.cur.fetchone()['n'] == 0

    def test_npv_from_the_plant_energy(self, cost, monkeypatch):
        """with energy results the NPV contains the plant energy per carrier instead of the priced pipe losses; without
        them the price curves apply (plant-energy-costs D5)"""
        plugin = cost.plugin
        v = plugin.config['versionName']
        monkeypatch.setattr('districts.utility_functions.network_economics.plantConnections',
                            lambda cur, schema: [{'conn_seq': 1, 'type': 1, 'temp': 70}, {'conn_seq': 2, 'type': 2, 'temp': 40}])
        synthetic_results(plugin, 8760)
        plugin.cur.execute("UPDATE public.price_groups SET start_price = 0.08 WHERE cost_group = 'fuel';")
        srid = loadProjectConfig(plugin.config)['srid']
        plugin.cur.execute("""
DROP TABLE IF EXISTS "{v}".energy_plant_s_energy;
CREATE TABLE "{v}".energy_plant_s_energy (id serial, fid integer, component text, carrier text, time timestamp, geom geometry(PointZ,{srid}), "$energy" numeric);
INSERT INTO "{v}".energy_plant_s_energy (fid, component, carrier, time, "$energy")
    SELECT 1, 'BOIL1CIRC', 'fuel', timestamp '2026-01-01' + h * interval '1 hour', 100000 FROM generate_series(0, 8759) h;
""".format(v=v, srid=srid))  # nosec B608
        try:
            evaluation = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
            basis = evaluation['energy_basis']
            assert basis and basis['costs']['kwh']['plant_energy']['fuel'] == pytest.approx(876000, rel=1e-3)
            assert evaluation['by_carrier']['plant_energy']['fuel'] == pytest.approx(876000 * 0.08, rel=1e-3)
            split = evaluation['npv']['split']
            assert split['plant_energy'] > 0 and split['heat_losses'] == 0 and split['cold_losses'] == 0
            # the losses are still priced for information (curves: no plant heat flows in these results)
            assert basis['losses']['heat'] > 0 and basis['curve_hours'] > 0
            # the network report names the basis and the plant's energy
            labels = [row[0] for row in economicsRows(evaluation)]
            assert tr_msg('Basis of the net present value') in labels and any(label.startswith(tr_msg('Plant') + ' 1') for label in labels)
            # no fuel price: the bought energy would be free, so the losses are priced with the curves (cost-sensitivity D10)
            plugin.cur.execute("UPDATE public.price_groups SET start_price = NULL WHERE cost_group = 'fuel';")
            unpriced = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
            assert unpriced['energy_basis']['fallback'] == ['fuel'] and unpriced['by_carrier'] is None
            assert unpriced['npv']['split']['heat_losses'] > 0 and unpriced['npv']['split']['plant_energy'] == 0
            assert any('no price for' in str(row[1]) for row in economicsRows(unpriced))
        finally:
            plugin.cur.execute("UPDATE public.price_groups SET start_price = 0.10 WHERE cost_group = 'fuel';")
            plugin.cur.execute('DROP TABLE IF EXISTS "{}".energy_plant_s_energy;'.format(v))  # nosec B608
        fallback = evaluateVersion(plugin.cur, plugin.config, base_id(plugin), SETTINGS)
        assert fallback['energy_basis'] is None and fallback['npv']['split']['heat_losses'] > 0

    def test_upgrade_adds_carrier_groups_and_boundary(self, cost):
        """a scenario from before change plant-energy-costs gets fuel and purchased heat without a price, the columns
        system_boundary and marginal_threshold_pct (default 5)"""
        plugin = cost.plugin
        plugin.cur.execute("""DELETE FROM public.price_groups WHERE cost_group IN ('fuel', 'purchased_heat');
            ALTER TABLE public.economic_scenarios DROP COLUMN system_boundary, DROP COLUMN marginal_threshold_pct;""")
        upgradeVersionDB(plugin.cur, plugin.config)
        upgradeVersionDB(plugin.cur, plugin.config)
        plugin.cur.execute("""SELECT s.id, s.system_boundary, s.marginal_threshold_pct, g.cost_group, g.start_price FROM public.economic_scenarios s
            JOIN public.price_groups g ON g.scenario_id = s.id AND g.cost_group IN ('fuel', 'purchased_heat') ORDER BY s.id, g.cost_group;""")
        rows = plugin.cur.fetchall()
        scenarios = {row['id'] for row in rows}
        assert scenarios and len(rows) == 2 * len(scenarios)
        assert all(row['start_price'] is None and row['system_boundary'] is None and float(row['marginal_threshold_pct']) == 5 for row in rows)

    def test_pump_columns_moved_into_the_components(self, cost):
        """economic-scenario-ui D4: a scenario with the former pump columns gets a pumps row with their values, the
        columns are dropped, the pump item of the NPV is the same as with the columns"""
        from districts.utility_functions.economic_data import componentCost, pumpCosts
        plugin = cost.plugin
        plugin.cur.execute("""DELETE FROM public.component_costs;
            ALTER TABLE public.economic_scenarios ADD COLUMN pump_costs_eur7kw numeric, ADD COLUMN pump_maintenance_pct numeric, ADD COLUMN pump_lifetime_a numeric;
            UPDATE public.economic_scenarios SET pump_costs_eur7kw = 500, pump_maintenance_pct = 2.5, pump_lifetime_a = 15;""")
        upgradeVersionDB(plugin.cur, plugin.config)
        upgradeVersionDB(plugin.cur, plugin.config)
        plugin.cur.execute("SELECT count(*) AS n FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'economic_scenarios' "
                           "AND column_name LIKE 'pump%%';")
        assert plugin.cur.fetchone()['n'] == 0
        pumps = pumpCosts(loadScenario(plugin.cur, base_id(plugin)))
        assert (pumps['a_eur'], pumps['b_eur'], pumps['n_exp'], pumps['maintenance_pct'], pumps['lifetime_a']) == (0.0, 500.0, 1.0, 2.5, 15.0)
        assert componentCost(pumps, 5.5) == pytest.approx(5.5 * 500)
        plugin.cur.execute('SELECT count(*) AS n FROM public.economic_scenarios s WHERE NOT EXISTS '
                           "(SELECT 1 FROM public.component_costs c WHERE c.scenario_id = s.id AND c.component = 'pumps');")
        assert plugin.cur.fetchone()['n'] == 0

    def test_new_copy_delete_and_active_scenario(self, cost):
        """economic-scenario-ui D2, D5: a new scenario has the example values, a copy its components and is not active,
        the last scenario cannot be deleted, deleting the active one makes the first remaining one active"""
        from districts.utility_functions.economic_data import (
            activeScenario, copyScenario as copy_scenario, createScenario, deleteScenario, scenarioName, setActiveScenario,
        )
        plugin = cost.plugin
        cur = plugin.cur
        # an old project without an active scenario: the first one
        cur.execute('UPDATE public.economic_scenarios SET active = false;')
        upgradeVersionDB(cur, plugin.config)
        cur.execute('SELECT min(id) AS id FROM public.economic_scenarios;')
        first = cur.fetchone()['id']
        assert activeScenario(cur) == first
        new = createScenario(cur, 'new one')
        scenario = loadScenario(cur, new)
        assert float(scenario['groups']['fuel']['start_price']) == 0.10 and scenario['curves'] and scenario['trench']
        assert scenario['components']['pumps']['b_eur'] == 500.0
        setActiveScenario(cur, new)
        assert activeScenario(cur) == new
        copy = copy_scenario(cur, new, 'copy of new')
        assert loadScenario(cur, copy)['components']['pumps']['b_eur'] == 500.0 and activeScenario(cur) == new
        deleteScenario(cur, new)
        assert scenarioName(cur, new) is None and activeScenario(cur) == first
        cur.execute('SELECT count(*) AS n FROM public.component_costs WHERE scenario_id = %s;', (new,))
        assert cur.fetchone()['n'] == 0
        cur.execute('SELECT id FROM public.economic_scenarios WHERE id <> %s;', (copy,))
        for row in cur.fetchall():
            deleteScenario(cur, row['id'])
        with pytest.raises(ValueError):
            deleteScenario(cur, copy)
        assert activeScenario(cur) == copy
        # the other tests of the class use the scenario 'base'
        cur.execute("UPDATE public.economic_scenarios SET name = 'base' WHERE id = %s;", (copy,))

    def test_component_items_and_overrides(self, cost):
        """component-costs D1-D3: the component list detected from the project's templates; two customers with the default
        substation (QRat 10 kW: 500 €/kW of the KWW breakpoints) are 2 x 5000 €; an override of one customer replaces its
        cost; the ideal boiler has no size without simulated results; the component list dialog shows the entries"""
        from districts.component_list_dialog import ComponentListDialog
        from districts.utility_functions.component_costs import componentItems
        from districts.utility_functions.component_list import loadComponentList
        plugin = cost.plugin
        cur, v = plugin.cur, plugin.config['versionName']
        srid = loadProjectConfig(plugin.config)['srid']
        cur.execute('DELETE FROM "{v}".customers; DELETE FROM "{v}".energy_plants;'.format(v=v))  # nosec B608
        cur.execute("""INSERT INTO "{v}".customers (geom, template) VALUES (ST_SetSRID(ST_MakePoint(0, 0, 0), {s}), 1), (ST_SetSRID(ST_MakePoint(10, 0, 0), {s}), 1)
            RETURNING id;""".format(v=v, s=srid))  # nosec B608
        cids = [row['id'] for row in cur.fetchall()]
        cur.execute('INSERT INTO "{v}".energy_plants (geom, template) VALUES (ST_SetSRID(ST_MakePoint(5, 5, 0), {s}), 1);'.format(v=v, s=srid))  # nosec B608
        scenario = loadScenario(cur, base_id(plugin))
        items, summary = componentItems(cur, plugin.config, scenario, lambda table: [table], [])
        names = {e['name'] for e in loadComponentList(plugin.config)['entries']}
        assert 'customer_1_simplified_consumer_hx_substation' in names and 'energy_plant_1_ideal_heat_source_BOIL1CIRC' in names
        hx = next(s for s in summary if s['name'] == 'customer_1_simplified_consumer_hx_substation')
        assert hx['features'] == 2 and hx['sizes'] == [10.0, 10.0] and hx['investment'] == pytest.approx(10000.0)
        assert items[('component', hx['name'])]['feature_costs'] == {str(cids[0]): pytest.approx(5000.0), str(cids[1]): pytest.approx(5000.0)}
        boiler = next(s for s in summary if s['type'] == 'boiler')
        assert boiler['no_size'] == 1 and ('component', boiler['name']) not in items
        cur.execute('INSERT INTO public.component_cost_overrides (scenario_id, component_name, feature_id, investment_eur) VALUES (%s, %s, %s, 10);',
                    (base_id(plugin), hx['name'], cids[0]))
        _, summary = componentItems(cur, plugin.config, loadScenario(cur, base_id(plugin)), lambda table: [table], [])
        hx = next(s for s in summary if s['name'] == hx['name'])
        assert hx['investment'] == pytest.approx(5010.0) and hx['overridden'] == 1
        cur.execute('DELETE FROM public.component_cost_overrides;')
        # the parameter mapping sizes each customer's substation (QRat = id * 1000 W, i.e. id kW)
        cur.execute("""INSERT INTO public.model_parms (type, parm_name, model_name, mapping_expression, macro_name, mapping_direction)
            VALUES (1, 'QRat', 'hx_substation', '"id" * 1000', ':FEATURE', '-->') RETURNING id;""")
        mapping = cur.fetchone()['id']
        _, summary = componentItems(cur, plugin.config, loadScenario(cur, base_id(plugin)), lambda table: [table], [])
        cur.execute('DELETE FROM public.model_parms WHERE id = %s;', (mapping,))
        assert next(s for s in summary if s['name'] == hx['name'])['sizes'] == [float(cid) for cid in cids]
        dlg = ComponentListDialog(plugin.config, cur)
        try:
            assert dlg.table.rowCount() == len(loadComponentList(plugin.config)['entries'])
        finally:
            dlg.close()
        cur.execute('DELETE FROM "{v}".customers; DELETE FROM "{v}".energy_plants;'.format(v=v))  # nosec B608

    def test_scenario_dialog(self, cost, monkeypatch):
        """economic-scenario-ui D1, D3, D6: the dialog shows the active scenario; saving a tab changes only the shown
        scenario's rows; the residual value checkbox; a switch with unsaved changes asks (cancel stays, yes saves);
        choosing a scenario makes it active; the report's scenario selection follows it"""
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QMessageBox
        from districts.economic_scenarios_dialog import EconomicScenariosDialog
        from districts.utility_functions.economic_data import activeScenario, copyScenario as copy_scenario
        from districts.utility_functions.reports import fillScenarioCombo
        plugin = cost.plugin
        cur = plugin.cur
        a = base_id(plugin)
        cur.execute('SELECT interest_pct FROM public.economic_scenarios WHERE id = %s;', (a,))
        interest = cur.fetchone()['interest_pct']
        b = copy_scenario(cur, a, 'other')
        dlg = EconomicScenariosDialog(plugin)
        try:
            assert dlg.scenario_id == activeScenario(cur) == a
            assert dlg.trench.table.rowCount() == 2 and dlg.prices.table.columnCount() == 4  # no scenario column
            dlg.trench.table.selectRow(0)
            dlg.trench.removeRows()
            dlg.check_residual.setChecked(False)
            assert dlg.save()
            cur.execute('SELECT scenario_id, count(*) AS n FROM public.trench_costs WHERE scenario_id IN (%s, %s) GROUP BY scenario_id;', (a, b))
            assert {row['scenario_id']: row['n'] for row in cur.fetchall()} == {a: 1, b: 2}
            cur.execute('SELECT residual_value FROM public.economic_scenarios WHERE id = %s;', (a,))
            assert cur.fetchone()['residual_value'] is False
            # unsaved change, switch, cancel: stays on a
            dlg.spin_interest.setValue(7.0)
            monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Cancel)
            dlg.combo_scenario.setCurrentIndex(dlg.combo_scenario.findData(b))
            assert dlg.scenario_id == a and dlg.combo_scenario.currentData() == a
            # yes: saved, then b is shown and active
            monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
            dlg.combo_scenario.setCurrentIndex(dlg.combo_scenario.findData(b))
            assert dlg.scenario_id == b and activeScenario(cur) == b
            cur.execute('SELECT interest_pct FROM public.economic_scenarios WHERE id = %s;', (a,))
            assert float(cur.fetchone()['interest_pct']) == 7.0
            # a wrong number refuses without writing
            dlg.prices.table.item(0, 1).setText('abc')
            monkeypatch.setattr(QMessageBox, 'warning', lambda *args, **kwargs: None)
            assert not dlg.save()
            dlg.prices.load(b)
            # the report's scenario selection starts on the active scenario
            from districts.ida_rv_dialog import NetworkReportDialog
            report = NetworkReportDialog(plugin.plugin_dir)
            fillScenarioCombo(cur, report.combo_scenario)
            assert report.combo_scenario.currentData() == b
            # the component dialog: a row per type, names translated, a description saved unchanged when not edited
            from districts.utility_functions.economic_data import BASE_COMPONENTS
            dlg.components()
            table = dlg.dlg_components.components
            assert table.table.rowCount() == len(BASE_COMPONENTS)
            keys = [table.table.item(k, 0).data(Qt.ItemDataRole.UserRole)[0] for k in range(table.table.rowCount())]
            pumps = keys.index('pumps')  # the rows are ordered by ID, which a copy does not keep in type order
            assert table.table.item(pumps, 0).text() == tr_msg('pumps') and not table.table.item(pumps, 0).flags() & Qt.ItemFlag.ItemIsEditable
            table.table.item(pumps, 5).setText('600')  # b
            assert dlg.dlg_components.save()
            cur.execute("SELECT component, b_eur, description FROM public.component_costs WHERE scenario_id = %s AND component = 'pumps';", (b,))
            row = cur.fetchone()
            # the stored (English) description, not its translation shown in the table
            from districts.utility_functions.economic_data import MOVED_PUMPS
            assert row['component'] == 'pumps' and float(row['b_eur']) == 600 and row['description'] in (MOVED_PUMPS, BASE_COMPONENTS[0]['description'])
            # the breakpoints of the selected type (economic-scenario-ui D4)
            table.table.selectRow(keys.index('heat_pump_air'))
            points = dlg.dlg_components.points
            assert points.table.rowCount() == 5 and points.fixed == {'component': 'heat_pump_air'}
            points.table.item(0, 1).setText('2000')
            assert dlg.dlg_components.save()
            cur.execute("SELECT eur_per_unit FROM public.component_cost_points WHERE scenario_id = %s AND component = 'heat_pump_air' AND size = 5;", (b,))
            assert float(cur.fetchone()['eur_per_unit']) == 2000
            cur.execute("SELECT count(*) AS n FROM public.component_cost_points WHERE scenario_id = %s AND component = 'heat_pump_air';", (a,))
            assert cur.fetchone()['n'] in (0, 5)  # the other scenario untouched (a project from before the points has none)
            dlg.dlg_components.close()
        finally:
            dlg.form_dirty = False
            dlg.close()
        from districts.utility_functions.economic_data import deleteScenario, setActiveScenario
        setActiveScenario(cur, a)
        deleteScenario(cur, b)
        cur.execute('UPDATE public.economic_scenarios SET interest_pct = %s, residual_value = true WHERE id = %s;', (interest, a))

    def test_report_page_and_dialog(self, cost):
        """the Economics page of the network report and the scenario selection in its dialog"""
        from qgis.core import QgsPrintLayout, QgsProject
        from qgis.PyQt.QtGui import QFont
        from districts.ida_rv_dialog import NetworkReportDialog
        from districts.utility_functions.reports import addTablePage, fillScenarioCombo
        plugin = cost.plugin
        layout = QgsPrintLayout(QgsProject.instance())
        layout.initializeDefaults()
        pages = layout.pageCollection().pageCount()
        rows = [[tr_msg('Scenario'), 'base'], [tr_msg('Net present value'), "1'000 €"]]
        assert addTablePage(layout, tr_msg('Economics'), rows, QFont('Arial', 18), QFont('Arial', 10), QFont('Arial', 10)) == pages + 1
        dlg = NetworkReportDialog(plugin.plugin_dir)
        assert not dlg.checkBox_economics.isChecked()
        fillScenarioCombo(plugin.cur, dlg.combo_scenario)
        assert dlg.combo_scenario.findText('base') >= 0
