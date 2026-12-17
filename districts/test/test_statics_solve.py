# coding=utf-8
"""Statics of rigid steel pipes (OpenSpec change statics-steel-solver) on a project from the template heating_network:
upgrade of an old version and project, calculation and result tables, result state, refusal of an out-of-date model,
cancel, skipped non-rigid lines, child version, the button with its background task.

    python -m pytest test/test_statics_solve.py -v -s   (--keep-projects)
"""
import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from districts.upgrade import upgradeVersionDB
from districts.utility_functions import statics_checks as sc, statics_db, statics_solve_db as ssd

from .test_workflow import HEATING, create_project, delete_project, project_name_for

pytestmark = [pytest.mark.e2e]


@pytest.fixture(scope='class')
def solve(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('statics_solve'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def one(plugin, sql, args=None):
    plugin.cur.execute(sql, args)
    return plugin.cur.fetchone()


def count(plugin, table, version=None):
    return one(plugin, 'SELECT count(*) AS n FROM "{}".{};'.format(version or plugin.config['versionName'], table))['n']  # nosec B608


def rows(plugin, sql, args=None):
    plugin.cur.execute(sql, args)
    return plugin.cur.fetchall()


@contextmanager
def flexible_line(plugin, v):
    """An end line on a tee with an isopex H-63 bundle (series, ratings and p_max_bar from the template), the model
    rebuilt; afterwards the old bundle and model again (statics-plastic-flexible)."""
    lid = one(plugin, """SELECT jc.lid FROM "{0}".junction_connections jc GROUP BY jc.lid
        HAVING count(*) = 1 ORDER BY jc.lid LIMIT 1;""".format(v))['lid']  # nosec B608
    old_bundle = one(plugin, 'SELECT pipe_bundle_type_id AS b FROM "{}".lines WHERE id = %s;'.format(v), (lid,))['b']  # nosec B608
    pex = one(plugin, "SELECT id FROM public.pipes WHERE name = 'isoplus isopex H-63';")['id']
    bundle = one(plugin, "INSERT INTO public.pipe_bundle_types (description) VALUES ('test isopex') RETURNING id;")['id']
    plugin.cur.execute("""INSERT INTO public.bundle_pipes (pipe_bundle_type_id, sequence, pipe_id, x, y, ambient)
        SELECT %s, sequence, %s, x, y, ambient FROM public.bundle_pipes WHERE pipe_bundle_type_id = %s;""", (bundle, pex, old_bundle))
    plugin.cur.execute('UPDATE "{}".lines SET pipe_bundle_type_id = %s WHERE id = %s;'.format(v), (bundle, lid))  # nosec B608
    try:
        statics_db.buildModel(plugin.cur, v)
        yield lid
    finally:
        plugin.cur.execute('UPDATE "{}".lines SET pipe_bundle_type_id = %s WHERE id = %s;'.format(v), (old_bundle, lid))  # nosec B608
        plugin.cur.execute('DELETE FROM public.bundle_pipes WHERE pipe_bundle_type_id = %s;', (bundle,))
        plugin.cur.execute('DELETE FROM public.pipe_bundle_types WHERE id = %s;', (bundle,))
        statics_db.buildModel(plugin.cur, v)


def coarseSolver(plugin):
    """Longer elements and load increments than the defaults: the same checks and findings in a sixth of the time
    (a calculation of the template takes about 5 min with the defaults)."""
    plugin.cur.execute("UPDATE public.statics_parameters SET value = 3 WHERE key = 'element_length_m';")
    plugin.cur.execute("UPDATE public.statics_parameters SET value = 30 WHERE key = 'load_increment_k';")


def calculate(state, **kw):
    result = ssd.calculate(state.plugin.cur, state.plugin.config['versionName'], **kw)
    if result is not None:
        ssd.writeResults(state.plugin.cur, state.plugin.config['versionName'], result)
    return result


@pytest.mark.incremental
class TestStaticsSolve:
    def test_create_project(self, solve, errors):
        create_project(solve.plugin, errors, solve.project_name, HEATING)
        solve.version = solve.plugin.config['versionName']
        assert count(solve.plugin, 'lines') > 0
        #statics-assumptions: a project created from the template starts with the template's statics parameters
        #(staticsParameters.json), every other key with its default
        params, sources = statics_db.readParameters(solve.plugin.cur, with_sources=True)
        assert (params['design_temperature_c'], params['laying_method'], params['fatigue_operation'], params['tee_type']) == (70, 0, 1, 2)
        assert 'heating_network' in sources['design_temperature_c'] and sources['tee_type'].startswith(sc.TO_CONFIRM)
        assert params['building_ends'] == 1 and params['design_pressure_bar'] == 16 and params['end_max_movement_mm'] is None
        #a value of the user survives the next load
        solve.plugin.cur.execute("UPDATE public.statics_parameters SET value = 95 WHERE key = 'design_temperature_c';")
        upgradeVersionDB(solve.plugin.cur, solve.plugin.config)
        assert statics_db.readParameters(solve.plugin.cur)['design_temperature_c'] == 95
        rows_ = ssd.runAssumptions(solve.plugin.cur, solve.version)
        assert rows_['simulated'] is False and (rows_['section_overrides'], rows_['point_overrides']) == (0, 0)
        texts = dict((r[0], r[1]) for r in rows_['rows'])
        assert texts[statics_db.parameterLabel('design_temperature_c')].startswith('95 ')
        assert texts[statics_db.parameterLabel('tee_type')] == dict(statics_db.parameterChoices()['tee_type'])['2']

    def test_old_version_and_project_upgraded(self, solve):
        plugin, v = solve.plugin, solve.version
        #statics-assumptions: the kind check from before the kind free_end
        plugin.cur.execute('ALTER TABLE "{}".statics_points DROP CONSTRAINT statics_points_kind_check;'.format(v))  # nosec B608
        plugin.cur.execute("""ALTER TABLE "{}".statics_points ADD CONSTRAINT statics_points_kind_check
            CHECK (kind IN ('fixed_point','compensator','one_time_compensator','valve','bend'));""".format(v))  # nosec B608
        plugin.cur.execute("""INSERT INTO "{}".statics_points (geom, kind, note) VALUES (NULL, 'fixed_point', 'old');""".format(v))  # nosec B608
        #the state before this change: no result tables, no new override columns, parameters without source
        for table in statics_db.RESULT_TABLES:
            plugin.cur.execute('DROP TABLE IF EXISTS "{}".{};'.format(v, table))  # nosec B608
        for table, columns in statics_db.ADDED_COLUMNS.items():
            plugin.cur.execute('ALTER TABLE IF EXISTS "{}".{} {};'.format(v, table, ', '.join('DROP COLUMN IF EXISTS ' + c for c in columns)))  # nosec B608
        plugin.cur.execute("INSERT INTO \"{}\".statics_sections (geom, cover_m) VALUES (NULL, 0.7);".format(v))  # nosec B608
        plugin.cur.execute("DELETE FROM public.statics_parameters WHERE key NOT IN ('bend_ignore_deg', 'kink_max_deg', "
                           "'bend_radius_factor', 'elastic_radius_factor', 'merge_distance_m', 'snap_tolerance_m');")
        plugin.cur.execute("ALTER TABLE public.statics_parameters DROP COLUMN IF EXISTS source;")
        plugin.cur.execute("ALTER TABLE public.statics_parameters ALTER COLUMN value SET NOT NULL;")
        #a key of statics-steel-solver that EN 13941-1 replaced (statics-en13941)
        plugin.cur.execute("INSERT INTO public.statics_parameters (key, value) VALUES ('lateral_slip_m', 0.02);")
        upgradeVersionDB(plugin.cur, plugin.config)
        for table in statics_db.RESULT_TABLES:
            assert count(plugin, table) == 0
        old = one(plugin, 'SELECT * FROM "{}".statics_sections WHERE cover_m = 0.7;'.format(v))  # nosec B608
        assert old['design_temperature_c'] is None and 'prestressed_legs' in old
        params, sources = statics_db.readParameters(plugin.cur, with_sources=True)
        assert params['friction_max'] == 0.4 and params['gamma_pressure'] == 1.25 and params['sand_dense_upper'] == 1
        assert sources['friction_min'].startswith('EN 13941-1:2019+A1:2021') and sources['kink_max_deg']
        assert one(plugin, "SELECT count(*) AS n FROM public.statics_parameters WHERE key = ANY(%s);",
                   (list(sc.OBSOLETE_PARAMETERS),))['n'] == 0
        assert params['fatigue_service_life_a'] == 30 and 'Table 14' in sources['fatigue_service_life_a']
        #statics-plastic-flexible: three keys, one without a value until the user confirms it
        assert params['transition_min_rigid_m'] == 2.5 and 'p. 12' in sources['transition_min_rigid_m']
        assert params['flex_free_end_angle_deg'] == 30 and sources['flex_free_end_angle_deg'] == 'plugin assumption'
        assert params['transition_max_movement_mm'] is None and sources['transition_max_movement_mm'].startswith(sc.TO_CONFIRM)
        assert 'statics_result_flexible' in statics_db.RESULT_TABLES
        assert 'project_class' in old
        plugin.cur.execute('DELETE FROM "{}".statics_sections WHERE cover_m = 0.7;'.format(v))  # nosec B608
        #statics-assumptions: four keys with their defaults, the kind free_end allowed, the old row unchanged
        assert (params['laying_method'], params['fatigue_operation'], params['building_ends']) == (1, 0, 1)
        assert params['end_max_movement_mm'] is None and sources['end_max_movement_mm'].startswith(sc.TO_CONFIRM)
        assert 'Table 14 Note 1' in sources['fatigue_operation']
        plugin.cur.execute("""INSERT INTO "{}".statics_points (geom, kind, note) VALUES (NULL, 'free_end', 'new');""".format(v))  # nosec B608
        kinds = {r['note']: r['kind'] for r in rows(plugin, 'SELECT kind, note FROM "{}".statics_points;'.format(v))}  # nosec B608
        assert kinds == {'old': 'fixed_point', 'new': 'free_end'}
        with pytest.raises(Exception):
            plugin.cur.execute("""INSERT INTO "{}".statics_points (geom, kind) VALUES (NULL, 'anchor');""".format(v))  # nosec B608
        plugin.cur.execute('DELETE FROM "{}".statics_points;'.format(v))  # nosec B608
        upgradeVersionDB(plugin.cur, plugin.config)
        assert one(plugin, """SELECT count(*) AS n FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace WHERE n.nspname = %s AND t.relname = 'statics_points'
            AND pg_get_constraintdef(c.oid) LIKE %s;""", (v, '%free\\_end%'))['n'] == 1
        #result tables of statics-en13941: the fatigue columns are added at load (statics-fatigue)
        fatigue_columns = statics_db.ADDED_COLUMNS['statics_result_elements']
        plugin.cur.execute('ALTER TABLE "{}".statics_result_elements {};'.format(v, ', '.join('DROP COLUMN ' + c for c in fatigue_columns)))  # nosec B608
        upgradeVersionDB(plugin.cur, plugin.config)
        cols = {r['column_name'] for r in rows(plugin, """SELECT column_name FROM information_schema.columns
            WHERE table_schema = %s AND table_name = 'statics_result_elements';""", (v,))}
        assert set(fatigue_columns) <= cols

    def test_refused_without_model(self, solve):
        with pytest.raises(ssd.Refused):
            calculate(solve)
        assert ssd.resultState(solve.plugin.cur, solve.version) == statics_db.STATE_MISSING

    def test_calculate(self, solve):
        plugin, v = solve.plugin, solve.version
        coarseSolver(plugin)
        statics_db.buildModel(plugin.cur, v)
        result = calculate(solve)
        summary = result['summary']
        assert summary['members'] > 0 and summary['elements'] > 0 and not summary['not_converged']
        assert summary['fatigue_checked'] is True
        timing = summary['timing']
        print('statics timing', timing)
        assert timing['fatigue_s'] < 0.1 * timing['total_s']
        #no simulation results in the template: every line takes the upper end of Table 14 (statics-fatigue F2)
        assert summary['fatigue']['lines'] and all(f['source'] == 'table14_upper' for f in summary['fatigue']['lines'].values())
        #statics-assumptions: the line type of the section reaches the check (the template has customer pipes as house
        #connections and distribution pipes); the line ends at buildings are held and none moves
        by_type: dict = {}
        for f in summary['fatigue']['lines'].values():
            by_type.setdefault(f['line_type'], set()).add(f['cycles'])
        assert by_type['customer_pipe'] == {2500.0} and by_type['distribution_pipe'] == {500.0}
        ends = summary['building_ends']
        assert ends['mode'] == 'held' and ends['held'] > 0 and ends['free'] == 0 and ends['largest_force']['kn'] > 0
        assert 'end_movement' not in summary['findings_by_rule']
        held = one(plugin, """SELECT max(greatest(abs(ux_mm), abs(uy_mm), abs(uz_mm))) AS u FROM "{}".statics_result_nodes
            WHERE model_node_id = %s;""".format(v), (ends['largest_force']['model_node_id'],))  # nosec B608
        assert float(held['u']) < 1e-6
        assert summary['assumptions'] == {'section_overrides': 0, 'point_overrides': 0, 'simulated': False}
        solve.held_ends = ends['held']
        fat = one(plugin, """SELECT count(*) FILTER (WHERE friction_case IN ('mu_min', 'mu_max')) AS chars,
            count(fatigue_utilisation) FILTER (WHERE friction_case IN ('mu_min', 'mu_max')) AS filled,
            count(fatigue_utilisation) FILTER (WHERE friction_case = 'mu_max_design') AS design,
            count(*) FILTER (WHERE fatigue_curve = 'butt_weld') AS butt FROM "{}".statics_result_elements;""".format(v))  # nosec B608
        assert fat['filled'] == fat['chars'] > 0 and fat['design'] == 0 and fat['butt'] > 0
        details = ssd.formatReport(summary, result['findings'])[1]
        assert 'B1' in details and 'Table 14' in details
        assert count(plugin, 'statics_result_elements') == summary['elements']
        assert count(plugin, 'statics_result_nodes') > 0
        run = ssd.lastRun(plugin.cur, v)
        assert run['status'] == 'ok' and run['parameters']['gamma_m']['source'].startswith('EN 13941-1:2019+A1:2021')
        assert summary['standard'] == 'EN 13941-1:2019+A1:2021'
        assert sum(len(v) for v in summary['project_classes'].values()) > 0
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT
        #three runs (lower characteristic, upper factored, upper characteristic) and three load steps; the EN
        #checks on the factored run, the manufacturer check (isoplus DRE/DRD) on the characteristic one
        cases = one(plugin, """SELECT count(DISTINCT friction_case) AS c, count(DISTINCT load_step) AS s,
            count(utilisation) FILTER (WHERE friction_case = 'mu_max_design') AS u,
            count(utilisation) FILTER (WHERE friction_case = 'mu_max') AS p FROM "{}".statics_result_elements;""".format(v))  # nosec B608
        assert (cases['c'], cases['s']) == (3, 3) and cases['u'] > 0 and cases['p'] > 0
        rules = summary['findings_by_rule']
        assert all(isinstance(n, int) for n in rules.values())
        solve.rules = dict(rules)
        solve.elements = summary['elements']

    def test_simulated_cycles(self, solve):
        """statics-fatigue F1: the rainflow count of a temperature table, scaled to a year; as a period week with
        the weight of periods.json. Sequence 9 belongs to no pipe, so the other results stay as they are."""
        plugin, v = solve.plugin, solve.version
        plugin.cur.execute("""CREATE TABLE "{0}"."line_s_temp$9" (id serial, fid integer, time timestamp, segment integer, "$temp" numeric);
            INSERT INTO "{0}"."line_s_temp$9" (fid, time, segment, "$temp")
            SELECT 1, timestamp '2026-01-01' + h * interval '1 hour', s, CASE WHEN h % 24 < 12 THEN 90 ELSE 50 + 10 * s END
            FROM generate_series(0, 239) h, generate_series(1, 2) s;""".format(v))  # nosec B608
        try:
            #ten days of a daily cycle: segment 1 swings 30 K (90/60) and governs, segment 2 20 K (90/70); 240 samples
            #stand for 240 h
            per_year = ssd.simulatedCycles(plugin.cur, v)[(1, 9)]
            assert per_year == pytest.approx(9.5 * (30 / 110) ** 4 * 8760 / 240, rel=0.01)
            plugin.cur.execute('ALTER TABLE "{0}"."line_s_temp$9" RENAME TO "line_s_temp$9_period1";'.format(v))  # nosec B608
            weighted = ssd.simulatedCycles(plugin.cur, v, {'hours': [[1, h, 10.0] for h in range(240)]})[(1, 9)]
            assert weighted == pytest.approx(9.5 * (30 / 110) ** 4 * 2400 / 240, rel=0.01)
        finally:
            plugin.cur.execute('DROP TABLE IF EXISTS "{0}"."line_s_temp$9", "{0}"."line_s_temp$9_period1";'.format(v))  # nosec B608

    def test_out_of_date_and_refused(self, solve):
        plugin, v = solve.plugin, solve.version
        lid = one(plugin, 'SELECT id FROM "{}".lines ORDER BY id LIMIT 1;'.format(v))['id']  # nosec B608
        plugin.cur.execute('UPDATE "{}".lines SET geom = ST_Translate(geom, 0.01, 0, 0) WHERE id = %s;'.format(v), (lid,))  # nosec B608
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_OUT_OF_DATE
        with pytest.raises(ssd.Refused):
            calculate(solve)
        plugin.cur.execute('UPDATE "{}".lines SET geom = ST_Translate(geom, -0.01, 0, 0) WHERE id = %s;'.format(v), (lid,))  # nosec B608
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT

    def test_solver_parameter_puts_results_out_of_date(self, solve):
        plugin, v = solve.plugin, solve.version
        plugin.cur.execute("UPDATE public.statics_parameters SET value = 0.35 WHERE key = 'friction_max';")
        assert statics_db.modelState(plugin.cur, v) == statics_db.STATE_CURRENT
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_OUT_OF_DATE
        plugin.cur.execute("UPDATE public.statics_parameters SET value = 0.40 WHERE key = 'friction_max';")
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT

    def test_building_ends_free(self, solve):
        """statics-assumptions: the project frees the line ends at buildings; the model stays current, the result goes
        out of date, and every free end is reported with its movement (no limit: a warning without a verdict)"""
        plugin, v = solve.plugin, solve.version
        plugin.cur.execute("UPDATE public.statics_parameters SET value = 0 WHERE key = 'building_ends';")
        try:
            assert statics_db.modelState(plugin.cur, v) == statics_db.STATE_CURRENT
            assert ssd.resultState(plugin.cur, v) == statics_db.STATE_OUT_OF_DATE
            result = ssd.calculate(plugin.cur, v)
            ends = result['summary']['building_ends']
            assert ends['mode'] == 'free' and ends['held'] == 0 and ends['free'] == solve.held_ends and ends['largest_force'] is None
            found = [f for f in result['findings'] if f['rule'] == 'end_movement']
            assert len(found) == ends['free'] and all(f['severity'] == 'warning' for f in found)
            assert max(e['axial_mm'] for e in ends['free_ends']) > 1.0
        finally:
            plugin.cur.execute("UPDATE public.statics_parameters SET value = 1 WHERE key = 'building_ends';")
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT

    def test_cancel_keeps_results(self, solve):
        plugin, v = solve.plugin, solve.version
        before = ssd.lastRun(plugin.cur, v)['run_at']
        assert calculate(solve, cancelled=lambda: True) is None
        assert ssd.lastRun(plugin.cur, v)['run_at'] == before
        assert count(plugin, 'statics_result_elements') == solve.elements

    def test_non_rigid_line_checked(self, solve):
        plugin, v = solve.plugin, solve.version
        data = ssd.readInputs(plugin.cur, v)
        #the line with most junction connections becomes a flexible pipe: checked (statics-flexible), not skipped
        lid = one(plugin, 'SELECT lid FROM "{}".junction_connections GROUP BY lid ORDER BY count(*) DESC, lid LIMIT 1;'.format(v))['lid']  # nosec B608
        for p in data['pipes']:
            if p['line_id'] == lid:
                p['system_type'] = 'flexible_plastic'
        problem = ssd.buildProblem(data)
        assert lid not in problem['skipped']
        assert all(m['line_id'] != lid for m in problem['members'])
        assert {p['line_id'] for p in problem['flexible']} == {lid}
        assert problem['transitions'] and not any(f['rule'] == 'connection_not_calculated' for f in problem['findings'])

    def test_flexible_line_calculated(self, solve):
        plugin, v = solve.plugin, solve.version
        with flexible_line(plugin, v) as lid:
            result = calculate(solve)
            summary = result['summary']
            assert lid not in {s['line_id'] for s in summary['skipped_lines']}
            flex = rows(plugin, 'SELECT * FROM "{}".statics_result_flexible;'.format(v))  # nosec B608
            assert flex and {r['line_id'] for r in flex} == {lid}
            assert all(r['system_type'] == 'flexible_plastic' and r['geom'] is not None for r in flex)
            #isopex H: 95 degC peak; without simulation results the design temperature (120) fails it and the lifetime
            assert all(r['governing_check'] for r in flex)
            assert all(float(r['p_max_bar']) == 6.0 for r in flex)
            rules = {r['rule'] for r in rows(plugin, 'SELECT rule FROM "{}".statics_result_findings;'.format(v))}  # nosec B608
            assert 'transition_movement' in rules and 'connection_not_calculated' not in rules
            assert 'flex_temperature_peak' in rules
            #every finding has a location now
            assert one(plugin, 'SELECT count(*) AS n FROM "{}".statics_result_findings WHERE geom IS NULL;'.format(v))['n'] == 0  # nosec B608
            assert summary['flexible']['pipes'] == len(flex) and summary['flexible']['transitions']
            details = ssd.formatReport(summary, result['findings'])[1]
            assert 'ISO 13760' in details and 'transition_max_movement_mm' in details
        #no calculation of the restored model: test_button_runs_the_task calculates it

    def test_button_runs_the_task(self, solve, errors):
        import time
        from qgis.PyQt.QtCore import QCoreApplication
        plugin, v = solve.plugin, solve.version
        #the result tables restart their ids at every run: compare the time
        before = ssd.lastRun(plugin.cur, v)['run_at']
        plugin.calculateStatics()
        progress = plugin.dlg_staticsProgress
        #the window only offers the calculation and the report of the stored results; Start runs the task
        assert progress.isVisible() and getattr(plugin, 'statics_task', None) is None
        assert progress.btn_report.isVisible() and v in progress.label_step.text()
        progress.btn_start.click()
        task = plugin.statics_task
        assert task is not None
        #the task runs in the task manager's thread; finished() needs the event loop of the main thread
        #monotonic: the runner's clock jumps by minutes when the VM's time sync catches up
        deadline = time.monotonic() + 600
        while plugin.statics_task is not None and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.05)
        assert plugin.statics_task is None
        assert task.error is None and task.refused is None, task.error or task.refused
        errors.check()
        assert ssd.lastRun(plugin.cur, v)['run_at'] > before
        #the progress dialog named every step and shows the summary with the report button at the end
        logged = [progress.list_steps.item(i).text() for i in range(progress.list_steps.count())]
        assert any(s.startswith(('Part 1 of', 'Teil 1 von')) for s in logged), logged
        assert any(s.startswith(('Writing the results', 'Ergebnisse schreiben')) for s in logged), logged
        assert progress.isVisible() and progress.bar.value() == 100
        assert progress.btn_report.isVisible() and not progress.btn_background.isVisible()
        text = progress.label_detail.text().lower()
        assert 'fatigue' in text or 'ermüdung' in text
        progress.btn_cancel.click()
        assert not progress.isVisible()

    def test_report(self, solve):
        from districts.utility_functions.iteration_report import writeReport
        plugin = solve.plugin
        path = writeReport(plugin.cur, plugin.config, 'statics')
        with open(path, encoding='utf-8') as f:
            page = f.read()
        os.remove(path)
        #sections and translated names, no rule codes in the tables
        for title in ('Overview', 'Line ends at buildings', 'Rigid steel pipes', 'Findings', 'Expansion pads', 'Parameters'):
            assert '>{}</h'.format(title) in page, title
        #statics-assumptions: the assumptions with the texts of their choices and their sources
        for text in ('<th>Assumption</th>', 'conventional laying', 'unknown or fluctuating', '>held<', 'Largest axial force on a held end'):
            assert text in page, text
        assert '<td>a1_membrane</td>' not in page and '<td>product_axial_stress</td>' not in page

    def test_child_version(self, solve):
        from districts.utility_functions.hydraulic_balancing import createChildVersion
        plugin, v = solve.plugin, solve.version
        child = v + '_c'
        createChildVersion(plugin.cur, plugin.config, plugin.plugin_dir, child, 'statics child')
        for table in statics_db.RESULT_TABLES:
            assert count(plugin, table, child) == count(plugin, table), table
