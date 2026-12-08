# coding=utf-8
"""Dialog "Economic scenarios" (OpenSpec changes network-cost-data, economic-scenario-ui): one scenario at a time,
chosen in a dropdown that sets the project's active scenario; its main settings as a form; prices, price levels, price
curves and trench costs as tabs of that scenario; the component costs in a dialog of their own. Every table is saved
row by row for the shown scenario only."""
import os
import shutil

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QGuiApplication, QIcon
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from .price_curves_dialog import PriceCurvesWidget
from .utility_functions.dialog import infoTextEdit
from .utility_functions.economic_data import (
    COMPONENT_LABELS, CONFIDENCES, COST_FORMS, COST_GROUPS, SCOPES, VAT_BASES, activeScenario, copyScenario, createScenario, deleteScenario, ensureEconomicTables, setActiveScenario, trenchSurfaces,
)
from .utility_functions.economics import normalizedProfile, readProfile
from .utility_functions.translations import tr_msg

__all__ = ['EconomicScenariosDialog', 'ComponentsDialog', 'ScenarioTable', 'copyScenario', 'defaultSurfaceDropdown', 'pricesDir', 'setProfile']

# (column, header, kind): kind 'text', 'number', 'int', a tuple of choices, 'label' (shown translated, not editable,
# saved unchanged) or 'text_tr' (shown translated; saved unchanged unless the user edits it)
PRICE_COLUMNS = [('cost_group', 'Cost group', COST_GROUPS), ('start_price', 'Start price [€/kWh]', 'number'),
                 ('escalation_pct', 'Escalation [%/a]', 'number'), ('description', 'Description', 'text')]
LEVEL_COLUMNS = [('cost_group', 'Cost group', COST_GROUPS), ('year', 'Year', 'int'), ('factor', 'Factor', 'number')]
TRENCH_COLUMNS = [('surface', 'Surface', 'text'), ('a_eur7m', 'a [€/m]', 'number'), ('b_eur7m_dn', 'b [€/m per DN]', 'number'),
                  ('description', 'Description', 'text')]
COMPONENT_COLUMNS = [('component', 'Component', 'label'), ('size_variable', 'Size', 'label'), ('size_unit', 'Unit', 'label'),
                     ('cost_form', 'Cost form', COST_FORMS), ('a_eur', 'a [€]', 'number'), ('b_eur', 'b [€ per unit^n]', 'number'),
                     ('n_exp', 'n', 'number'), ('size_min', 'Valid from', 'number'), ('size_max', 'Valid to', 'number'),
                     ('maintenance_pct', 'Maintenance [%/a]', 'number'), ('lifetime_a', 'Lifetime [a]', 'number'),
                     ('price_year', 'Price year', 'int'), ('scope', 'Scope', SCOPES), ('vat', 'VAT', VAT_BASES),
                     ('confidence', 'Confidence', CONFIDENCES), ('source', 'Source', 'text'), ('license', 'Licence', 'text'),
                     ('description', 'Description', 'text_tr')]
POINT_COLUMNS = [('size', 'Size', 'number'), ('eur_per_unit', 'Specific investment [€ per unit]', 'number')]
OVERRIDE_COLUMNS = [('component_name', 'Component (name in the component list)', 'text'), ('feature_id', 'Feature ID (empty: all)', 'int'),
                    ('investment_eur', 'Investment [€]', 'number'), ('maintenance_pct', 'Maintenance [%/a]', 'number'),
                    ('lifetime_a', 'Lifetime [a]', 'number'), ('description', 'Description', 'text')]
# '' = automatic: the whole system when a customer template has an electricity entry in the energy-use list
SYSTEM_BOUNDARIES = (('', 'automatic'), ('operator', 'network operator'), ('system', 'whole system'))


def pricesDir(config):
    return os.path.join(config['pathProjects'] + config['projectName'], 'prices')


def defaultSurfaceDropdown(cur):
    """the surfaces of the trench costs (and those already set) for the column default_surface"""
    cur.execute('SELECT DISTINCT default_surface FROM public.economic_scenarios;')
    return [5, None, tuple(trenchSurfaces(cur, [row['default_surface'] for row in cur.fetchall()]))]


