# coding=utf-8
"""Result layers and results dialog of the pipe statics (OpenSpec change statics-result-layers): SQL of the envelope
and the step views, styling classes, view names and pad sums without DB; on a project from the template
heating_network the layer group, one envelope feature per element, the step view, the dialog's lists, the zoom, the
out-of-date marker, the removal at version load and a version without results.

    python -m pytest test/test_statics_result_layers.py -v -s   (--keep-projects)
"""
from types import SimpleNamespace

import pytest
from qgis.core import QgsExpression, QgsProject

from districts.utility_functions import statics_db, statics_result_layers as srl, statics_solve_db as ssd
from districts.utility_functions.translations import tr_msg

from .test_workflow import HEATING, create_project, delete_project, project_name_for


# ---------------------------------------------------------------- without DB
def test_views():
    views = ssd.resultViews()
    assert views[0] == ssd.VIEW_ENVELOPE and len(views) == 10
    assert ('heat_up', 'mu_max_design') in views and ('reheat', 'mu_min') in views


def test_envelope_sql_takes_the_highest_utilisation():
    sql = ssd.elementsSql('base1')
    assert 'DISTINCT ON (model_pipe_id, carrier, ST_AsEWKB(geom))' in sql
    #the id breaks ties, so the layer and the lists pick the same row of an element
    assert sql.endswith('utilisation DESC NULLS LAST, id')
    assert '"base1".statics_result_elements' in sql


def test_step_view_sql_filters_step_and_case():
    sql = ssd.elementsSql('base1', ('heat_up', 'mu_max_design'))
    assert "load_step = 'heat_up' AND friction_case = 'mu_max_design'" in sql and 'DISTINCT' not in sql
    assert "pad_thickness_mm > 0 AND load_step = 'cooling'" in ssd.padsSql('base1', ('cooling', 'mu_min'))


def test_fatigue_sql_ignores_the_view_and_needs_cycles():
    sql = ssd.fatigueSql('base1')
    assert 'fatigue_cycles IS NOT NULL' in sql and sql.endswith('fatigue_utilisation DESC NULLS LAST, id')


@pytest.mark.parametrize('view', [('heat_up', "mu_max'; DROP TABLE x; --"), ('melt', 'mu_min'), ('heat_up',)])
def test_unknown_view_refused(view):
    with pytest.raises(ValueError):
        ssd.elementsSql('base1', view)


def test_schema_with_quote_refused():
    with pytest.raises(ValueError):
        ssd.findingsSql('base1"; DROP SCHEMA public; --')


def _matches(expression, value):
    #the value in place of the field: no QgsFields, whose type enums differ between Qt5 and Qt6
    return bool(QgsExpression(expression.replace('"utilisation"', 'NULL' if value is None else repr(value))).evaluate())


@pytest.mark.parametrize('value, label', [(0.3, '≤ 0.5'), (0.5, '≤ 0.5'), (0.6, '0.5 – 0.8'), (0.95, '0.8 – 1.0'),
                                          (1.2, '> 1.0'), (None, None)])
def test_utilisation_classes(value, label):
    classes = srl.utilisationClasses('utilisation')
    assert [c[1] for c in classes][-1] == 'ELSE' and classes[-1][2] == srl.NO_VERDICT_COLOR
    hits = [c[0] for c in classes[:-1] if _matches(c[1], value)]
    #no verdict: no class matches, the grey ELSE rule draws it
    assert hits == ([label] if label else [])


def test_renderers():
    renderer = srl.utilisationRenderer('fatigue_utilisation')
    rules = renderer.rootRule().children()
    assert len(rules) == 5 and rules[-1].isElse() and 'fatigue_utilisation' in rules[0].filterExpression()
    assert len(srl.padRenderer().rootRule().children()) == 3
    assert {c.value() for c in srl.findingsRenderer().categories()} == {'error', 'warning'}


def test_layer_names_state_the_view():
    assert srl.layerName(srl.ELEMENTS) != srl.layerName(srl.ELEMENTS, ('heat_up', 'mu_max_design'))
    assert srl.viewLabel(('heat_up', 'mu_max_design')) in srl.layerName(srl.PADS, ('heat_up', 'mu_max_design'))
    #fatigue and findings do not follow the view
    assert srl.layerName(srl.FATIGUE) == srl.layerName(srl.FATIGUE, ('reheat', 'mu_max'))
    assert srl.groupName(statics_db.STATE_OUT_OF_DATE) != srl.groupName(statics_db.STATE_CURRENT)


