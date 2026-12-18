# coding=utf-8
"""Compare versions (OpenSpec change version-comparison, results tab, button btn_compareVersions): a non-modal dialog
that compares the loaded version with its ancestors in a background task, shows the result as memory layers in the
group "Version comparison" (replaced on every run, nothing written to the database) and as a table of the
generations, and writes the report kind 'comparison'."""
import os
import traceback
from typing import Any

from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsMessageLog,
    QgsProject, QgsRendererCategory, QgsSettings, QgsStyle, QgsSymbol, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QObject, Qt, pyqtSignal, pyqtSlot
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from .representative_periods import startTask
from .utility_functions import version_comparison as vc
from .utility_functions.compat import MessageCritical
from .utility_functions.iteration_report import openReport
from .utility_functions.layer_visualization import turboColor
from .utility_functions.translations import tr_msg

GROUP_PROPERTY = 'districts_version_comparison'
LAYER_PROPERTY = 'districts_version_comparison_layer'
SETTINGS = 'districts/version_comparison/'
# layer keys -> the map tab's checkbox that shows them
LAYER_SWITCH = {'extension': 'extension', 'customers': 'points', 'energy_plants': 'points', 'removed_lines': 'removed',
                'removed_points': 'removed', 'changed_lines': 'changed', 'changed_points': 'changed', 'results': 'results'}


def basisText(basis):
    return {'full_year': tr_msg('full year'), 'periods': tr_msg('representative periods'), 'simulated_period': tr_msg('simulated period'),
            'none': tr_msg('no results')}.get(basis, basis or '')


def reasonText(reason):
    """the translated text of a reason of version_comparison (they are English for the MCP tool)"""
    if not reason:
        return ''
    prefix = 'different simulated periods '
    if reason.startswith(prefix):
        return tr_msg('the results cover different simulated periods {}').format(reason[len(prefix):])
    if reason.startswith('the result table'):
        return tr_msg('the result table is not in both versions')
    return {'no results': tr_msg('no results'), 'different representative periods': tr_msg('different representative periods'),
            'not simulated': tr_msg('not simulated'), 'results too short': tr_msg('results too short'),
            'no economic scenario': tr_msg('no economic scenario')}.get(reason, reason)


def comparisonGroup():
    for group in QgsProject.instance().layerTreeRoot().findGroups(True):
        if group.customProperty(GROUP_PROPERTY):
            return group
    return None


def removeComparisonLayers():
    project = QgsProject.instance()
    for layer in list(project.mapLayers().values()):
        if layer.customProperty(LAYER_PROPERTY):
            project.removeMapLayer(layer.id())
    group = comparisonGroup()
    if group is not None:
        group.parent().removeChildNode(group)


def generationColor(k, n):
    """oldest blue, newest red"""
    ramp = QgsStyle.defaultStyle().colorRamp('Turbo')
    t = 0.1 + 0.8 * (k / n if n else 1.0)
    return ramp.color(t) if ramp else turboColor(t)


def deltaColor(cls):
    """class -3 (lower) blue ... +3 (higher) red"""
    ramp = QgsStyle.defaultStyle().colorRamp('RdBu')
    t = (cls + vc.DELTA_CLASSES) / (2 * vc.DELTA_CLASSES)
    return ramp.color(1.0 - t) if ramp else turboColor(t)


def _wkt(ewkt):
    return ewkt.split(';', 1)[-1]


def memoryLayer(name, geometry, srid, fields, features, key):
    """features: [(ewkt, {field: value})]"""
    # fields in the provider URI: the same in QGIS 3.44 (Qt5) and 4.x (Qt6), no QVariant / QMetaType types
    types = {int: 'integer', float: 'double', str: 'string'}
    layer = QgsVectorLayer('{}?crs=EPSG:{}{}'.format(geometry, srid, ''.join('&field={}:{}'.format(f, types[t]) for f, t in fields)), name, 'memory')
    if not QgsCoordinateReferenceSystem('EPSG:{}'.format(srid)).isValid():
        layer.setCrs(QgsProject.instance().crs())
    out = []
    for ewkt, values in features:
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromWkt(_wkt(ewkt)))
        for field, _ in fields:
            value = values.get(field)
            if value is not None:
                f.setAttribute(field, value)
        out.append(f)
    layer.dataProvider().addFeatures(out)
    layer.updateExtents()
    layer.setCustomProperty(LAYER_PROPERTY, key)
    return layer