def setProfile(cur, config, scenario_id, path):
    """Checks the profile (8760 or 8784 values), copies it into <project>\\prices and sets it on the scenario.
    Raises ValueError(number of values)."""
    normalizedProfile(readProfile(path))
    os.makedirs(pricesDir(config), exist_ok=True)
    name = os.path.basename(path)
    target = os.path.join(pricesDir(config), name)
    if os.path.normcase(os.path.abspath(path)) != os.path.normcase(os.path.abspath(target)):
        shutil.copyfile(path, target)
    cur.execute('UPDATE public.economic_scenarios SET el_profile_file = %s WHERE id = %s;', (name, scenario_id))
    return name


def _number(text, kind):
    text = (text or '').strip().replace(',', '.')
    if not text:
        return None
    return int(round(float(text))) if kind == 'int' else float(text)


class ScenarioTable(QWidget):
    """the rows of one table for one scenario, without the scenario column; saved row by row (D3): updated and deleted
    by ID, inserted with the scenario's ID, so the other scenarios' rows are never touched"""

    def __init__(self, cur, table, columns, editable_rows=True):
        super().__init__()
        self.cur, self.table_name, self.columns = cur, table, columns
        self.scenario_id = None
        self.fixed: dict = {}  # further filter columns with their value, e.g. the component of a cost point
        self.ids: list = []
        self.deleted: list = []
        self.dirty = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels([tr_msg(header) for _, header, _ in columns])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(lambda _: self.setDirty())
        layout.addWidget(self.table)
        if editable_rows:
            row = QHBoxLayout()
            self.btn_add = QPushButton('+')
            self.btn_add.setToolTip(tr_msg('Add a row'))
            self.btn_remove = QPushButton('−')
            self.btn_remove.setToolTip(tr_msg('Remove the selected rows'))
            self.btn_add.clicked.connect(lambda: self.addRow())
            self.btn_remove.clicked.connect(self.removeRows)
            row.addWidget(self.btn_add)
            row.addWidget(self.btn_remove)
            row.addStretch()
            layout.addLayout(row)

    def setDirty(self):
        self.dirty = True

    def load(self, scenario_id, fixed=None):
        self.scenario_id = scenario_id
        self.fixed = dict(fixed or {})
        self.ids, self.deleted = [], []
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        if scenario_id is not None:
            cols = ','.join(c for c, _, _ in self.columns)
            where = ''.join(' AND {} = %s'.format(k) for k in self.fixed)
            self.cur.execute('SELECT id,{} FROM public.{} WHERE scenario_id = %s{} ORDER BY id;'.format(cols, self.table_name, where),  # nosec B608
                             [scenario_id] + list(self.fixed.values()))
            for row in self.cur.fetchall():
                self.addRow(row, row['id'])
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.dirty = False

    def addRow(self, values=None, row_id=None):
        k = self.table.rowCount()
        self.table.insertRow(k)
        self.ids.append(row_id)
        for col, (name, _, kind) in enumerate(self.columns):
            value = None if values is None else values[name]
            if isinstance(kind, tuple):
                combo = QComboBox()
                for choice in kind:
                    combo.addItem(tr_msg(COMPONENT_LABELS.get(choice, choice)), choice)
                index = combo.findData(value)
                combo.setCurrentIndex(index if index >= 0 else 0)
                combo.currentIndexChanged.connect(lambda _: self.setDirty())
                self.table.setCellWidget(k, col, combo)
            elif kind in ('label', 'text_tr'):
                shown = '' if value is None else tr_msg(COMPONENT_LABELS.get(value, value))
                item = QTableWidgetItem(shown)
                # the stored value and the text shown for it: saved unchanged while the text is not edited
                item.setData(Qt.ItemDataRole.UserRole, (value, shown))
                if kind == 'label':
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(k, col, item)
            else:
                text = '' if value is None else ('{:g}'.format(float(value)) if kind in ('number', 'int') else str(value))
                self.table.setItem(k, col, QTableWidgetItem(text))
        if values is None:
            self.setDirty()

    def removeRows(self):
        for k in sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True):
            if self.ids[k] is not None:
                self.deleted.append(self.ids[k])
            del self.ids[k]
            self.table.removeRow(k)
            self.setDirty()

    def rowValues(self, k):
        values = []
        for col, (_, header, kind) in enumerate(self.columns):
            if isinstance(kind, tuple):
                values.append(self.table.cellWidget(k, col).currentData())
                continue
            item = self.table.item(k, col)
            text = item.text() if item else ''
            if kind in ('label', 'text_tr'):
                stored, shown = (item.data(Qt.ItemDataRole.UserRole) if item else None) or (None, '')
                values.append(stored if kind == 'label' or text == shown else (text.strip() or None))
                continue
            if kind in ('number', 'int'):
                try:
                    values.append(_number(text, kind))
                except ValueError:
                    raise ValueError(tr_msg('{}: "{}" is not a number').format(tr_msg(header), text))
            else:
                values.append(text.strip() or None)
        return values

    def save(self):
        """raises ValueError (a cell that is not a number) before writing anything"""
        if self.scenario_id is None or not self.dirty:
            return
        rows = [self.rowValues(k) + list(self.fixed.values()) for k in range(self.table.rowCount())]
        names = [c for c, _, _ in self.columns] + list(self.fixed)
        for row_id in self.deleted:
            self.cur.execute('DELETE FROM public.{} WHERE id = %s AND scenario_id = %s;'.format(self.table_name), (row_id, self.scenario_id))  # nosec B608
        for k, values in enumerate(rows):
            if self.ids[k] is None:
                self.cur.execute('INSERT INTO public.{} (scenario_id,{}) VALUES (%s,{}) RETURNING id;'.format(  # nosec B608
                    self.table_name, ','.join(names), ','.join(['%s'] * len(names))), [self.scenario_id] + values)
                self.ids[k] = self.cur.fetchone()['id']
            else:
                self.cur.execute('UPDATE public.{} SET {} WHERE id = %s AND scenario_id = %s;'.format(  # nosec B608
                    self.table_name, ','.join('{} = %s'.format(n) for n in names)), values + [self.ids[k], self.scenario_id])
        self.deleted = []
        self.dirty = False


