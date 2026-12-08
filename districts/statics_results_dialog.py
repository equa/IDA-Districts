"""Results dialog of the pipe statics (change statics-result-layers): the view of the result layers, the result state,
and the lists of pipes, findings and pads; a click on a row selects the features and zooms to them."""
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from qgis.utils import iface

from .utility_functions import statics_db as sdb
from .utility_functions import statics_result_layers as srl
from .utility_functions import statics_solve_db as ssd
from .utility_functions.iteration_report import openReport
from .utility_functions.statics_result_layers import cyclesSourceLabel
from .utility_functions.translations import tr_msg

ROW_ROLE = Qt.ItemDataRole.UserRole


class NumberItem(QTableWidgetItem):
    """Shows the formatted text, sorts by the value (empty values last)."""

    def __init__(self, value, fmt='{:.2f}'):
        super().__init__('' if value is None else fmt.format(value))
        self.value = value

    def __lt__(self, other):
        a, b = self.value, getattr(other, 'value', None)
        if a is None or b is None:
            return a is not None
        return a < b


def _text(value):
    return QTableWidgetItem('' if value is None else str(value))


class StaticsResultsDialog(QDialog):
    def __init__(self, main):
        super().__init__(main.dlg)
        self.main = main
        self.setWindowTitle(tr_msg('Statics results'))
        self.setModal(False)
        self.resize(900, 520)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr_msg('View:')))
        self.combo_view = QComboBox()
        for view in ssd.resultViews():
            self.combo_view.addItem(srl.viewLabel(view), view)
        top.addWidget(self.combo_view, 1)
        self.btn_report = QPushButton(tr_msg('Report'))
        self.btn_report.setToolTip(tr_msg('HTML report of the last calculation: overview, pipes, flexible pipes, findings, pads and the '
                                          'parameters with their sources'))
        self.btn_report.clicked.connect(lambda: openReport(self, self.main.cur, self.main.config, 'statics'))
        top.addWidget(self.btn_report)
        layout.addLayout(top)
        self.label_state = QLabel()
        self.label_state.setWordWrap(True)
        layout.addWidget(self.label_state)
        self.tabs = QTabWidget()
        self.table_pipes = self._table([tr_msg('Line'), tr_msg('Pipe'), tr_msg('Carrier pipe'), tr_msg('Check'), tr_msg('Load step'),
                                        tr_msg('Friction case'), tr_msg('Utilisation'), tr_msg('Fatigue utilisation'),
                                        tr_msg('Cycles'), tr_msg('Cycles from')])
        self.table_findings = self._table([tr_msg('Severity'), tr_msg('Rule'), tr_msg('Line'), tr_msg('Node'), tr_msg('Text')])
        self.table_pads = self._table([tr_msg('Line'), tr_msg('Pipe'), tr_msg('Start (m)'), tr_msg('Length (m)'),
                                       tr_msg('Thickness (mm)'), tr_msg('Movement (mm)')])
        self.label_pad_sums = QLabel()
        pads = QVBoxLayout()
        pads.addWidget(self.table_pads)
        pads.addWidget(self.label_pad_sums)
        pads_page = QWidget()
        pads_page.setLayout(pads)
        self.tabs.addTab(self.table_pipes, tr_msg('Pipes'))
        self.tabs.addTab(self.table_findings, tr_msg('Findings'))
        self.tabs.addTab(pads_page, tr_msg('Pads'))
        layout.addWidget(self.tabs, 1)
        self.table_pipes.cellClicked.connect(lambda row, col: self.showPipe(row))
        self.table_findings.cellClicked.connect(lambda row, col: self.showFinding(row))
        self.table_pads.cellClicked.connect(lambda row, col: self.showPad(row))
        self.has_results = self.refresh(load_layers=True)
        self.combo_view.currentIndexChanged.connect(lambda i: self.changeView())

    @staticmethod
    def _table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        return table

    @property
    def schema(self):
        return self.main.config['versionName']

    def view(self):
        return self.combo_view.currentData()

    def refresh(self, load_layers=False):
        """Fills the state and the lists; loads the result group when asked. False without a calculation run."""
        cur = self.main.cur
        run = ssd.lastRun(cur, self.schema)
        if run is None:
            self.label_state.setText(tr_msg('No statics results: calculate the version first.'))
            for table in (self.table_pipes, self.table_findings, self.table_pads):
                table.setRowCount(0)
            self.label_pad_sums.setText('')
            self.btn_report.setEnabled(False)
            return False
        self.btn_report.setEnabled(True)
        if load_layers:
            group = srl.resultGroup()
            view = srl.currentView() if group is not None else ssd.VIEW_ENVELOPE
            self._selectView(view)
            srl.loadStaticsResultLayers(self.main.config, cur, view)
        state = ssd.resultState(cur, self.schema)
        text = tr_msg('Results of {}, calculated {}.').format(self.schema, run['run_at'].strftime('%Y-%m-%d %H:%M'))
        if state == sdb.STATE_OUT_OF_DATE:
            text += ' ' + tr_msg('The results are out of date: the model or the inputs changed since; calculate again.')
        self.label_state.setText(text)
        self.fillPipes()
        self.fillFindings()
        self.fillPads()
        return True

    def _selectView(self, view):
        for i in range(self.combo_view.count()):
            data = self.combo_view.itemData(i)
            if data == view or (isinstance(data, (list, tuple)) and tuple(data) == tuple(view)):
                self.combo_view.blockSignals(True)
                self.combo_view.setCurrentIndex(i)
                self.combo_view.blockSignals(False)
                return

    def _view(self):
        view = self.view()
        return view if view == ssd.VIEW_ENVELOPE else tuple(view)

    def changeView(self):
        srl.setResultView(self.main.config, self.main.cur, self._view())
        self.fillPipes()

    def _fill(self, table, rows, cells):
        table.setSortingEnabled(False)
        table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, item in enumerate(cells(r)):
                item.setData(ROW_ROLE, r)
                table.setItem(i, j, item)
        table.setSortingEnabled(True)

    def fillPipes(self):
        rows = ssd.pipeRows(self.main.cur, self.schema, self._view())
        self._fill(self.table_pipes, rows, lambda r: [
            NumberItem(r['line_id'], '{}'), NumberItem(r['model_pipe_id'], '{}'), NumberItem(r['carrier'], '{}'),
            _text(ssd.ruleLabel(r['governing_check'])), _text(srl.stepLabel(r['load_step']) if r['load_step'] else ''), _text(srl.caseLabel(r['friction_case']) if r['friction_case'] else ''),
            NumberItem(r['utilisation']), NumberItem(r['fatigue_utilisation']), NumberItem(r['fatigue_cycles'], '{:.0f}'),
            _text(cyclesSourceLabel(r['fatigue_cycles_source']))])

    def fillFindings(self):
        rows = ssd.findingRows(self.main.cur, self.schema)
        self._fill(self.table_findings, rows, lambda r: [
            _text(ssd.severityLabel(r['severity'])), _text(ssd.ruleLabel(r['rule'])), NumberItem(r['line_id'], '{}'), NumberItem(r['model_node_id'], '{}'),
            _text(r['text'])])

    def fillPads(self):
        rows = ssd.padRows(self.main.cur, self.schema)
        self._fill(self.table_pads, rows, lambda r: [
            NumberItem(r['line_id'], '{}'), NumberItem(r['model_pipe_id'], '{}'), NumberItem(r['start_m']),
            NumberItem(r['length_m']), NumberItem(r['thickness_mm'], '{:.0f}'), NumberItem(r['movement_mm'], '{:.1f}')])
        sums = ssd.padSums(rows)
        self.label_pad_sums.setText(tr_msg('Pad lengths: {}').format(
            ', '.join('{:.0f} mm: {:.1f} m'.format(t, length) for t, length in sums)) if sums else tr_msg('No pads.'))

    # ------------------------------------------------------------ selection on the map
    def _layer(self, kind):
        layers = srl.resultLayers()
        if kind not in layers:
            layers = srl.loadStaticsResultLayers(self.main.config, self.main.cur, self._view()) or {}
        return layers.get(kind)

    def _show(self, kind, expression):
        layer = self._layer(kind)
        if layer is None:
            return None
        layer.selectByExpression(expression)
        if layer.selectedFeatureCount() and iface is not None:
            iface.mapCanvas().zoomToSelected(layer)
        return layer

    def _row(self, table, row):
        item = table.item(row, 0)
        return item.data(ROW_ROLE) if item is not None else None

    def showPipe(self, row):
        r = self._row(self.table_pipes, row)
        if not r:
            return None
        #flexible pipes are rows of their own layer, not elements of the view
        kind = srl.FLEXIBLE if r.get('kind') == 'flexible' else srl.ELEMENTS
        return self._show(kind, '"id" = {}'.format(int(r['id'])))

    def showFinding(self, row):
        r = self._row(self.table_findings, row)
        return self._show(srl.FINDINGS, '"id" = {}'.format(int(r['id']))) if r else None

    def showPad(self, row):
        r = self._row(self.table_pads, row)
        if not r:
            return None
        return self._show(srl.PADS, '"model_pipe_id" = {} AND abs("pad_thickness_mm" - {}) < 0.001 AND abs("pad_length_m" - {}) < 0.001'.format(
            int(r['model_pipe_id']), float(r['thickness_mm']), float(r['length_m'])))
