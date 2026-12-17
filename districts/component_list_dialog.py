# coding=utf-8
"""Dialog "Component list": the costed components of the plant and customer templates with their type, size source and
stage rule (OpenSpec change component-costs, D1)."""
import copy

from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout,
)

from .network_pumps_dialog import splitTemplateKey, templateKey
from .utility_functions.compat import ItemIsEditable, ItemIsEnabled, ItemIsSelectable, SelectRows
from .utility_functions.component_costs import projectTemplateNames
from .utility_functions.component_list import (
    FEATURES, PEAKS, SIZE_SOURCES, STAGE_RULES, detectProject, ensureComponentList, entryKey, markMissing, mergeDetection, newEntry,
    removeEntry, saveComponentList,
)
from .utility_functions.economic_data import BASE_COMPONENTS, COMPONENT_LABELS
from .utility_functions.network_pumps import templatePath
from .utility_functions.template_graph import templateComponents
from .utility_functions.translations import tr, tr_msg

COLUMNS = ('feature', 'template', 'component', 'type', 'size_source', 'expr', 'unit', 'stage_rule', 'name', 'source')
EDITABLE = ('expr', 'unit', 'name')
SOURCE_LABELS = {'parameter': 'parameter', 'formula': 'formula', 'peak': 'simulated peak', 'count': 'count'}
STAGE_LABELS = {'steps': 'grows in steps', 'all_stages': 'sized for all stages'}


def combo(values, labels, current):
    widget = QComboBox()
    for value in values:
        widget.addItem(tr_msg(labels.get(value, value)), value)
    widget.setCurrentIndex(max(0, widget.findData(current)))
    return widget


def componentTypes():
    return [c['component'] for c in BASE_COMPONENTS]


class ComponentListDialog(QDialog):
    def __init__(self, config, cur, parent=None):
        super().__init__(parent)
        self.config = config
        self.templates = projectTemplateNames(cur)
        self.data = ensureComponentList(config, self.templates)
        self.saved = copy.deepcopy(self.data)
        self.setWindowTitle(tr_msg('Component list'))
        self.resize(1150, 480)
        layout = QVBoxLayout(self)
        info = QTextEdit()
        info.setReadOnly(True)
        info.setMaximumHeight(110)
        info.setHtml(tr_msg('<b>Costed components</b> of the plant and customer templates, the same for every version. Each entry is costed '
                            'for every feature using its template, with the cost of its type in the scenario (dialog Components). The size comes '
                            'from a template parameter, a formula of parameters (e.g. pi*rTank^2*hTank, units converted in the formula), the '
                            'simulated peak of the plant (heat or cold) or a count. Grows in steps: a later stage buys the increase; sized for '
                            'all stages: bought once for the largest size. Valves and expansion vessels are not proposed: the substation and '
                            'plant prices include them.'))
        layout.addWidget(info)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([tr_msg(h) for h in ('Feature type', 'Template', 'Component name', 'Type', 'Size from', 'Parameter, formula or peak',
                                                                    'Unit', 'Stages', 'Name', 'Source')])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        layout.addWidget(self.table)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(70)
        layout.addWidget(self.log)
        buttons = QHBoxLayout()
        self.btn_detect = QPushButton(tr_msg('Detect'))
        self.btn_add = QPushButton(tr_msg('Add...'))
        self.btn_remove = QPushButton(tr_msg('Remove'))
        self.btn_ok = QPushButton(tr_msg('OK'))
        self.btn_cancel = QPushButton(tr_msg('Cancel'))
        for button in (self.btn_detect, self.btn_add, self.btn_remove):
            buttons.addWidget(button)
        buttons.addStretch()
        buttons.addWidget(self.btn_ok)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)
        self.btn_detect.clicked.connect(self.detect)
        self.btn_add.clicked.connect(self.add)
        self.btn_remove.clicked.connect(self.remove)
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        self.fill()

    def fill(self):
        self.table.setRowCount(0)
        for entry in self.data['entries']:
            row = self.table.rowCount()
            self.table.insertRow(row)
            size = entry.get('size') or {}
            values = {'feature': tr('@default', entry['feature']), 'template': entry['template'], 'component': entry['component'],
                      'expr': size.get('expr', ''), 'unit': size.get('unit', ''), 'name': entry.get('name', ''),
                      'source': tr_msg('found') if entry.get('source') == 'found' else tr_msg('added')}
            for col, key in enumerate(COLUMNS):
                if key == 'type':
                    self.table.setCellWidget(row, col, combo(componentTypes(), COMPONENT_LABELS, entry['type']))
                    continue
                if key == 'size_source':
                    self.table.setCellWidget(row, col, combo(SIZE_SOURCES, SOURCE_LABELS, size.get('source')))
                    continue
                if key == 'stage_rule':
                    self.table.setCellWidget(row, col, combo(STAGE_RULES, STAGE_LABELS, entry.get('stage_rule')))
                    continue
                item = QTableWidgetItem(str(values.get(key, '')))
                item.setFlags(ItemIsSelectable | ItemIsEnabled | (ItemIsEditable if key in EDITABLE else ItemIsSelectable))
                if entry.get('missing'):
                    item.setForeground(QBrush(QColor('gray')))
                    item.setToolTip(tr_msg('The component no longer exists in the template; it is not costed.'))
                elif entry.get('concept_only'):
                    # a template only plant concepts use (change plant-concepts D11)
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                    item.setToolTip(tr_msg('Only plant concepts use this template; no plant of the version is costed with it.'))
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.log.setPlainText('\n'.join(tr_msg('{} template {}: component {} no longer exists.').format(tr('@default', e['feature']), e['template'], e['component'])
                                        for e in self.data['entries'] if e.get('missing')))

    def readEdits(self):
        """type, size, stage rule and name of every row from the table"""
        for row, entry in enumerate(self.data['entries']):
            cells = {key: col for col, key in enumerate(COLUMNS)}
            entry['type'] = self.table.cellWidget(row, cells['type']).currentData()
            size = dict(entry.get('size') or {})
            size['source'] = self.table.cellWidget(row, cells['size_source']).currentData()
            for key in ('expr', 'unit'):
                item = self.table.item(row, cells[key])
                size[key] = item.text().strip() if item else ''
            entry['size'] = size
            entry['stage_rule'] = self.table.cellWidget(row, cells['stage_rule']).currentData()
            item = self.table.item(row, cells['name'])
            entry['name'] = (item.text().strip() if item else '') or entry.get('name')

    def detect(self):
        self.readEdits()
        found, warnings = detectProject(self.config, self.templates)
        before = {entryKey(e) for e in self.data['entries']}
        self.data = markMissing(self.config, mergeDetection(self.data, found))
        added = [e for e in self.data['entries'] if entryKey(e) not in before]
        self.fill()
        lines = [tr_msg('{} template {}: file not found ({}).').format(tr('@default', f), t, w[1]) for f, t, w in warnings]
        lines.append(tr_msg('Detection: {} new entries.').format(len(added)))
        self.log.append('\n'.join(lines))

    def add(self):
        self.readEdits()
        dlg = AddComponentDialog(self.config, self.templates, self)
        if dlg.exec():
            entry = dlg.entry()
            if entry and entryKey(entry) not in {entryKey(e) for e in self.data['entries']}:
                self.data['entries'].append(entry)
                self.data['removed'] = [key for key in self.data['removed'] if tuple(key) != entryKey(entry)]
                self.fill()

    def remove(self):
        self.readEdits()
        for row in sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True):
            self.data = removeEntry(self.data, self.data['entries'][row])
        self.fill()

    def accept(self):
        self.readEdits()
        names = [e['name'] for e in self.data['entries']]
        if len(names) != len(set(names)):
            self.log.append(tr_msg('Every entry needs its own name: overrides of single components refer to it.'))
            return
        saveComponentList(self.config, self.data)
        super().accept()