class ComponentsDialog(QDialog):
    """the component costs of one scenario (D4): a row per component type; change component-costs adds the sizes per
    component and the overrides of single components"""

    def __init__(self, main, scenario_id, scenario_name):
        super().__init__()
        self.main = main
        self.setWindowTitle(tr_msg('Components'))
        layout = QVBoxLayout(self)
        info = QTextEdit()
        info.setReadOnly(True)
        info.setHtml(tr_msg('<b>Component costs of scenario {}</b><br>Investment of one component: its size times the specific investment '
                            'interpolated between its breakpoints, or a + b · size^n; outside the validity range the cost is kept at the '
                            'nearest point and the reports name the component. Price year, scope, VAT, source, licence and confidence tell '
                            'what the values stand for.<br><b>Costs of a single component</b>: a component '
                            'can get its own costs by its name in the component list (e.g. the heat exchanger of one customer template, '
                            'optionally of one customer), which replace the function of its type for it (table at the bottom). The '
                            'component list says which components of the templates are costed and how they are sized.').format(scenario_name))
        info.setMaximumHeight(130)
        layout.addWidget(info)
        self.scenario_id = scenario_id
        self.components = ScenarioTable(main.cur, 'component_costs', COMPONENT_COLUMNS, editable_rows=False)
        self.components.load(scenario_id)
        self.components.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.components, 2)
        self.label_points = QLabel()
        self.label_points.setWordWrap(True)
        layout.addWidget(self.label_points)
        self.points = ScenarioTable(main.cur, 'component_cost_points', POINT_COLUMNS)
        layout.addWidget(self.points, 1)
        label = QLabel(tr_msg('Costs of single components: replace the cost of the type for the named component, for one feature or all; an '
                              "empty field takes the type's value."))
        label.setWordWrap(True)
        layout.addWidget(label)
        self.overrides = ScenarioTable(main.cur, 'component_cost_overrides', OVERRIDE_COLUMNS)
        self.overrides.load(scenario_id)
        layout.addWidget(self.overrides, 1)
        self.points_component = None
        self.components.table.itemSelectionChanged.connect(self.onTypeSelected)
        if self.components.table.rowCount():
            self.components.table.selectRow(0)
        buttons = QHBoxLayout()
        self.btn_list = QPushButton(tr_msg('Component list…'))
        self.btn_list.setToolTip(tr_msg('The costed components of the templates with their type, size and stage rule'))
        self.btn_save = QPushButton(tr_msg('Save'))
        self.btn_close = QPushButton(tr_msg('Close'))
        buttons.addWidget(self.btn_list)
        buttons.addStretch()
        buttons.addWidget(self.btn_save)
        buttons.addWidget(self.btn_close)
        layout.addLayout(buttons)
        self.btn_list.clicked.connect(self.componentList)
        self.btn_save.clicked.connect(self.save)
        self.btn_close.clicked.connect(self.close)
        self.resize(1100, 780)

    def selectedComponent(self):
        rows = {index.row() for index in self.components.table.selectedIndexes()}
        if not rows:
            return None
        item = self.components.table.item(min(rows), 0)
        return (item.data(Qt.ItemDataRole.UserRole) or (None, ''))[0] if item else None

    def onTypeSelected(self):
        component = self.selectedComponent()
        if component == self.points_component:
            return
        if self.points.dirty:
            # the points of the type left are kept: saved, or the selection goes back when a value is wrong
            try:
                self.points.save()
            except ValueError as error:
                QMessageBox.warning(self, self.windowTitle(), str(error))
                return
        self.points_component = component
        self.points.load(self.scenario_id if component else None, {'component': component} if component else None)
        self.label_points.setText(tr_msg('Breakpoints of {}: size and specific investment, a power law between two points (log-log); used when '
                                         'its cost form is "breakpoints". Outside the first and the last point the nearest value holds.').format(
            tr_msg(COMPONENT_LABELS.get(component, component or ''))))

    def componentList(self):
        from .component_list_dialog import ComponentListDialog
        self.dlg_list = ComponentListDialog(self.main.config, self.main.cur, self)
        self.dlg_list.exec()

    def save(self):
        try:
            self.components.save()
            self.points.save()
            self.overrides.save()
        except ValueError as error:
            QMessageBox.warning(self, self.windowTitle(), str(error))
            return False
        return True

    def closeEvent(self, event):
        if self.components.dirty or self.points.dirty or self.overrides.dirty:
            answer = QMessageBox.question(self, self.windowTitle(), tr_msg('Save the changes?'),
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel or (answer == QMessageBox.StandardButton.Yes and not self.save()):
                event.ignore()
                return
        super().closeEvent(event)


class EconomicScenariosDialog(QDialog):
    def __init__(self, main):
        super().__init__()
        self.main = main
        ensureEconomicTables(main.cur)
        self.scenario_id = None
        self.form_dirty = False
        self.setWindowTitle(tr_msg('Economic scenarios'))
        screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        self.resize(820, min(820, available.height() - 80) if available else 820)
        layout = QVBoxLayout(self)
        self.text_info = infoTextEdit(['economic_scenarios_info'], 330)
        self.text_info.setMaximumHeight(120)
        layout.addWidget(self.text_info)

        row = QHBoxLayout()
        self.combo_scenario = QComboBox()
        # the icons of project handling and of "save as" in the table dialogs
        self.btn_new = QPushButton('')
        self.btn_new.setIcon(QIcon(':/images/themes/default/symbologyAdd.svg'))
        self.btn_new.setToolTip(tr_msg('New scenario with the example values'))
        self.btn_delete = QPushButton('')
        self.btn_delete.setIcon(QIcon(':/images/themes/default/symbologyRemove.svg'))
        self.btn_delete.setToolTip(tr_msg('Delete the scenario'))
        self.btn_copy = QPushButton('')
        self.btn_copy.setIcon(QIcon(':/images/themes/default/mActionEditCopy.svg'))
        self.btn_copy.setToolTip(tr_msg('Save as / copy'))
        row.addWidget(QLabel(tr_msg('Scenario')))
        row.addWidget(self.combo_scenario, 1)
        for button in (self.btn_new, self.btn_delete, self.btn_copy):
            row.addWidget(button)
        layout.addLayout(row)
        self.label_active = QLabel(tr_msg('The chosen scenario is the active scenario of the project: the cost optimization, the NPV of a version '
                                          'and the network report start on it.'))
        self.label_active.setWordWrap(True)
        layout.addWidget(self.label_active)

        form = QFormLayout()
        self.spin_interest = QDoubleSpinBox()
        self.spin_interest.setRange(-10, 50)
        self.spin_interest.setDecimals(2)
        self.spin_interest.setSuffix(' %/a')
        self.spin_period = QSpinBox()
        self.spin_period.setRange(1, 200)
        self.spin_period.setSuffix(' a')
        self.check_residual = QCheckBox(tr_msg('linear residual value of the items at the end of the period'))
        self.combo_surface = QComboBox()
        self.combo_boundary = QComboBox()
        for value, label in SYSTEM_BOUNDARIES:
            self.combo_boundary.addItem(tr_msg(label), value)
        self.edit_profile = QLineEdit()
        self.edit_profile.setReadOnly(True)
        self.edit_profile.setPlaceholderText(tr_msg('flat'))
        self.btn_profile = QPushButton('…')
        self.btn_profile.setToolTip(tr_msg('Electricity profile...'))
        self.btn_flat = QPushButton(tr_msg('Flat'))
        self.btn_flat.setToolTip(tr_msg('No profile: the same electricity price in every hour'))
        profile = QHBoxLayout()
        profile.addWidget(self.edit_profile, 1)
        profile.addWidget(self.btn_profile)
        profile.addWidget(self.btn_flat)
        self.spin_threshold = QDoubleSpinBox()
        self.spin_threshold.setRange(0, 100)
        self.spin_threshold.setSuffix(' %')
        self.check_example = QCheckBox(tr_msg('the values are examples'))
        self.edit_description = QLineEdit()
        form.addRow(tr_msg('Interest [%/a]'), self.spin_interest)
        form.addRow(tr_msg('Period [a]'), self.spin_period)
        form.addRow(tr_msg('Residual value'), self.check_residual)
        form.addRow(tr_msg('Default surface'), self.combo_surface)
        form.addRow(tr_msg('Electricity profile file'), profile)
        form.addRow(tr_msg('System boundary'), self.combo_boundary)
        form.addRow(tr_msg('Marginal plant above [% of peak]'), self.spin_threshold)
        form.addRow(tr_msg('Example values'), self.check_example)
        form.addRow(tr_msg('Description'), self.edit_description)
        layout.addLayout(form)

        self.tabs = QTabWidget()
        self.prices = ScenarioTable(main.cur, 'price_groups', PRICE_COLUMNS)
        self.levels = ScenarioTable(main.cur, 'price_levels', LEVEL_COLUMNS)
        self.curves = PriceCurvesWidget(main)
        self.trench = ScenarioTable(main.cur, 'trench_costs', TRENCH_COLUMNS)
        self.tabs.addTab(self.prices, tr_msg('Prices per cost group'))
        self.tabs.addTab(self.levels, tr_msg('Price levels per year'))
        self.tabs.addTab(self.curves, tr_msg('Price curves heat and cold'))
        self.tabs.addTab(self.trench, tr_msg('Trench costs per surface'))
        layout.addWidget(self.tabs, 1)

        buttons = QHBoxLayout()
        self.btn_components = QPushButton(tr_msg('Components…'))
        self.btn_save = QPushButton(tr_msg('Save'))
        self.btn_close = QPushButton(tr_msg('Close'))
        buttons.addWidget(self.btn_components)
        buttons.addStretch()
        buttons.addWidget(self.btn_save)
        buttons.addWidget(self.btn_close)
        layout.addLayout(buttons)

        self.edit_description.textEdited.connect(lambda _: self.setFormDirty())
        for spin in (self.spin_interest, self.spin_threshold, self.spin_period):
            spin.valueChanged.connect(lambda _: self.setFormDirty())
        for check in (self.check_residual, self.check_example):
            check.toggled.connect(lambda _: self.setFormDirty())
        for combo in (self.combo_surface, self.combo_boundary):
            combo.currentIndexChanged.connect(lambda _: self.setFormDirty())
        self.btn_new.clicked.connect(self.newScenario)
        self.btn_delete.clicked.connect(self.deleteScenario)
        self.btn_copy.clicked.connect(self.copyScenario)
        self.btn_profile.clicked.connect(self.profile)
        self.btn_flat.clicked.connect(self.flatProfile)
        self.btn_components.clicked.connect(self.components)
        self.btn_save.clicked.connect(self.save)
        self.btn_close.clicked.connect(self.close)
        self.fillScenarios(activeScenario(main.cur))
        self.combo_scenario.currentIndexChanged.connect(lambda _: self.onScenarioChosen())

    # ---------------------------------------------------------------- scenarios
    def fillScenarios(self, select=None):
        self.combo_scenario.blockSignals(True)
        self.combo_scenario.clear()
        self.main.cur.execute('SELECT id, name FROM public.economic_scenarios ORDER BY id;')
        for row in self.main.cur.fetchall():
            self.combo_scenario.addItem(row['name'], row['id'])
        index = self.combo_scenario.findData(select)
        self.combo_scenario.setCurrentIndex(index if index >= 0 else 0)
        self.combo_scenario.blockSignals(False)
        self.showScenario(self.combo_scenario.currentData())

    def showScenario(self, scenario_id):
        self.scenario_id = scenario_id
        if scenario_id is not None:
            setActiveScenario(self.main.cur, scenario_id)
        self.loadForm()
        for table in (self.prices, self.levels, self.trench):
            table.load(scenario_id)
        self.curves.setScenario(scenario_id)

    def dirty(self):
        return self.form_dirty or self.curves.dirty or any(t.dirty for t in (self.prices, self.levels, self.trench))

    def askSave(self):
        """True to go on (saved or discarded), False to stay"""
        if not self.dirty():
            return True
        answer = QMessageBox.question(self, self.windowTitle(), tr_msg('Save the changes of scenario {}?').format(self.combo_scenario.itemText(self.combo_scenario.findData(self.scenario_id))),
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        return self.save() if answer == QMessageBox.StandardButton.Yes else True

    def onScenarioChosen(self):
        chosen = self.combo_scenario.currentData()
        if chosen == self.scenario_id:
            return
        if not self.askSave():
            self.combo_scenario.blockSignals(True)
            self.combo_scenario.setCurrentIndex(self.combo_scenario.findData(self.scenario_id))
            self.combo_scenario.blockSignals(False)
            return
        self.showScenario(chosen)

    def newScenario(self):
        if not self.askSave():
            return
        name, ok = QInputDialog.getText(self, tr_msg('New scenario'), tr_msg('Name of the new scenario (with the example values)'))
        if ok and name.strip():
            self.fillScenarios(createScenario(self.main.cur, name.strip()))

    def copyScenario(self):
        if self.scenario_id is None or not self.askSave():
            return
        name, ok = QInputDialog.getText(self, tr_msg('Save as / copy'), tr_msg('Name of the copy'), text=self.combo_scenario.currentText() + ' ' + tr_msg('copy'))
        if ok and name.strip():
            self.fillScenarios(copyScenario(self.main.cur, self.scenario_id, name.strip()))

    def deleteScenario(self):
        if self.scenario_id is None:
            return
        if self.combo_scenario.count() <= 1:
            QMessageBox.information(self, self.windowTitle(), tr_msg('The last scenario cannot be deleted.'))
            return
        if QMessageBox.question(self, self.windowTitle(), tr_msg('Delete scenario {} with all its prices, curves, trench and component costs?').format(
                self.combo_scenario.currentText())) != QMessageBox.StandardButton.Yes:
            return
        deleteScenario(self.main.cur, self.scenario_id)
        self.form_dirty = False
        self.fillScenarios(activeScenario(self.main.cur))

    # ---------------------------------------------------------------- form
    def setFormDirty(self):
        self.form_dirty = True

    def loadForm(self):
        widgets = (self.spin_interest, self.spin_period, self.check_residual, self.combo_surface, self.combo_boundary,
                   self.spin_threshold, self.check_example, self.edit_description)
        for widget in widgets:
            widget.blockSignals(True)
        row = {}
        if self.scenario_id is not None:
            self.main.cur.execute('SELECT * FROM public.economic_scenarios WHERE id = %s;', (self.scenario_id,))
            row = self.main.cur.fetchone() or {}
        self.spin_interest.setValue(float(row.get('interest_pct') or 0))
        self.spin_period.setValue(int(row.get('period_a') or 40))
        self.check_residual.setChecked(bool(row.get('residual_value')))
        self.combo_surface.clear()
        for surface in trenchSurfaces(self.main.cur, [row.get('default_surface')]):
            self.combo_surface.addItem(tr_msg(surface), surface)
        self.combo_surface.setCurrentIndex(max(0, self.combo_surface.findData(row.get('default_surface'))))
        self.combo_boundary.setCurrentIndex(max(0, self.combo_boundary.findData(row.get('system_boundary') or '')))
        threshold = row.get('marginal_threshold_pct')
        self.spin_threshold.setValue(5.0 if threshold is None else float(threshold))
        self.check_example.setChecked(bool(row.get('example')))
        self.edit_description.setText(row.get('description') or '')
        self.edit_profile.setText(row.get('el_profile_file') or '')
        for widget in widgets:
            widget.blockSignals(False)
        self.form_dirty = False

    def saveForm(self):
        self.main.cur.execute("""UPDATE public.economic_scenarios SET interest_pct = %s, period_a = %s, residual_value = %s,
            default_surface = %s, system_boundary = %s, marginal_threshold_pct = %s, example = %s, description = %s WHERE id = %s;""",
                              (self.spin_interest.value(), self.spin_period.value(), self.check_residual.isChecked(),
                               self.combo_surface.currentData(), self.combo_boundary.currentData() or None, self.spin_threshold.value(),
                               self.check_example.isChecked(), self.edit_description.text().strip() or None, self.scenario_id))
        self.form_dirty = False

    def save(self):
        """the form and every tab of the shown scenario; False when a value is invalid (nothing of that table written)"""
        if self.scenario_id is None:
            return True
        try:
            for table in (self.prices, self.levels, self.trench):
                [table.rowValues(k) for k in range(table.table.rowCount())]  # a wrong number refuses before anything is written
            if self.form_dirty:
                self.saveForm()
            for table in (self.prices, self.levels, self.trench):
                table.save()
        except ValueError as error:
            QMessageBox.warning(self, self.windowTitle(), str(error))
            return False
        if self.curves.dirty:
            self.curves.save()
        return True

    def profile(self):
        if self.scenario_id is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, tr_msg('Electricity profile'), '', 'Profile (*.csv *.prn *.txt)')
        if not path:
            return
        try:
            name = setProfile(self.main.cur, self.main.config, self.scenario_id, path)
        except ValueError as error:
            QMessageBox.warning(self, tr_msg('Electricity profile'),
                                tr_msg('The profile must have 8760 or 8784 hourly values, the file has {}.').format(error.args[0]))
            return
        self.edit_profile.setText(name)

    def flatProfile(self):
        if self.scenario_id is not None:
            self.main.cur.execute('UPDATE public.economic_scenarios SET el_profile_file = NULL WHERE id = %s;', (self.scenario_id,))
            self.edit_profile.setText('')

    def components(self):
        if self.scenario_id is None:
            return
        self.dlg_components = ComponentsDialog(self.main, self.scenario_id, self.combo_scenario.currentText())
        self.dlg_components.show()

    def closeEvent(self, event):
        if not self.askSave():
            event.ignore()
            return
        super().closeEvent(event)

    def keyPressEvent(self, event):
        # Enter in a table or a field must not close the dialog
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return
        super().keyPressEvent(event)