def test_pad_sums():
    rows = [{'thickness_mm': 40.0, 'length_m': 2.0}, {'thickness_mm': 80.0, 'length_m': 1.0}, {'thickness_mm': 40.0, 'length_m': 3.0}]
    assert ssd.padSums(rows) == [(40.0, 5.0), (80.0, 1.0)]


def test_every_rule_has_a_name():
    import inspect
    import re
    source = inspect.getsource(ssd.findingText)
    rules = set(re.findall(r"'([a-z0-9_]+)': tr_msg", source)) | set(re.findall(r"rule == '([a-z0-9_]+)'", source))
    assert len(rules) > 30
    names = ssd.ruleLabels()
    assert not rules - set(names), sorted(rules - set(names))
    #every check that can govern an element or a flexible row, too
    assert {'product_axial_stress', 'c2_global_buckling', 'flex_lifetime', 'flex_axial_stress'} <= set(names)
    assert ssd.ruleLabel('unknown_rule') == 'unknown_rule' and ssd.ruleLabel(None) == ''


def test_translated_fields(qgis_app):
    from qgis.core import QgsFeature, QgsVectorLayer
    layer = QgsVectorLayer('PointZ?field=id:integer&field=rule:string&field=severity:string&field=load_step:string'
                           '&field=utilisation:double&field=other:string', 'findings', 'memory')
    srl.translateFields(layer)
    fields = layer.fields()
    assert layer.attributeDisplayName(fields.indexOf('utilisation')) == tr_msg('utilisation')
    assert layer.attributeDisplayName(fields.indexOf('other')) == 'other'
    setup = layer.editorWidgetSetup(fields.indexOf('rule'))
    assert setup.type() == 'ValueMap'
    #the label shows the rule's name, not its code
    feature = QgsFeature(fields)
    feature.setAttributes([1, 'kink_angle', 'error', 'heat_up', 0.5, ''])
    srl.ruleLabels(layer)
    from qgis.core import QgsExpressionContext, QgsExpressionContextUtils
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    context.setFeature(feature)
    assert QgsExpression(layer.labeling().settings().fieldName).evaluate(context) == ssd.ruleLabel('kink_angle')
    assert layer.labeling().settings().isExpression


# ---------------------------------------------------------------- e2e
@pytest.fixture(scope='class')
def results(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, project_name=project_name_for('statics_results'))
    yield state
    dlg = getattr(districts_plugin, 'dlg_staticsResults', None)
    if dlg is not None:
        dlg.close()
    srl.removeStaticsResultLayers()
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.project_name)


def one(plugin, sql, args=None):
    plugin.cur.execute(sql, args)
    return plugin.cur.fetchone()