def categorized(layer, attribute, categories, width=None, dashed=False, size=None, shape=None):
    """categories: [(value, QColor, label)]"""
    out = []
    for value, color, label in categories:
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        symbol.setColor(color)
        if width is not None:
            symbol.setWidth(width)
        if size is not None:
            symbol.setSize(size)
        if shape is not None:
            symbol.symbolLayer(0).setShape(shape)
        if dashed:
            symbol.symbolLayer(0).setPenStyle(Qt.PenStyle.DashLine)
        out.append(QgsRendererCategory(value, symbol, label))
    layer.setRenderer(QgsCategorizedSymbolRenderer(attribute, out))


def npvInputs(cur, config, plugin_dir, oldest):
    """(parms, settings, prices, required, stages of the oldest generation) as the Version NPV dialog prepares them,
    with the active scenario; the loaded version's inputs for every generation (D6). Shared with the MCP tool."""
    from .utility_functions.db import getTemplateNames, getUsedNetworkSubmodels
    from .utility_functions.economic_data import activeScenario
    from .utility_functions.files import loadModellingSettings
    from .utility_functions.required_load import ensureRequired
    from .version_npv_dialog import DEFAULTS, defaultInputs
    inputs, _ = defaultInputs(config)
    parms = dict(DEFAULTS, **{k: v for k, v in inputs.items() if v is not None})
    parms['scenario'] = activeScenario(cur)
    parms['stages'] = []
    if not parms.get('submodel'):
        parms['submodel'] = (getUsedNetworkSubmodels(cur, config) or [''])[0]
    required = ensureRequired(config, getTemplateNames(cur, 'customer', seperator='_'))
    settings = dict(loadModellingSettings(plugin_dir, config), mode_deadband_pct=parms['mode_deadband_pct'])
    prices = os.path.join(config['pathProjects'] + config['projectName'], 'prices')
    stages = (defaultInputs(dict(config, versionName=oldest))[0] or {}).get('stages') or []
    return parms, settings, prices, required, stages


class _Progress(QObject):
    # lives in the main thread; emitted from the task's thread, so the label is set by a queued call
    text = pyqtSignal(str)