class AddComponentDialog(QDialog):
    """adds a component of a template with its type, size source and stage rule"""

    def __init__(self, config, templates, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle(tr_msg('Add a costed component'))
        form = QFormLayout(self)
        self.combo_template = QComboBox()
        for feature in FEATURES:
            for t_name in templates.get(feature, []):
                self.combo_template.addItem('{}: {}'.format(tr('@default', feature), t_name), templateKey(feature, t_name))
        self.combo_component = QComboBox()
        self.combo_type = combo(componentTypes(), COMPONENT_LABELS, 'heat_exchanger')
        self.combo_source = combo(SIZE_SOURCES, SOURCE_LABELS, 'parameter')
        self.edit_expr = QLineEdit()
        self.edit_expr.setPlaceholderText(tr_msg('parameter name, formula, heat / cold, or a number'))
        self.edit_unit = QLineEdit('kW')
        self.combo_stage = combo(STAGE_RULES, STAGE_LABELS, 'all_stages')
        form.addRow(tr_msg('Template'), self.combo_template)
        form.addRow(tr_msg('Component'), self.combo_component)
        form.addRow(tr_msg('Type'), self.combo_type)
        form.addRow(tr_msg('Size from'), self.combo_source)
        form.addRow(tr_msg('Parameter, formula or peak'), self.edit_expr)
        form.addRow(tr_msg('Unit'), self.edit_unit)
        form.addRow(tr_msg('Stages'), self.combo_stage)
        buttons = QHBoxLayout()
        ok, cancel = QPushButton(tr_msg('OK')), QPushButton(tr_msg('Cancel'))
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        form.addRow(buttons)
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.combo_template.currentIndexChanged.connect(self.fillComponents)
        self.components: dict = {}
        self.fillComponents()

    def fillComponents(self):
        self.combo_component.clear()
        data = splitTemplateKey(self.combo_template.currentData())
        self.components = {}
        if data:
            try:
                self.components = templateComponents(templatePath(self.config, *data))
            except OSError:
                self.components = {}
        for comp, (typ, _) in sorted(self.components.items()):
            self.combo_component.addItem('{} ({})'.format(comp, typ), comp)

    def entry(self):
        data, comp = splitTemplateKey(self.combo_template.currentData()), self.combo_component.currentData()
        expr = self.edit_expr.text().strip()
        if not data or not comp or not expr:
            return None
        source = self.combo_source.currentData()
        if source == 'peak' and expr not in PEAKS:
            expr = 'heat'
        return newEntry(data[0], data[1], comp, self.combo_type.currentData(), source, expr, self.edit_unit.text().strip(),
                        self.combo_stage.currentData(), source='added', ida_type=self.components.get(comp, ('', []))[0])
