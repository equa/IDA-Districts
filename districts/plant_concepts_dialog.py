# coding=utf-8
"""Dialog of a plant concept (OpenSpec change plant-concepts, D4-D6): name, description, the plants of the version it
replaces with their template (only templates offering every connection of the plant; the others disabled with the
missing connections named) and the mapped parameters of the chosen template with the concept's values."""
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QStandardItemModel
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout,
)

from .utility_functions.component_list import readTemplate
from .utility_functions.network_pumps import templatePath
from .utility_functions.plant_concepts import (
    conceptFeature, fittingTemplates, offeredParameters, parameterKey, plantMappings, plantTemplates, templateLayouts, templateNames,
)
from .utility_functions.translations import tr_msg

COL_USE, COL_PLANT, COL_BASE, COL_TEMPLATE = range(4)


def layoutText(missing):
    return ', '.join('{}/{}'.format(t, s) for t, s in missing)


class PlantConceptDialog(QDialog):
    def __init__(self, cur, config, concept, names_taken=(), parent=None):
        super().__init__(parent)
        self.cur, self.config = cur, config
        self.names_taken = set(names_taken)
        self.setWindowTitle(tr_msg('Plant concept'))
        self.layouts = templateLayouts(cur)
        self.names = templateNames(cur)
        self.plants = plantTemplates(cur, config['versionName'])
        self.mappings = plantMappings(cur)
        self.values = {f['id']: dict(f['parameters']) for f in concept['features']}
        chosen = {f['id']: f['template'] for f in concept['features']}

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.edit_name = QLineEdit(concept['name'])
        self.edit_description = QTextEdit(concept.get('description') or '')
        self.edit_description.setMaximumHeight(60)
        form.addRow(tr_msg('Name'), self.edit_name)
        form.addRow(tr_msg('Description'), self.edit_description)
        layout.addLayout(form)
        info = QLabel(tr_msg('Replaced plants get another template; only templates offering every connection of the plant are '
                             'offered, because the estimate feeds these connections with the base run.'))
        info.setWordWrap(True)
        layout.addWidget(info)
        self.table = QTableWidget(len(self.plants), 4)
        self.table.setHorizontalHeaderLabels([tr_msg('Replace'), tr_msg('Plant'), tr_msg('Template of the version'), tr_msg('Template of the concept')])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for r, (fid, base) in enumerate(self.plants.items()):
            use = QCheckBox()
            use.setChecked(fid in chosen)
            self.table.setCellWidget(r, COL_USE, use)
            for col, text in ((COL_PLANT, str(fid)), (COL_BASE, '{}: {}'.format(base, self.names.get(base, '')))):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, col, item)
            combo = QComboBox()
            fits, reasons = fittingTemplates(self.layouts.get(base, []), self.layouts)
            for template in sorted(self.layouts):
                combo.addItem('{}: {}'.format(template, self.names.get(template, '')), template)
                if template in reasons:
                    index = combo.count() - 1
                    model = combo.model()
                    if isinstance(model, QStandardItemModel):
                        model.item(index).setEnabled(False)
                    combo.setItemData(index, tr_msg('missing connections (type/sequence): {}').format(layoutText(reasons[template])),
                                      Qt.ItemDataRole.ToolTipRole)
            combo.setCurrentIndex(max(0, combo.findData(chosen.get(fid, base))))
            combo.currentIndexChanged.connect(lambda _=0, r=r: self.showParameters(r))
            use.toggled.connect(lambda _=False, r=r: self.showParameters(r))
            self.table.setCellWidget(r, COL_TEMPLATE, combo)
        layout.addWidget(self.table)
        self.label_parameters = QLabel()
        layout.addWidget(self.label_parameters)
        self.parameters = QTableWidget(0, 4)
        self.parameters.setHorizontalHeaderLabels([tr_msg('Component'), tr_msg('Parameter'), tr_msg('Template value'), tr_msg('Concept value')])
        layout.addWidget(self.parameters)
        self.label_error = QLabel()
        self.label_error.setStyleSheet('color: #b00020')
        layout.addWidget(self.label_error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.btn_ok = QPushButton(tr_msg('OK'))
        self.btn_cancel = QPushButton(tr_msg('Cancel'))
        buttons.addWidget(self.btn_ok)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)
        self.btn_ok.clicked.connect(self.accept_checked)
        self.btn_cancel.clicked.connect(self.reject)
        self.table.itemSelectionChanged.connect(lambda: self.showParameters(self.table.currentRow()))
        self.parameters.itemChanged.connect(self.storeParameter)
        self.current = None
        self.resize(800, 560)
        if self.plants:
            self.table.selectRow(0)
            self.showParameters(0)

    def rowPlant(self, r):
        return int(self.table.item(r, COL_PLANT).text())

    def rowTemplate(self, r):
        return self.table.cellWidget(r, COL_TEMPLATE).currentData()

    def templateValues(self, template):
        name = '{}_{}'.format(template, self.names.get(template, ''))
        path = templatePath(self.config, 'energy_plant', name)
        if not os.path.exists(path):
            return {}
        lib = self.config.get('pathDistricts')
        return readTemplate(path, lib if lib and os.path.isdir(lib) else None)[1]

    def showParameters(self, r):
        if r is None or r < 0:
            return
        fid, template = self.rowPlant(r), self.rowTemplate(r)
        self.current = fid
        offered = offeredParameters(self.templateValues(template), self.mappings)
        self.label_parameters.setText(tr_msg('Mapped parameters of plant {} on template {}').format(fid, template) if offered else
                                      tr_msg('The template has no parameter of the parameter mapping.'))
        values = self.values.setdefault(fid, {})
        self.parameters.blockSignals(True)
        self.parameters.setRowCount(len(offered))
        for k, (component, parameter, value) in enumerate(offered):
            for col, text in ((0, component), (1, parameter), (2, '{:g}'.format(value) if isinstance(value, float) else str(value))):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.parameters.setItem(k, col, item)
            own = values.get(parameterKey(component, parameter))
            self.parameters.setItem(k, 3, QTableWidgetItem('' if own is None else '{:g}'.format(own)))
        self.parameters.blockSignals(False)
        self.parameters.setEnabled(self.table.cellWidget(r, COL_USE).isChecked())

    def storeParameter(self, item):
        if item.column() != 3 or self.current is None:
            return
        key = parameterKey(self.parameters.item(item.row(), 0).text(), self.parameters.item(item.row(), 1).text())
        text = item.text().strip().replace(',', '.')
        values = self.values.setdefault(self.current, {})
        if not text:
            values.pop(key, None)
            return
        try:
            values[key] = float(text)
        except ValueError:
            self.label_error.setText(tr_msg('{} is not a number').format(item.text()))
            item.setText('')

    def concept(self):
        features = []
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, COL_USE).isChecked():
                fid = self.rowPlant(r)
                features.append(conceptFeature(fid, self.rowTemplate(r), self.values.get(fid)))
        return {'name': self.edit_name.text().strip(), 'description': self.edit_description.toPlainText().strip(), 'checked': True,
                'features': features}

    def problem(self):
        concept = self.concept()
        if not concept['name']:
            return tr_msg('The concept needs a name.')
        if concept['name'] in self.names_taken:
            return tr_msg('A concept named {} exists already.').format(concept['name'])
        if not concept['features']:
            return tr_msg('Choose at least one plant to replace.')
        for feature in concept['features']:
            base = self.plants.get(feature['id'])
            _, reasons = fittingTemplates(self.layouts.get(base, []), self.layouts)
            if feature['template'] in reasons:
                return tr_msg('Template {} lacks connections of plant {}: {}').format(feature['template'], feature['id'], layoutText(reasons[feature['template']]))
        return None

    def accept_checked(self):
        problem = self.problem()
        if problem:
            self.label_error.setText(problem)
            return
        self.accept()