class VersionComparisonDialog(QDialog):
    def __init__(self, main):
        super().__init__(main.dlg)
        self.main = main
        self.result: Any = None   # compare() + 'pair' + 'table' of the last run
        self.task = None
        self.setWindowTitle(tr_msg('Compare versions'))
        self.setModal(False)
        self.resize(980, 560)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.combo_ancestor = QComboBox()
        self.chain = vc.ancestorChain(main.cur, self.version)
        for version in self.chain:
            self.combo_ancestor.addItem(version, version)
        form.addRow(tr_msg('Compare back to'), self.combo_ancestor)
        settings = QgsSettings()
        self.spin_tol = self._spin(0.05, 20.0, float(settings.value(SETTINGS + 'tol', vc.DEFAULT_TOL)))
        self.spin_tol.setToolTip(tr_msg('A line piece within this distance of a line of an older version (same network) counts as already there.'))
        self.spin_tol_point = self._spin(0.1, 100.0, float(settings.value(SETTINGS + 'tol_point', vc.DEFAULT_TOL_POINT)))
        self.spin_tol_point.setToolTip(tr_msg('A customer or plant within this distance of one of an older version counts as the same.'))
        tolerances = QHBoxLayout()
        tolerances.addWidget(QLabel(tr_msg('Lines (m)')))
        tolerances.addWidget(self.spin_tol)
        tolerances.addWidget(QLabel(tr_msg('Customers and plants (m)')))
        tolerances.addWidget(self.spin_tol_point)
        tolerances.addStretch(1)
        form.addRow(tr_msg('Match tolerance'), tolerances)
        layout.addLayout(form)
        run = QHBoxLayout()
        self.btn_run = QPushButton(tr_msg('Run'))
        self.btn_run.setToolTip(tr_msg('Compares the versions and replaces the layer group "Version comparison"; nothing is written to the database.'))
        self.btn_run.clicked.connect(self.run)
        run.addWidget(self.btn_run)
        self.label_state = QLabel()
        self.label_state.setWordWrap(True)
        run.addWidget(self.label_state, 1)
        layout.addLayout(run)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._mapTab(), tr_msg('Map'))
        self.table = QTableWidget(0, len(self.tableHeaders()))
        self.table.setHorizontalHeaderLabels(self.tableHeaders())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        self.label_scenario = QLabel()
        self.label_scenario.setWordWrap(True)
        table_layout.addWidget(self.label_scenario)
        table_layout.addWidget(self.table, 1)
        self.tabs.addTab(table_page, tr_msg('Table'))
        layout.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.btn_report = QPushButton(tr_msg('Report'))
        self.btn_report.setToolTip(tr_msg('HTML report of the last comparison: the versions, the tolerances, the table and the new, removed and changed elements'))
        self.btn_report.clicked.connect(lambda: openReport(self, self.main.cur, self.main.config, 'comparison'))
        self.btn_report.setEnabled(False)
        bottom.addWidget(self.btn_report)
        self.btn_close = QPushButton(tr_msg('Close'))
        self.btn_close.clicked.connect(self.close)
        bottom.addWidget(self.btn_close)
        layout.addLayout(bottom)

        if not self.chain:
            self.btn_run.setEnabled(False)
            self.label_state.setText(tr_msg('The version {} has no parent version to compare with.').format(self.version))
        self.combo_ancestor.currentIndexChanged.connect(lambda i: self.fillPairVersions())
        self.fillPairVersions()

    @property
    def version(self):
        return self.main.config['versionName']

    @staticmethod
    def _spin(low, high, value):
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(2)
        spin.setSingleStep(0.1)
        spin.setValue(value)
        return spin

    def _mapTab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.switches = {}
        row = QHBoxLayout()
        for key, text in (('extension', tr_msg('Extension by version')), ('points', tr_msg('Customers and plants')),
                          ('removed', tr_msg('Removed')), ('changed', tr_msg('Changed')), ('results', tr_msg('Result differences'))):
            box = QCheckBox(text)
            box.setChecked(True)
            box.toggled.connect(lambda checked, k=key: self.switchLayers(k, checked))
            self.switches[key] = box
            row.addWidget(box)
        row.addStretch(1)
        layout.addLayout(row)
        form = QFormLayout()
        self.combo_pair = QComboBox()
        self.combo_pair.setToolTip(tr_msg('The version the changed elements and the result differences of the loaded version refer to.'))
        form.addRow(tr_msg('Changes and results against'), self.combo_pair)
        self.spin_sequence = QSpinBox()
        self.spin_sequence.setRange(1, 20)
        form.addRow(tr_msg('Pipe sequence for Δd'), self.spin_sequence)
        self.combo_quantity = QComboBox()
        form.addRow(tr_msg('Result quantity'), self.combo_quantity)
        self.combo_statistic = QComboBox()
        for statistic in vc.STATISTICS:
            self.combo_statistic.addItem(self.statisticLabel(statistic), statistic)
        form.addRow(tr_msg('Statistic over the simulated time'), self.combo_statistic)
        layout.addLayout(form)
        self.btn_pair = QPushButton(tr_msg('Update changes and results'))
        self.btn_pair.setToolTip(tr_msg('Recomputes only the changed elements and the result differences, not the comparison of the lines.'))
        self.btn_pair.clicked.connect(self.runPair)
        self.btn_pair.setEnabled(False)
        layout.addWidget(self.btn_pair)
        self.label_pair = QLabel()
        self.label_pair.setWordWrap(True)
        layout.addWidget(self.label_pair)
        layout.addStretch(1)
        self.combo_pair.currentIndexChanged.connect(lambda i: self.fillQuantities())
        self.combo_quantity.currentIndexChanged.connect(lambda i: self.selectDefaultStatistic())
        return page

    @staticmethod
    def statisticLabel(statistic):
        return {'min': tr_msg('Minimum'), 'mean': tr_msg('Mean'), 'max': tr_msg('Maximum'), 'integral': tr_msg('Sum over time (value × h)')}[statistic]

    @staticmethod
    def tableHeaders():
        return [tr_msg('Generation'), tr_msg('Version'), tr_msg('Network length (m)'), tr_msg('Trench added (m)'), tr_msg('Trench removed (m)'),
                tr_msg('Customers added'), tr_msg('Customers removed'), tr_msg('Plants added'), tr_msg('Plants removed'),
                tr_msg('Connected load added (kW)'), tr_msg('Results'), tr_msg('Heat delivered (MWh)'), tr_msg('Net present value (€)')]

    # ---------------------------------------------------------------- inputs
    def generations(self):
        return vc.generations(self.main.cur, self.version, self.combo_ancestor.currentData())

    def fillPairVersions(self):
        current = self.combo_pair.currentData()
        self.combo_pair.blockSignals(True)
        self.combo_pair.clear()
        if self.chain:
            for version in reversed(self.generations()[:-1]):
                self.combo_pair.addItem(version, version)
            index = self.combo_pair.findData(current)
            self.combo_pair.setCurrentIndex(max(index, 0))
        self.combo_pair.blockSignals(False)
        self.fillQuantities()

    def fillQuantities(self):
        self.combo_quantity.clear()
        self.combo_quantity.addItem(tr_msg('(none)'), None)
        pair = self.combo_pair.currentData()
        if pair:
            for table in vc.sharedQuantities(self.main.cur, self.version, pair):
                self.combo_quantity.addItem(table, table)

    def selectDefaultStatistic(self):
        table = self.combo_quantity.currentData()
        if table:
            self.combo_statistic.setCurrentIndex(self.combo_statistic.findData(vc.defaultStatistic(table)))

    def npvInputs(self):
        return npvInputs(self.main.cur, self.main.config, self.main.plugin_dir, self.combo_ancestor.currentData())

    def pairOptions(self):
        return {'pair': self.combo_pair.currentData(), 'sequence': self.spin_sequence.value(), 'table': self.combo_quantity.currentData(),
                'statistic': self.combo_statistic.currentData()}

    # ---------------------------------------------------------------- run
    def run(self):
        """False when refused"""
        if not self.chain:
            return False
        gens = self.generations()
        tol, tol_point = self.spin_tol.value(), self.spin_tol_point.value()
        settings = QgsSettings()
        settings.setValue(SETTINGS + 'tol', tol)
        settings.setValue(SETTINGS + 'tol_point', tol_point)
        try:
            parms, model_settings, prices, required, stages = self.npvInputs()
        except Exception:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts', MessageCritical)
            self.label_state.setText(tr_msg('Error') + ': ' + traceback.format_exc().splitlines()[-1])
            return False
        options = self.pairOptions()
        config = dict(self.main.config)
        progress = _Progress()
        progress.text.connect(self.label_state.setText)
        self.progress = progress

        def work(cur):
            def report(text):
                progress.text.emit(tr_msg('Comparing: {}').format(text))
            out = vc.compare(cur, gens, tol, tol_point, progress=report)
            out['srid'] = vc.srid(cur, gens[-1])
            out['starts'] = vc.stageStarts(stages, gens)
            out['pair'] = vc.pairResult(cur, config, gens[-1], options, tol, tol_point)
            out['scenario'] = vc.scenarioText(cur, parms.get('scenario'))
            out['table'] = vc.generationTable(cur, config, gens, out['summary'], parms, model_settings, prices, required,
                                              progress=lambda v: progress.text.emit(tr_msg('Net present value of {} ...').format(v)))
            return out

        self.btn_run.setEnabled(False)
        self.btn_pair.setEnabled(False)
        self.label_state.setText(tr_msg('Comparing ...'))
        startTask(self, config, work, self.onDone, self.onFailed)
        return True

    @pyqtSlot(object)
    def onDone(self, result):
        self.btn_run.setEnabled(True)
        self.btn_pair.setEnabled(True)
        self.result = result
        vc.rememberComparison(self.main.config, result)
        try:
            self.showLayers()
        except Exception:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts', MessageCritical)
            self.label_state.setText(tr_msg('Error') + ': ' + traceback.format_exc().splitlines()[-1])
            return
        self.fillTable()
        self.showPairState()
        self.btn_report.setEnabled(True)
        self.label_state.setText(tr_msg('Compared {} versions: {}').format(len(result['generations']), ' → '.join(result['generations'])))

    @pyqtSlot(str)
    def onFailed(self, message):
        self.btn_run.setEnabled(True)
        self.btn_pair.setEnabled(self.result is not None)
        self.label_state.setText(tr_msg('Error') + ': ' + message)

    def runPair(self):
        """recomputes the changes and the result differences of the picked pair only"""
        if self.result is None:
            return False
        options = self.pairOptions()
        config = dict(self.main.config)
        tol, tol_point = self.result['tolerance'], self.result['tol_point']
        self.btn_pair.setEnabled(False)
        self.label_pair.setText(tr_msg('Comparing ...'))
        startTask(self, config, lambda cur: vc.pairResult(cur, config, config['versionName'], options, tol, tol_point), self.onPairDone, self.onFailed)
        return True

    @pyqtSlot(object)
    def onPairDone(self, pair):
        self.btn_pair.setEnabled(True)
        self.result['pair'] = pair
        vc.rememberComparison(self.main.config, self.result)
        self.showLayers(only=('changed_lines', 'changed_points', 'results'))
        self.showPairState()

    def showPairState(self):
        pair = self.result['pair']
        lines = [tr_msg('Changes and results of {} against {}.').format(self.version, pair['older'])]
        results = pair.get('results')
        if results and results.get('reason'):
            lines.append(tr_msg('No result differences: {}').format(reasonText(results['reason'])))
        elif results:
            lines.append(tr_msg('Result differences of {} ({}).').format(results['table'], self.statisticLabel(results['statistic'])))
        self.label_pair.setText(' '.join(lines))

    # ---------------------------------------------------------------- layers
    def labels(self):
        gens, starts = self.result['generations'], self.result.get('starts') or {}
        return [vc.generationLabel(k, v, starts) for k, v in enumerate(gens)]

    def generationCategories(self):
        n = len(self.result['generations']) - 1
        return [(k, generationColor(k, n), label) for k, label in enumerate(self.labels())]

    def buildLayers(self):
        """{key: layer} of the last result"""
        r, srid = self.result, self.result.get('srid') or 0
        cats = self.generationCategories()
        layers = {}
        ext = memoryLayer(tr_msg('Extension by version'), 'LineString', srid, [('generation', int), ('version', str), ('lid', int), ('length', float)],
                          [(p['g'], dict(p, version=r['generations'][p['generation']])) for p in r['pieces']], 'extension')
        categorized(ext, 'generation', cats, width=0.9)
        layers['extension'] = ext
        for kind, name, shape_size in (('customers', tr_msg('Customers by version'), 2.2), ('energy_plants', tr_msg('Plants by version'), 4.0)):
            pts = [p for p in r['points'] if p['kind'] == kind]
            layer = memoryLayer(name, 'Point', srid, [('generation', int), ('version', str), ('id', int), ('template', int)],
                                [(p['g'], dict(p, version=r['generations'][p['generation']])) for p in pts], kind)
            # the customers and plants of the oldest version small and grey, the added ones in their version's color
            categorized(layer, 'generation', [(0, QColor('#9e9e9e'), cats[0][2])] + cats[1:], size=shape_size)
            layers[kind] = layer
        removed_lines = [x for x in r['removed'] if x['kind'] == 'lines']
        removed_points = [x for x in r['removed'] if x['kind'] != 'lines']
        removed_cats = [(k, c, tr_msg('removed in {}').format(label)) for k, c, label in cats[1:]]
        layer = memoryLayer(tr_msg('Removed lines'), 'LineString', srid, [('generation', int), ('id', int), ('length', float)],
                            [(x['g'], x) for x in removed_lines], 'removed_lines')
        categorized(layer, 'generation', removed_cats, width=0.9, dashed=True)
        layers['removed_lines'] = layer
        layer = memoryLayer(tr_msg('Removed customers and plants'), 'Point', srid, [('generation', int), ('kind', str), ('id', int)],
                            [(x['g'], x) for x in removed_points], 'removed_points')
        categorized(layer, 'generation', removed_cats, size=3.0, shape=Qgis.MarkerShape.Cross2)
        layers['removed_points'] = layer
        layers.update(self.pairLayers(srid))
        return layers

    def pairLayers(self, srid):
        pair = self.result['pair']
        layers = {}
        changed = pair.get('changes') or []
        lines = [c for c in changed if c['kind'] == 'lines']
        layer = memoryLayer(tr_msg('Changed pipes against {}').format(pair['older']), 'LineString', srid,
                            [('id', int), ('partner', int), ('bundle', int), ('partner_bundle', int), ('delta_d_mm', float), ('cls', str)],
                            [(c['g'], dict(c, cls=vc.deltaClassKey(c.get('delta_d_mm'), max((abs(x.get('delta_d_mm') or 0) for x in lines), default=0))))
                             for c in lines], 'changed_lines')
        self.deltaRenderer(layer, [c.get('delta_d_mm') for c in lines], 'Δd_i', 'mm', width=1.6)
        layers['changed_lines'] = layer
        points = [c for c in changed if c['kind'] != 'lines']
        layer = memoryLayer(tr_msg('Changed customers and plants against {}').format(pair['older']), 'Point', srid,
                            [('kind', str), ('id', int), ('partner', int), ('what', str), ('template', int), ('partner_template', int)],
                            [(c['g'], c) for c in points], 'changed_points')
        categorized(layer, 'what', [('template', QColor('#8e24aa'), tr_msg('other template')), ('load', QColor('#fb8c00'), tr_msg('other load')),
                                    ('template,load', QColor('#d81b60'), tr_msg('other template and load'))], size=3.6)
        layers['changed_points'] = layer
        results = pair.get('results')
        if results and not results.get('reason'):
            items = results['items']
            geometry = 'LineString' if results['feature'] == 'lines' else 'Point'
            max_abs = max((abs(i['delta']) for i in items if i['delta'] is not None), default=0)
            layer = memoryLayer(tr_msg('Δ {} against {}').format(results['table'], pair['older']), geometry, srid,
                                [('id', int), ('partner', int), ('value', float), ('partner_value', float), ('delta', float), ('cls', str)],
                                [(i['g'], dict(i, cls=vc.deltaClassKey(i['delta'], max_abs))) for i in items], 'results')
            self.deltaRenderer(layer, [i['delta'] for i in items], 'Δ', '', width=1.4 if geometry == 'LineString' else None,
                               size=3.0 if geometry == 'Point' else None)
            layers['results'] = layer
        return layers

    @staticmethod
    def deltaRenderer(layer, deltas, symbol_name, unit, width=None, size=None):
        max_abs = max((abs(d) for d in deltas if d is not None), default=0)
        cats = [(key, deltaColor(cls) if cls is not None else QColor('#bdbdbd'), vc.deltaClassLabel(cls, max_abs, symbol_name, unit)
                 if cls is not None else tr_msg('new or without partner'))
                for key, cls in vc.deltaClassKeys()]
        categorized(layer, 'cls', cats, width=width, size=size)

    def showLayers(self, only=None):
        project = QgsProject.instance()
        if only is None:
            removeComparisonLayers()
            root = project.layerTreeRoot()
            group = root.insertGroup(0, tr_msg('Version comparison'))
            group.setCustomProperty(GROUP_PROPERTY, self.version)
            layers = self.buildLayers()
        else:
            group = comparisonGroup()
            if group is None:
                return self.showLayers()
            for layer in list(project.mapLayers().values()):
                if layer.customProperty(LAYER_PROPERTY) in only:
                    project.removeMapLayer(layer.id())
            layers = self.pairLayers(self.result.get('srid') or 0)
        # drawn from the top: results, changes, points, removed, extension
        order = ['results', 'changed_points', 'changed_lines', 'customers', 'energy_plants', 'removed_points', 'removed_lines', 'extension']
        for key in order:
            layer = layers.get(key)
            if layer is None:
                continue
            project.addMapLayer(layer, False)
            node = group.insertLayer(order.index(key) if only is None else 0, layer)
            node.setItemVisibilityChecked(self.switches[LAYER_SWITCH[key]].isChecked())
        return True

    def switchLayers(self, switch, checked):
        group = comparisonGroup()
        if group is None:
            return
        for node in group.findLayers():
            layer = node.layer()
            if layer is not None and LAYER_SWITCH.get(layer.customProperty(LAYER_PROPERTY)) == switch:
                node.setItemVisibilityChecked(checked)

    # ---------------------------------------------------------------- table
    def fillTable(self):
        rows = self.result['table']
        labels = self.labels()
        self.label_scenario.setText(tr_msg('Net present value with the active economic scenario {} and the inputs of the Version NPV of {}, '
                                           'each version as its own network.').format(self.result.get('scenario') or tr_msg('(none)'), self.version))
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            cells = [labels[r], row['version'], row['network_length_m'], row['trench_added_m'], row['trench_removed_m'], row['customers_added'],
                     row['customers_removed'], row['plants_added'], row['plants_removed'], row['load_added_kw'], basisText(row['results_basis']),
                     None if row['heat_delivered_kwh'] is None else row['heat_delivered_kwh'] / 1000,
                     row['npv'] if row['npv'] is not None else reasonText(row['npv_reason'] or 'not simulated')]
            for c, value in enumerate(cells):
                item = QTableWidgetItem('' if value is None else ('{:,.0f}'.format(value).replace(',', "'") if isinstance(value, float) and abs(value) >= 100
                                                                  else '{:g}'.format(value) if isinstance(value, (int, float)) else str(value)))
                if isinstance(value, (int, float)):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)
