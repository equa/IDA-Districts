# coding=utf-8
"""Plant concepts end to end (OpenSpec change plant-concepts, task 5.1) on a project from the template
network_extension (skipped without it): its heat source burns fuel in a boiler (BOIL1CIRC, efficiency 0.9). The
concept puts that plant on a second template, a copy of the heat source with efficiency 0.98: the samples hold no heat
pump plant, and a template with another efficiency takes the same path (another template, its own components and
bought energy). A cost optimization over three representative one-day weeks gives the base run; the estimate varies
the fuel price ±50 % (two price variants and the base) with the concept checked; one (concept, variant) pair is then
simulated with the network in a validation version.

    python -m pytest test/test_plant_concepts_run.py -v -s   (DISTRICTS_TEST_DYNOPT_TIMEOUT=7200 [s], --keep-projects)
"""
import os
import shutil
from types import SimpleNamespace

import pytest

from districts.utility_functions.sensor_signals import copyTemplateSensors

from .conftest import wait, wait_until
from .test_dynamic_optimization import TIMEOUT, create_dynopt_project, skip_without_template
from .test_workflow import delete_project, project_name_for

pytestmark = [pytest.mark.e2e, pytest.mark.ida]

SOURCE, TARGET = (1, 'ideal_heat_source'), (3, 'efficient_boiler')
CONCEPT = 'efficient boiler'


@pytest.fixture(scope='class')
def pcr(request, districts_plugin, errors):
    skip_without_template(districts_plugin)
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('conceptrun'))
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def copy_template(plugin, source, target, replace):
    """a plant template of the project copied under another number and name, with text replaced in its models"""
    from districts.utility_functions.feature_boundaries import readModel, writeModel
    folder = os.path.join(plugin.config['pathProjects'] + plugin.config['projectName'], 'energy_plant_templates')
    old, new = '{}_{}'.format(*source), '{}_{}'.format(*target)
    shutil.copytree(os.path.join(folder, old), os.path.join(folder, new))
    for name in os.listdir(folder):
        if name.startswith(old + '.'):
            shutil.copy(os.path.join(folder, name), os.path.join(folder, new + name[len(old):]))
    for root, _, names in os.walk(os.path.join(folder, new)):
        for name in names:
            if name.startswith(old):
                os.rename(os.path.join(root, name), os.path.join(root, new + name[len(old):]))
    changed = 0
    for root, _, names in list(os.walk(os.path.join(folder, new))) + [(folder, None, [n for n in os.listdir(folder) if n.startswith(new + '.')])]:
        for name in names:
            if not name.endswith(('.idm', '.idc')):
                continue
            path = os.path.join(root, name)
            text, crlf = readModel(path)
            edited = text.replace('"{}"'.format(old), '"{}"'.format(new))
            for a, b in replace.items():
                changed += edited.count(a)
                edited = edited.replace(a, b)
            writeModel(path, edited, crlf)
    assert changed, 'nothing replaced in the copy of {}'.format(old)
    cur = plugin.cur
    cur.execute('SELECT conn_bundle_type, description FROM public.energy_plant_templates WHERE template = %s;', (source[0],))
    row = cur.fetchone()
    cur.execute("""INSERT INTO public.energy_plant_templates (id, template, template_name, conn_bundle_type, description)
        VALUES ((SELECT coalesce(max(id), 0) + 1 FROM public.energy_plant_templates), %s, %s, %s, %s);""",
                (target[0], target[1], row['conn_bundle_type'], row['description']))
    # as the template dialog's 'save as': the copy's controller reads the same network sensor as the original
    copyTemplateSensors(cur, 2, source[0], target[0])


def concept_pair(variant):
    """as the dialog offers a (concept, variant) pair"""
    return '{} — {}'.format(CONCEPT, variant)


