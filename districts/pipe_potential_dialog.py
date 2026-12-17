# coding=utf-8
"""Pipe potential dialog (OpenSpec change pipe-potential, D6, D8): the limits with their source, the pairs with
their ΔT and the plants' limits; Calculate in a background task; the results per line with selection and zoom; the
layer group 'Pipe potential' in kg/s or kW."""
import traceback

import psycopg2.extras
from qgis.core import QgsApplication, QgsMessageLog, QgsTask
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)
from qgis.utils import iface

from .statics_results_dialog import NumberItem
from .utility_functions import pipe_potential_db as ppd
from .utility_functions import pipe_potential_layers as ppl
from .utility_functions.compat import MessageCritical, MessageInfo
from .utility_functions.db import dbConnect
from .utility_functions.pair_widgets import comboRow, rowsToRemove, sequenceCombo
from .utility_functions.pipe_pairs import networkSequences
from .utility_functions.pipe_potential import CP
from .utility_functions.translations import tr_msg

ROW_ROLE = Qt.ItemDataRole.UserRole
LIMIT_FIELDS = (('r_max', 1.0, 5000.0, 0), ('v_max', 0.1, 10.0, 2), ('dp_min', 0.0, 10.0, 2))


def limitLabel(key):
    return {'r_max': tr_msg('Max. specific pressure loss R_max [Pa/m]'), 'v_max': tr_msg('Max. velocity v_max [m/s]'),
            'dp_min': tr_msg('Min. differential pressure of a customer Δp_min [bar]')}[key]


def sourceText(source):
    return {ppd.SOURCE_DEFAULT: tr_msg('default (model checks)'), ppd.SOURCE_PROJECT: tr_msg('project'),
            'design': tr_msg('design temperatures'), 'default': tr_msg('default')}.get(source, source or '')


def reasonText(reason):
    """the reasons of pipe_potential_db.outOfDate and of an empty level"""
    return {'not calculated': tr_msg('not calculated'), 'results loaded after the calculation': tr_msg('results loaded after the calculation'),
            'limits changed': tr_msg('limits changed'), 'pairs changed': tr_msg('pairs changed'), 'invalid pair': tr_msg('invalid pair'),
            'outputs missing: p_lines': tr_msg('outputs missing: p_lines'), 'no plant limit': tr_msg('no plant limit'),
            'no path to a plant': tr_msg('no path to a plant')}.get(reason, reason)


class PipePotentialTask(QgsTask):
    """Calculates all pairs on conn (opened in the main thread, used only here) in one transaction.
    on_done(ok, payload): payload is the summary, ('error', text), or None when cancelled (nothing written)."""

    def __init__(self, description, conn, config, limits, pairs, on_done):
        super().__init__(description)
        self.conn, self.config, self.limits, self.pairs, self.on_done = conn, dict(config), limits, pairs, on_done
        self.summary, self.error = None, None

    def run(self):
        try:
            self.conn.autocommit = False
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            summary = ppd.runCalculation(cur, self.config, self.limits, self.pairs,
                                         progress=lambda f: self.setProgress(100 * f), cancelled=self.isCanceled)
            if summary is None or self.isCanceled():
                self.conn.rollback()
                return False
            self.conn.commit()
            self.summary = summary
            return True
        except Exception:
            self.error = traceback.format_exc()
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False

    def finished(self, ok):
        try:
            self.conn.close()
        except Exception:
            pass
        if ok:
            self.on_done(True, self.summary)
        elif self.error is not None:
            self.on_done(False, ('error', self.error))
        else:
            self.on_done(False, None)


def _text(value):
    return QTableWidgetItem('' if value is None else str(value))


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.verticalHeader().setVisible(False)
    return table