@pytest.mark.e2e
@pytest.mark.incremental
class TestStaticsResults:
    def test_create_and_calculate(self, results, errors):
        create_project(results.plugin, errors, results.project_name, HEATING)
        plugin = results.plugin
        results.version = v = plugin.config['versionName']
        from .test_statics_solve import coarseSolver
        coarseSolver(plugin)
        statics_db.buildModel(plugin.cur, v)
        result = ssd.calculate(plugin.cur, v)
        ssd.writeResults(plugin.cur, v, result)
        results.summary = result['summary']
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT

    def test_dialog_loads_the_group(self, results, errors):
        plugin = results.plugin
        plugin.showStaticsResults()
        dlg = results.dlg = plugin.dlg_staticsResults
        assert dlg.has_results and dlg.isVisible()
        errors.check()
        group = srl.resultGroup()
        assert group is not None and group.name() == srl.groupName(statics_db.STATE_CURRENT)
        layers = srl.resultLayers()
        assert set(layers) == {srl.FINDINGS, srl.PADS, srl.ELEMENTS, srl.FATIGUE, srl.FLEXIBLE}
        assert all(layer.isValid() for layer in layers.values())
        #translated column names and values
        elements = layers[srl.ELEMENTS]
        assert elements.attributeDisplayName(elements.fields().indexOf('governing_check')) == tr_msg('governing check')
        assert elements.editorWidgetSetup(elements.fields().indexOf('load_step')).type() == 'ValueMap'
        assert layers[srl.FINDINGS].labeling().settings().fieldName == 'represent_value("rule")'
        assert dlg.btn_report.isEnabled()
        codes = set(ssd.ruleLabels())
        assert not any(dlg.table_pipes.item(r, 3).text() in codes for r in range(dlg.table_pipes.rowCount()))
        root = QgsProject.instance().layerTreeRoot()
        assert not root.findLayer(layers[srl.FATIGUE].id()).itemVisibilityChecked()
        assert root.findLayer(layers[srl.ELEMENTS].id()).itemVisibilityChecked()
        #loading again replaces the group
        srl.loadStaticsResultLayers(plugin.config, plugin.cur)
        assert sum(1 for g in root.findGroups(True) if g.customProperty(srl.RESULT_PROPERTY)) == 1

    def test_one_envelope_feature_per_element(self, results):
        plugin, v = results.plugin, results.version
        elements = srl.resultLayers()[srl.ELEMENTS]
        n_rows = one(plugin, 'SELECT count(*) AS n FROM "{}".statics_result_elements;'.format(v))['n']  # nosec B608
        n_elements = one(plugin, 'SELECT count(*) AS n FROM (SELECT DISTINCT model_pipe_id, carrier, ST_AsEWKB(geom) '
                                 'FROM "{}".statics_result_elements) e;'.format(v))['n']  # nosec B608
        assert n_elements > 0 and n_rows == 9 * n_elements
        assert elements.featureCount() == n_elements
        top = one(plugin, 'SELECT max(utilisation) AS u FROM "{}".statics_result_elements;'.format(v))['u']  # nosec B608
        assert max((f['utilisation'] or 0) for f in elements.getFeatures()) == pytest.approx(float(top or 0))
        assert srl.resultLayers()[srl.FATIGUE].featureCount() == n_elements

    def test_step_view(self, results):
        dlg = results.dlg
        layers = srl.resultLayers()
        fatigue, fatigue_name = layers[srl.FATIGUE], layers[srl.FATIGUE].name()
        view = ('heat_up', 'mu_max_design')
        dlg.combo_view.setCurrentIndex([i for i in range(dlg.combo_view.count())
                                        if tuple(dlg.combo_view.itemData(i)) == view][0])
        elements = srl.resultLayers()[srl.ELEMENTS]
        assert {(f['load_step'], f['friction_case']) for f in elements.getFeatures()} == {view}
        assert srl.viewLabel(view) in elements.name()
        assert srl.resultLayers()[srl.FATIGUE] is fatigue and fatigue.name() == fatigue_name
        assert all(dlg.table_pipes.item(r, 4).text() == srl.stepLabel('heat_up') for r in range(dlg.table_pipes.rowCount()))
        dlg.combo_view.setCurrentIndex(0)
        assert srl.currentView() == ssd.VIEW_ENVELOPE

    def test_lists(self, results):
        plugin, v, dlg = results.plugin, results.version, results.dlg
        pipes = one(plugin, 'SELECT count(*) AS n FROM (SELECT DISTINCT model_pipe_id, carrier '
                            'FROM "{}".statics_result_elements) e;'.format(v))['n']  # nosec B608
        assert dlg.table_pipes.rowCount() == pipes
        assert dlg.table_findings.rowCount() == one(plugin, 'SELECT count(*) AS n FROM "{}".statics_result_findings;'.format(v))['n']  # nosec B608
        assert dlg.table_pads.rowCount() == len(results.summary['pads'])
        #numeric sort of the utilisation column
        dlg.table_pipes.sortItems(6)
        values = [dlg.table_pipes.item(r, 6).value for r in range(dlg.table_pipes.rowCount())]
        numbers = [x for x in values if x is not None]
        assert numbers == sorted(numbers) and values[:len(numbers)] == numbers

    def test_click_selects_and_zooms(self, results):
        dlg = results.dlg
        layer = dlg.showPipe(0)
        assert layer is srl.resultLayers()[srl.ELEMENTS] and layer.selectedFeatureCount() == 1
        if dlg.table_findings.rowCount():
            row = [r for r in range(dlg.table_findings.rowCount())][0]
            finding = dlg._row(dlg.table_findings, row)
            layer = dlg.showFinding(row)
            #a finding without a location is selected too (the provider returns it), there is only nothing to zoom to
            assert layer is srl.resultLayers()[srl.FINDINGS] and layer.selectedFeatureCount() == 1
            assert [f.id() for f in layer.getSelectedFeatures()] == [finding['id']]

    def test_flexible_pipes(self, results):
        """statics-plastic-flexible: the fifth layer, not switched by the view, and the flexible rows in the tab Pipes."""
        from .test_statics_solve import flexible_line
        plugin, v, dlg = results.plugin, results.version, results.dlg
        with flexible_line(plugin, v) as lid:
            ssd.writeResults(plugin.cur, v, ssd.calculate(plugin.cur, v))
            dlg.refresh(load_layers=True)
            flexible = srl.resultLayers()[srl.FLEXIBLE]
            n = one(plugin, 'SELECT count(*) AS n FROM "{}".statics_result_flexible;'.format(v))['n']  # nosec B608
            assert n > 0 and flexible.featureCount() == n and {f['line_id'] for f in flexible.getFeatures()} == {lid}
            name = flexible.name()
            dlg.combo_view.setCurrentIndex(1)
            assert srl.resultLayers()[srl.FLEXIBLE] is flexible and flexible.name() == name and flexible.featureCount() == n
            dlg.combo_view.setCurrentIndex(0)
            row = [r for r in range(dlg.table_pipes.rowCount()) if dlg._row(dlg.table_pipes, r)['kind'] == 'flexible']
            assert len(row) == n and dlg.table_pipes.item(row[0], 4).text() == ''
            layer = dlg.showPipe(row[0])
            assert layer is flexible and layer.selectedFeatureCount() == 1
        ssd.writeResults(plugin.cur, v, ssd.calculate(plugin.cur, v))
        dlg.refresh(load_layers=True)

    def test_out_of_date_after_rebuild(self, results, errors):
        plugin, v, dlg = results.plugin, results.version, results.dlg
        lid = one(plugin, 'SELECT id FROM "{}".lines ORDER BY id LIMIT 1;'.format(v))['id']  # nosec B608
        plugin.cur.execute('UPDATE "{}".lines SET geom = ST_Translate(geom, 0.01, 0, 0) WHERE id = %s;'.format(v), (lid,))  # nosec B608
        try:
            plugin.buildStaticsModel()
            plugin.dlg_staticsReport.close()
            errors.check()
            assert srl.resultGroup().name() == srl.groupName(statics_db.STATE_OUT_OF_DATE)
            dlg.refresh()
            assert tr_msg('The results are out of date: the model or the inputs changed since; calculate again.') in dlg.label_state.text()
            assert ssd.resultState(plugin.cur, v) == statics_db.STATE_OUT_OF_DATE
        finally:
            plugin.cur.execute('UPDATE "{}".lines SET geom = ST_Translate(geom, -0.01, 0, 0) WHERE id = %s;'.format(v), (lid,))  # nosec B608
            statics_db.buildModel(plugin.cur, v)
        assert ssd.resultState(plugin.cur, v) == statics_db.STATE_CURRENT

    def test_version_load_removes_the_group(self, results, errors):
        from districts.ida_ph import loadVersion

        from .conftest import wait_for_process
        plugin = results.plugin
        results.dlg.close()
        srl.loadStaticsResultLayers(plugin.config, plugin.cur)
        assert srl.resultGroup() is not None
        loadVersion(main=plugin)
        wait_for_process(plugin.dlg, timeout=120)
        errors.check()
        assert srl.resultGroup() is None and not srl.resultLayers()

    def test_version_without_results(self, results):
        plugin, v = results.plugin, results.version
        for table in statics_db.RESULT_TABLES:
            plugin.cur.execute('TRUNCATE "{}".{};'.format(v, table))  # nosec B608
        srl.removeStaticsResultLayers()
        plugin.showStaticsResults()
        assert not plugin.dlg_staticsResults.has_results and srl.resultGroup() is None
        assert plugin.dlg_staticsResults.table_pipes.rowCount() == 0
        assert not plugin.dlg_staticsResults.btn_report.isEnabled()
        from districts.utility_functions.iteration_report import writeReport
        with pytest.raises(ValueError):
            writeReport(plugin.cur, plugin.config, 'statics')
        plugin.dlg_staticsResults.close()