@pytest.mark.incremental
class TestPlantConceptsRun:
    def test_project_template_and_concept(self, pcr, errors):
        """spec: only templates offering every connection of the plant; the concept's template detected into the lists"""
        from districts.utility_functions.economic_data import examplePipeCosts
        from districts.utility_functions.energy_use import loadEnergyList
        from districts.utility_functions.plant_concepts import (
            conceptFeature, detectConceptTemplates, fittingTemplates, newConcept, plantTemplates, saveConcepts, templateLayouts,
        )
        plugin = pcr.plugin
        create_dynopt_project(plugin, errors, pcr.project_name)
        cur = plugin.cur
        cur.execute('SELECT id, innerpipediameter FROM public.pipes;')
        for row in cur.fetchall():
            cur.execute('UPDATE public.pipes SET costs = %s, maintenance_pct = 1, lifetime_a = 40, p_max_bar = 16 WHERE id = %s;',
                        (examplePipeCosts(round(float(row['innerpipediameter']) * 1000)), row['id']))
        copy_template(plugin, SOURCE, TARGET, {'(:PAR :N ETAPRIMARY :V 0.9)': '(:PAR :N ETAPRIMARY :V 0.98)'})
        layouts = templateLayouts(cur)
        fits, _ = fittingTemplates(layouts[SOURCE[0]], layouts)
        assert TARGET[0] in fits
        pcr.fid = next(fid for fid, template in plantTemplates(cur, plugin.config['versionName']).items() if template == SOURCE[0])
        concept = newConcept(CONCEPT)
        concept['features'] = [conceptFeature(pcr.fid, TARGET[0])]
        detectConceptTemplates(cur, plugin.config, [concept])
        saveConcepts(plugin.config, [concept])
        folder = '{}_{}'.format(*TARGET)
        entries = [e for e in loadEnergyList(plugin.config)['entries'] if e['template'] == folder]
        assert entries and all(e.get('concept_only') for e in entries), entries
        assert {e['carrier'] for e in entries} == {'fuel'}

    def test_cost_optimization_over_periods(self, pcr, errors):
        """the base run of the estimate: one iteration over three representative one-day weeks"""
        plugin = pcr.plugin
        plugin.showCostOptimization()
        dlg = plugin.dlg_costOptimization
        periods = dlg.periods
        wait_until(lambda: periods.ready, 120, 'choosing the weeks')
        periods.spin_days.setValue(1)
        periods.spin_startup.setValue(1)
        periods.chooseWeeks()
        wait_until(lambda: periods.ready, 120, 'choosing the weeks')
        dlg.spin_iter.setValue(1)
        dlg.edit_version.setText(plugin.config['versionName'] + '_co')
        dlg.btn_start.click()
        wait_until(lambda: not dlg.process_running, TIMEOUT, lambda: 'still running:\n' + dlg.log_edit.toPlainText()[-3000:])
        wait(500)
        log = dlg.log_edit.toPlainText()
        print('\n' + log)
        errors.check()
        assert dlg.progress.value() == 100, log
        pcr.base = plugin.config['versionName']
        assert pcr.base.endswith('_co')

    def test_estimate_with_the_concept(self, pcr, errors, monkeypatch):
        """spec: the concept simulated standalone per period of the base run, not flagged (same supply temperature and
        heat), valued under the base and both price variants against the base design; a more efficient boiler has the
        lower NPV and gains more at the higher fuel price; table and report section"""
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QMessageBox
        from districts.utility_functions.iteration_report import writeReport
        from districts.utility_functions.sensitivity import loadAnalysis
        from districts.sensitivity_widget import BASE_CONCEPT
        plugin = pcr.plugin
        monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
        dlg = plugin.dlg_costOptimization
        widget = dlg.sensitivity
        widget.fill()
        widget.concepts.reload()
        assert [c['name'] for _, c in widget.concepts.checkedConcepts()] == [CONCEPT], widget.concepts.problems
        keys = [widget.table.item(k, 0).data(Qt.ItemDataRole.UserRole) for k in range(widget.table.rowCount())]
        assert widget.combo_mode.currentData() == 'estimate'
        assert 'price:fuel' in keys, keys
        row = keys.index('price:fuel')
        widget.table.item(row, 0).setCheckState(Qt.CheckState.Checked)
        widget.table.item(row, 5).setText('-50')
        widget.table.item(row, 6).setText('50')
        widget.startAnalysis()
        wait_until(lambda: widget.run is not None and not widget.run.active and not dlg.process_running, TIMEOUT,
                   lambda: 'still running:\n' + dlg.log_edit.toPlainText()[-3000:])
        wait(500)
        errors.check()
        log = dlg.log_edit.toPlainText()
        print('\n' + log)
        analysis = loadAnalysis(plugin.config)
        assert analysis and [c['name'] for c in analysis.get('concepts', [])] == [CONCEPT], log
        check = analysis['concepts'][0]['check']
        assert not check['missing'] and not check['flag'], check
        npvs = {v['name']: v['result']['concepts'] for v in analysis['variants']}
        assert set(npvs) == {'base', 'price:fuel -', 'price:fuel +'}, log
        gain = {name: values[BASE_CONCEPT] - values[CONCEPT] for name, values in npvs.items()}
        assert all(g > 0 for g in gain.values()), gain
        assert gain['price:fuel -'] < gain['base'] < gain['price:fuel +'], gain
        results = dlg.sensitivity_results
        assert results.box_concepts.isVisibleTo(results) and results.table_concepts.rowCount() == 2
        assert results.btn_validate_concept.isEnabled()
        with open(writeReport(plugin.cur, plugin.config, 'cost'), encoding='utf-8') as f:
            page = f.read()
        assert 'Plant concepts' in page and CONCEPT in page
        pcr.analysis = analysis

    def test_validation_of_a_pair(self, pcr, errors, monkeypatch):
        """spec: the pair simulated with the network in <version>_v1 with the concept's template, the base version
        loaded again, the estimated against the simulated NPV saved, shown in the report"""
        from qgis.PyQt.QtWidgets import QInputDialog, QMessageBox
        from districts.utility_functions.iteration_report import writeReport
        from districts.utility_functions.plant_concepts import plantTemplates
        from districts.utility_functions.sensitivity import loadAnalysis
        plugin = pcr.plugin
        dlg = plugin.dlg_costOptimization
        pair = concept_pair('price:fuel +')
        offered = []

        def choose(parent, title, label, items, *args):
            offered.extend(items)
            return pair, True
        monkeypatch.setattr(QInputDialog, 'getItem', choose)
        monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
        dlg.sensitivity_results.validateConcept()
        assert pair in offered and len(offered) == 3
        wait_until(lambda: not dlg.sensitivity.run.active and not dlg.process_running, TIMEOUT,
                   lambda: 'still running:\n' + dlg.log_edit.toPlainText()[-3000:])
        wait(500)
        errors.check()
        log = dlg.log_edit.toPlainText()
        print('\n' + log)
        assert plugin.config['versionName'] == pcr.base, log
        version = pcr.base + '_v1'
        assert plantTemplates(plugin.cur, version)[pcr.fid] == TARGET[0]
        assert plantTemplates(plugin.cur, pcr.base)[pcr.fid] == SOURCE[0]
        checks = loadAnalysis(plugin.config).get('concept_validations') or []
        assert len(checks) == 1, log
        check = checks[0]
        assert (check['concept'], check['variant'], check['version']) == (CONCEPT, 'price:fuel +', version)
        assert check['npv_estimate'] is not None and abs(check['error_pct']) < 5.0, check
        with open(writeReport(plugin.cur, plugin.config, 'cost'), encoding='utf-8') as f:
            assert 'Concepts simulated with the network' in f.read()