def _readOnly(item):
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class PipePotentialDialog(QDialog):
    def __init__(self, main):
        super().__init__(main.dlg)
        self.main = main
        self.task = None
        self.setWindowTitle(tr_msg('Pipe potential of {}').format(main.config['versionName']))
        self.setModal(False)
        self.resize(960, 600)
        self.state = ppd.loadState(main.config)
        layout = QVBoxLayout(self)
        self.label_state = QLabel()
        self.label_state.setWordWrap(True)
        layout.addWidget(self.label_state)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._inputsPage(), tr_msg('Inputs'))
        self.tabs.addTab(self._resultsPage(), tr_msg('Results'))
        layout.addWidget(self.tabs, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel(tr_msg('Unit:')))
        self.combo_unit = QComboBox()
        self.combo_unit.addItems(list(ppl.UNITS))
        bottom.addWidget(self.combo_unit)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        bottom.addWidget(self.progress, 1)
        self.btn_calculate = QPushButton(tr_msg('Calculate'))
        self.btn_cancel = QPushButton(tr_msg('Cancel'))
        self.btn_cancel.setEnabled(False)
        bottom.addWidget(self.btn_calculate)
        bottom.addWidget(self.btn_cancel)
        layout.addLayout(bottom)
        self.btn_calculate.clicked.connect(self.calculate)
        self.btn_cancel.clicked.connect(self.cancel)
        self.combo_unit.currentIndexChanged.connect(lambda i: self.redraw())
        self.table_pairs.itemChanged.connect(self._pairEdited)
        self.has_results = self.refresh(load_layers=True)

    # ------------------------------------------------------------ pages
    def _inputsPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.spins, self.source_labels = {}, {}
        defaults = ppd.defaultLimits()
        for key, low, high, decimals in LIMIT_FIELDS:
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setDecimals(decimals)
            spin.setValue(float(self.state['limits'][key]['value']))
            source = QLabel()
            row = QHBoxLayout()
            row.addWidget(spin)
            row.addWidget(source, 1)
            form.addRow(limitLabel(key), row)
            self.spins[key], self.source_labels[key] = spin, source
            spin.valueChanged.connect(lambda v, k=key: self._limitEdited(k))
        self.spins['v_max'].setToolTip(tr_msg('The dynamic pipe sizing uses {} m/s by default; it does not save its limits.').format(ppd.SIZING_V_MAX))
        self._defaults = {k: v['value'] for k, v in defaults.items()}
        for key in self.spins:
            self._showSource(key)
        layout.addLayout(form)
        layout.addWidget(QLabel(tr_msg('Supply/return pairs: ΔT converts kg/s into kW; a reversed pair (return/supply) is a pair of its own.')))
        self.table_pairs = _table([tr_msg('Supply'), tr_msg('Return'), tr_msg('ΔT [K]'), tr_msg('ΔT from')])
        buttons = QHBoxLayout()
        add, remove = QPushButton(tr_msg('Add pair')), QPushButton(tr_msg('Remove pair'))
        add.clicked.connect(self.addPair)
        remove.clicked.connect(self.removePair)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addWidget(self.table_pairs)
        layout.addLayout(buttons)
        layout.addWidget(QLabel(tr_msg('Energy plants: the largest pressure difference the plant can deliver (empty: level b3 is not calculated).')))
        self.table_plants = _table([tr_msg('Energy plant'), tr_msg('Δp max [bar]')])
        layout.addWidget(self.table_plants)
        self._fillPairs(self.state['pairs'] or ppd.defaultPairs(self.main.cur, self.main.config))
        self._fillPlants()
        return page

    def _resultsPage(self):
        self.table_results = _table([tr_msg('Line'), tr_msg('Pair'), tr_msg('Pipe margin'), tr_msg('Capacity without changing the plant'),
                                     tr_msg('Capacity with plant raise'), tr_msg('Binding limit'), tr_msg('Binding element'),
                                     tr_msg('Time'), tr_msg('Approximate')])
        self.table_results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_results.cellClicked.connect(lambda row, col: self.showLine(row))
        return self.table_results

    # ------------------------------------------------------------ inputs
    def _showSource(self, key):
        edited = abs(self.spins[key].value() - self._defaults[key]) > 1e-9
        self.source_labels[key].setText(sourceText(ppd.SOURCE_PROJECT if edited else ppd.SOURCE_DEFAULT))

    def _limitEdited(self, key):
        self._showSource(key)
        self.showState()

    def limits(self):
        return {key: {'value': spin.value(), 'source': ppd.SOURCE_PROJECT if abs(spin.value() - self._defaults[key]) > 1e-9 else ppd.SOURCE_DEFAULT}
                for key, spin in self.spins.items()}

    def _sequences(self):
        """{seq: label} of all networks of the version, for the dropdowns"""
        cur, config = self.main.cur, self.main.config
        cur.execute('SELECT DISTINCT unnest(network) AS n FROM "{}".energy_plants ORDER BY 1;'.format(self.schema))  # nosec B608
        sequences = {}
        for row in cur.fetchall():
            for seq, label in networkSequences(cur, config, row['n']).items():
                if not sequences.get(seq):
                    sequences[seq] = label
        return dict(sorted(sequences.items()))

    def _fillPairs(self, pairs):
        if not hasattr(self, 'sequences'):
            self.sequences = self._sequences()
        self.table_pairs.blockSignals(True)
        self.table_pairs.setRowCount(len(pairs))
        for i, p in enumerate(pairs):
            for col, key in ((0, 'supply'), (1, 'return')):
                combo = sequenceCombo(self.sequences, p[key])
                combo.activated.connect(lambda _, c=combo: self.table_pairs.setCurrentCell(comboRow(self.table_pairs, c), 0))
                combo.currentIndexChanged.connect(lambda _: self.showState())
                self.table_pairs.setCellWidget(i, col, combo)
            self.table_pairs.setItem(i, 2, _text('{:g}'.format(float(p['dt']))))
            source = _readOnly(_text(sourceText(p.get('dt_source') or 'default')))
            source.setData(ROW_ROLE, p.get('dt_source') or 'default')
            self.table_pairs.setItem(i, 3, source)
        self.table_pairs.blockSignals(False)

    def pairs(self):
        """[{'supply', 'return', 'dt', 'dt_source'}] of the table; ValueError for an invalid row"""
        out = []
        for i in range(self.table_pairs.rowCount()):
            s, r = (self.table_pairs.cellWidget(i, col).currentData() for col in (0, 1))
            dt_item, source = self.table_pairs.item(i, 2), self.table_pairs.item(i, 3)
            try:
                dt = float(dt_item.text().replace(',', '.'))
            except (AttributeError, ValueError):
                raise ValueError(i + 1)
            if s is None or r is None or s == r or dt <= 0:
                raise ValueError(i + 1)
            out.append({'supply': int(s), 'return': int(r), 'dt': dt, 'dt_source': (source.data(ROW_ROLE) if source else None) or ppd.SOURCE_PROJECT})
        return out

    def addPair(self):
        current = []
        try:
            current = self.pairs()
        except ValueError:
            pass
        last = current[-1] if current else {'supply': 1, 'return': 2, 'dt': 15.0}
        self._fillPairs(current + [{'supply': last['return'], 'return': last['supply'], 'dt': last['dt'], 'dt_source': ppd.SOURCE_PROJECT}])
        self.showState()

    def removePair(self):
        for row in rowsToRemove(self.table_pairs):
            self.table_pairs.removeRow(row)
        self.showState()

    def _pairEdited(self, item):
        if item.column() == 2:
            source = self.table_pairs.item(item.row(), 3)
            if source is not None:
                source.setText(sourceText(ppd.SOURCE_PROJECT))
                source.setData(ROW_ROLE, ppd.SOURCE_PROJECT)
            self.redraw()
        self.showState()

    def _fillPlants(self):
        cur = self.main.cur
        cur.execute('SELECT id, {} AS dp FROM "{}".energy_plants ORDER BY id;'.format(ppd.PLANT_LIMIT_COLUMN, self.schema))  # nosec B608
        rows = cur.fetchall()
        self.table_plants.setRowCount(len(rows))
        for i, row in enumerate(rows):
            self.table_plants.setItem(i, 0, _readOnly(_text(row['id'])))
            self.table_plants.setItem(i, 1, _text('' if row['dp'] is None else '{:g}'.format(float(row['dp']))))

    def plantLimits(self):
        """{epid: bar or None}; ValueError for a value that is no positive number"""
        out = {}
        for i in range(self.table_plants.rowCount()):
            epid = int(self.table_plants.item(i, 0).text())
            item = self.table_plants.item(i, 1)
            text = item.text().strip().replace(',', '.') if item is not None else ''
            value = float(text) if text else None
            if value is not None and value <= 0:
                raise ValueError(epid)
            out[epid] = value
        return out

    # ------------------------------------------------------------ state and results
    @property
    def schema(self):
        return self.main.config['versionName']

    def unit(self):
        return self.combo_unit.currentText()

    def deltaTs(self):
        try:
            return {p['supply']: p['dt'] for p in self.pairs()}
        except ValueError:
            return {p['supply']: p['dt'] for p in (self.state['pairs'] or [])}

    def outOfDate(self):
        try:
            pairs = self.pairs()
        except ValueError:
            return ['invalid pair']
        fingerprint = ppd.resultFingerprint(self.main.cur, self.main.config, [(p['supply'], p['return']) for p in pairs])
        return ppd.outOfDate(self.state, self.limits(), pairs, fingerprint)

    def showState(self):
        record = self.state.get('calculation')
        reasons = self.outOfDate()
        if not record:
            text = tr_msg('No pipe potential yet: set the limits and calculate.')
        else:
            text = tr_msg('Pipe potential of {}, calculated {}.').format(self.schema, record['at'].replace('T', ' '))
            if reasons:
                text += ' ' + tr_msg('Out of date ({}): calculate again.').format(', '.join(reasonText(r) for r in reasons))
        self.label_state.setText(text)
        return bool(record) and bool(reasons)

    def refresh(self, load_layers=False):
        """state, result list and (when asked) the layer group; False without results"""
        out_of_date = self.showState()
        rows = ppd.readResults(self.main.cur, self.schema)
        self.fillResults(rows)
        if load_layers and rows:
            ppl.loadPipePotentialLayers(self.main.config, self.main.cur, self.unit(), self.deltaTs(), out_of_date)
        return bool(rows)

    def redraw(self):
        """unit or ΔT changed: list and layers again, no calculation"""
        if self.task is not None:
            return
        try:
            self.state['pairs'] = self.pairs()
            ppd.saveState(self.main.config, self.state)
        except ValueError:
            return
        self.refresh(load_layers=True)

    def _value(self, mdot, supply):
        if mdot is None:
            return None
        if self.unit() == 'kW':
            dt = self.deltaTs().get(supply)
            return float(mdot) * CP * dt / 1000.0 if dt else None
        return float(mdot)

    def fillResults(self, rows):
        table = self.table_results
        table.setSortingEnabled(False)
        table.setRowCount(len(rows))
        fmt = '{:.1f}' if self.unit() == 'kW' else '{:.3f}'
        for i, ((lid, s, r), levels) in enumerate(sorted(rows.items())):
            a, b1, b2, b3 = (levels.get(k) or {} for k in ('a', 'b1', 'b2', 'b3'))
            fixed = None if b2.get('mdot_kg_s') is None or b1.get('mdot_kg_s') is None else min(b1['mdot_kg_s'], b2['mdot_kg_s'])
            raised = None if b3.get('mdot_kg_s') is None or b1.get('mdot_kg_s') is None else min(b1['mdot_kg_s'], b3['mdot_kg_s'])
            binding = b1 if b2.get('mdot_kg_s') is None or (b1.get('mdot_kg_s') is not None and b1['mdot_kg_s'] <= b2['mdot_kg_s']) else b2
            element = (tr_msg('customer {}').format(binding['binding_cid']) if binding.get('binding_cid') is not None
                       else tr_msg('line {}').format(binding['binding_lid']) if binding.get('binding_lid') is not None else '')
            reasons = [x.get('reason') for x in (b2, b3) if x.get('reason')]
            cells = [NumberItem(lid, '{}'), _text('{}/{}'.format(s, r)), NumberItem(self._value(a.get('mdot_kg_s'), s), fmt),
                     NumberItem(self._value(fixed, s), fmt), NumberItem(self._value(raised, s), fmt),
                     _text(ppl.criterionLabel(binding.get('criterion'))), _text(element),
                     _text(binding['time'].strftime('%Y-%m-%d %H:%M') if binding.get('time') else ''),
                     _text(tr_msg('yes') if (b1.get('approximate') or b2.get('approximate')) else '')]
            if reasons:
                cells[4].setToolTip('; '.join(reasonText(x) for x in reasons))
            for j, item in enumerate(cells):
                item.setData(ROW_ROLE, {'lid': lid, 'supply': s})
                table.setItem(i, j, item)
        table.setSortingEnabled(True)

    def showLine(self, row):
        item = self.table_results.item(row, 0)
        data = item.data(ROW_ROLE) if item is not None else None
        layers = ppl.resultLayers()
        layer = layers.get(ppl.CAP_FIXED)
        if not data or layer is None:
            return None
        layer.selectByExpression('"lid" = {} AND "supply" = {}'.format(int(data['lid']), int(data['supply'])))
        if layer.selectedFeatureCount() and iface is not None:
            iface.mapCanvas().zoomToSelected(layer)
        return layer

    # ------------------------------------------------------------ calculation
    def calculate(self):
        if self.task is not None:
            return False
        try:
            pairs = self.pairs()
        except ValueError as e:
            iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('Pair row {}: supply and return must differ and ΔT be positive.').format(e), level=MessageInfo)
            return False
        try:
            plants = self.plantLimits()
        except ValueError as e:
            iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('Energy plant {}: Δp max must be a positive number or empty.').format(e), level=MessageInfo)
            return False
        if not pairs:
            iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('Add at least one supply/return pair.'), level=MessageInfo)
            return False
        ppd.savePlantLimits(self.main.cur, self.schema, plants)
        limits = self.limits()
        self.state.update(limits=limits, pairs=pairs)
        ppd.saveState(self.main.config, self.state)
        # the task gets a connection of its own, opened here: the authentication manager belongs to the main thread
        conn = dbConnect(self.main.config, True)
        if not conn:
            return False
        self.progress.setValue(0)
        self.btn_calculate.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.task = PipePotentialTask(tr_msg('Pipe potential of {}').format(self.schema), conn, self.main.config, limits, pairs, self.taskDone)
        self.task.progressChanged.connect(lambda v: self.progress.setValue(int(v)))
        QgsApplication.taskManager().addTask(self.task)
        return True

    def cancel(self):
        if self.task is not None:
            self.task.cancel()

    def taskDone(self, ok, payload):
        self.task = None
        self.btn_calculate.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        if ok:
            pairs = [(p['supply'], p['return']) for p in self.state['pairs']]
            fingerprint = ppd.resultFingerprint(self.main.cur, self.main.config, pairs)
            self.state['calculation'] = ppd.calculationRecord(self.state['limits'], self.state['pairs'], fingerprint)
            ppd.saveState(self.main.config, self.state)
            self.progress.setValue(100)
            for label, outputs in payload['missing'].items():
                iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('Pair {}: outputs missing: {}').format(label, ', '.join(outputs)), level=MessageInfo)
            if payload['skipped']:
                iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('No line results for the pairs {}.').format(', '.join(payload['skipped'])), level=MessageInfo)
            self.has_results = self.refresh(load_layers=True)
            self.tabs.setCurrentIndex(1)
        elif payload is None:
            iface.messageBar().pushMessage(tr_msg('Info'), tr_msg('Pipe potential cancelled; the previous results are kept.'), level=MessageInfo)
        else:
            QgsMessageLog.logMessage(payload[1], 'Districts', MessageCritical)
            iface.messageBar().pushMessage(tr_msg('Error'), tr_msg('The pipe potential failed; the previous results are kept. See the message log.'), level=MessageCritical)
