# coding=utf-8
"""Plant concepts and boundary sources on a project from the template db_default_values (OpenSpec change plant-concepts):
the boundary columns of an old project, a plant invoked with the latest run as boundary (its wrapper bound to a
SOURCE-FILE, the .prn with the wrapper's sign), the dialog "Boundary sources", the concept dialog's templates and
parameters, the detection of a concept's template.

    python -m pytest test/test_plant_concepts_db.py -v -s   (--keep-projects)
"""
import datetime
import os
from types import SimpleNamespace

import pytest

from districts.ida_ph import addBaseVersion
from districts.ida_ph_dialog import IDA_Districts_NameDialog
from districts.utility_functions.files import loadProjectConfig
from districts.utility_functions.translations import tr

from .conftest import wait
from .test_workflow import DB_DEFAULTS, create_project, delete_project, project_name_for

pytestmark = [pytest.mark.e2e]


@pytest.fixture(scope='class')
def pc(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('concepts'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def plant_connections(plugin, fid):
    from districts.utility_functions.feature_boundaries import featureConnections
    return featureConnections(plugin.cur, plugin.config, 'energy_plant', fid)


@pytest.mark.incremental
class TestPlantConceptsDb:
    def test_create_project(self, pc, errors):
        plugin = pc.plugin
        create_project(plugin, errors, pc.project_name, DB_DEFAULTS)
        # the template db_default_values has no version yet
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        assert plugin.config['versionName'] == 'base1'
        cur, v = plugin.cur, plugin.config['versionName']
        srid = loadProjectConfig(plugin.config)['srid']
        cur.execute('DELETE FROM "{v}".energy_plants;'.format(v=v))  # nosec B608
        cur.execute('INSERT INTO "{v}".energy_plants (geom, template) VALUES (ST_SetSRID(ST_MakePoint(5, 5, 0), {s}), 1) RETURNING id;'.format(v=v, s=srid))  # nosec B608
        pc.fid = cur.fetchone()['id']

    def test_boundary_columns_of_an_old_project(self, pc):
        """spec: an old project gets the source 'constant' on every connection"""
        from districts.utility_functions.feature_boundaries import ensureBoundaryColumns
        cur = pc.plugin.cur
        cur.execute('ALTER TABLE public.connections DROP COLUMN IF EXISTS boundary_mode, DROP COLUMN IF EXISTS boundary_file, '
                    'DROP COLUMN IF EXISTS boundary_col_flow, DROP COLUMN IF EXISTS boundary_col_temp;')
        ensureBoundaryColumns(cur)
        cur.execute('SELECT DISTINCT boundary_mode FROM public.connections;')
        assert [row['boundary_mode'] for row in cur.fetchall()] == ['constant']

    def test_plant_invoked_with_the_latest_run(self, pc):
        """spec: a run's series per connection in a generated .prn (the mass flow with the wrapper's sign), the wrapper
        bound to it, the model's period set to the run's"""
        from districts.utility_functions.feature_boundaries import (
            applyBoundarySources, connectionIdent, invokedWrapperPath, readModel, simulationPeriod,
        )
        from districts.utility_functions.invoke import invokeOneFeature
        plugin = pc.plugin
        cur, v = plugin.cur, plugin.config['versionName']
        conns = plant_connections(plugin, pc.fid)
        for conn in conns:
            ident = connectionIdent(conn)
            sign = 1 if conn['type'] in (1, 3, 5, 7, 9) else -1
            for kind, column, value in (('mdot', '$mdot', 2.0 * sign), ('temp', '$temp', 70.0 if sign > 0 else 40.0)):
                table = 'energy_plant_s_{}${}'.format(kind, ident)
                cur.execute('DROP TABLE IF EXISTS "{v}"."{t}"; CREATE TABLE "{v}"."{t}" (fid integer, time timestamp, "{c}" numeric);'.format(v=v, t=table, c=column))  # nosec B608
                cur.execute('INSERT INTO "{v}"."{t}" SELECT %s, timestamp \'2026-01-01\' + h * interval \'1 hour\', %s FROM generate_series(0, 24) h;'.format(v=v, t=table),  # nosec B608
                            (pc.fid, value))
        invokeOneFeature(False, str(pc.fid), cur, plugin.config, 'energy_plant', False)
        period = {'startup': (datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 2)), 'calc': (datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 2))}
        files = applyBoundarySources(cur, plugin.config, 'energy_plant', pc.fid, force_run=True, period=period)
        assert set(files) == {connectionIdent(c) for c in conns}
        wrapper, folder, name = invokedWrapperPath(plugin.config, 'energy_plant', pc.fid)
        text, crlf = readModel(wrapper)
        assert crlf  # as the plugin writes models; IDA refuses bare LF line ends
        assert 'SOURCE-CONSTANT' not in text and text.count('"sf-macro"') >= 2 * len(conns)
        assert readModel(os.path.join(folder, name, 'sf-macro.idm'))[0].count('(SOURCE-FILE ') == len(conns)
        assert simulationPeriod(text)['calc'] == period['calc']
        supply = next(c for c in conns if c['type'] in (1, 3, 5, 7, 9))
        with open(files[connectionIdent(supply)]) as handle:
            first = handle.readline().split()
        assert float(first[0]) == 0.0 and float(first[1]) == -2.0 and float(first[2]) == 70.0
        # a version without results of a connection: refused with the reason
        cur.execute('DROP TABLE "{}"."energy_plant_s_temp${}";'.format(v, connectionIdent(supply)))  # nosec B608
        invokeOneFeature(False, str(pc.fid), cur, plugin.config, 'energy_plant', False)
        from districts.utility_functions.feature_boundaries import BoundaryError
        with pytest.raises(BoundaryError, match='simulate the network first'):
            applyBoundarySources(cur, plugin.config, 'energy_plant', pc.fid, force_run=True, period=period)

    def test_boundary_sources_dialog(self, pc, tmp_path):
        """spec: the columns offered from the file's header; saved with the file and both column names"""
        from districts.boundary_sources_dialog import COL_FILE, COL_FLOW, COL_MODE, COL_TEMP, BoundarySourcesDialog
        plugin = pc.plugin
        source = tmp_path / 'measured.prn'
        source.write_text('# time m_ret T_ret\n0 1 40\n24 1 40\n')
        dlg = BoundarySourcesDialog(plugin.conn, plugin.cur, plugin.config['pathProjects'] + plugin.config['projectName'])
        dlg.table.cellWidget(0, COL_MODE).setCurrentIndex(dlg.table.cellWidget(0, COL_MODE).findData('file'))
        assert dlg.problems()  # a file row without a file
        dlg.table.cellWidget(0, COL_FILE).label.setText(str(source))
        dlg.fillColumns(0)
        flow = dlg.table.cellWidget(0, COL_FLOW)
        assert [flow.itemText(k) for k in range(flow.count())] == ['m_ret', 'T_ret']
        dlg.table.cellWidget(0, COL_TEMP).setCurrentText('T_ret')
        conn_id = int(dlg.table.item(0, 0).text())
        dlg.save()
        plugin.cur.execute('SELECT boundary_mode, boundary_file, boundary_col_flow, boundary_col_temp FROM public.connections WHERE id = %s;', (conn_id,))
        row = plugin.cur.fetchone()
        assert (row['boundary_mode'], row['boundary_col_flow'], row['boundary_col_temp']) == ('file', 'm_ret', 'T_ret')
        assert os.path.samefile(row['boundary_file'], str(source))
        plugin.cur.execute("UPDATE public.connections SET boundary_mode = 'constant', boundary_file = NULL, boundary_col_flow = NULL, boundary_col_temp = NULL;")

    def test_concept_dialog_and_detection(self, pc):
        """spec: only templates offering every connection of the plant; the concept with its plant and template; the
        template's entries detected and marked as used only by concepts"""
        from districts.plant_concepts_dialog import COL_TEMPLATE, COL_USE, PlantConceptDialog
        from districts.utility_functions.component_list import loadComponentList
        from districts.utility_functions.plant_concepts import detectConceptTemplates, fittingTemplates, newConcept, templateLayouts
        plugin = pc.plugin
        cur = plugin.cur
        layouts = templateLayouts(cur)
        fits, reasons = fittingTemplates(layouts[1], layouts)
        other = next((t for t in sorted(fits) if t != 1), None)
        dlg = PlantConceptDialog(cur, plugin.config, newConcept('heat pump'))
        assert dlg.problem() == 'Choose at least one plant to replace.' or 'plant' in dlg.problem()
        row = next(r for r in range(dlg.table.rowCount()) if dlg.rowPlant(r) == pc.fid)
        combo = dlg.table.cellWidget(row, COL_TEMPLATE)
        for template, missing in reasons.items():
            assert not combo.model().item(combo.findData(template)).isEnabled()
        dlg.table.cellWidget(row, COL_USE).setChecked(True)
        if other is not None:
            combo.setCurrentIndex(combo.findData(other))
        assert dlg.problem() is None
        concept = dlg.concept()
        assert concept['features'][0]['id'] == pc.fid and concept['features'][0]['template'] == (other or 1)
        if other is not None:
            detectConceptTemplates(cur, plugin.config, [concept])
            cur.execute('SELECT template_name FROM public.energy_plant_templates WHERE template = %s;', (other,))
            folder = '{}_{}'.format(other, cur.fetchone()['template_name'])
            entries = [e for e in loadComponentList(plugin.config)['entries'] if e['template'] == folder]
            assert all(e.get('concept_only') for e in entries)
        pc.concept = concept

    def test_validation_version_of_a_concept(self, pc):
        """spec: the validation version holds the concept's templates and its parameter values, which an invoke uses"""
        from districts.utility_functions.plant_concepts import applyConcept, loadFeatureParameters
        plugin = pc.plugin
        cur, v = plugin.cur, plugin.config['versionName']
        feature = dict(pc.concept['features'][0], parameters={'Boiler.PNOM': 1.5})
        applyConcept(cur, plugin.config, dict(pc.concept, features=[feature]))
        cur.execute('SELECT template FROM "{}".energy_plants WHERE id = %s;'.format(v), (pc.fid,))  # nosec B608
        assert cur.fetchone()['template'] == feature['template']
        assert loadFeatureParameters(plugin.config) == {('energy_plant', pc.fid): {':FEATURE': {'Boiler': {'PNOM': 1.5}}}}
