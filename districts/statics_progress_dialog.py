"""Window of "Calculate statics": what is calculated, the start button, the current step, the progress bar and the
finished steps; the report of the stored results before the start and after the end. The calculation runs as a
QgsTask; the dialog only listens to it, so closing it leaves the task running."""
import time
from typing import Any

from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QListWidget, QProgressBar, QPushButton, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout,
)

from .utility_functions.translations import betaTitle, staticsBetaNote, tr_msg


def clock(seconds):
    seconds = int(seconds)
    return '{}:{:02d}'.format(seconds // 60, seconds % 60)


class StaticsProgressDialog(QDialog):

    def __init__(self, version, parent=None, on_start=None, on_report=None, results=None, on_launch=None,
                 assumptions=None, on_parameters=None):
        """on_start() creates the task and returns it (None: not started), on_launch(task) runs it once the window
        listens to it; results: the text about the
        stored results of the version, None without any (then there is no report before the first calculation);
        assumptions() returns {'rows': [(name, value, source)], 'note': text} of the next run, on_parameters(done)
        opens the statics parameters and calls done() when they are closed"""
        super().__init__(parent)
        self.assumptions, self.on_parameters = assumptions, on_parameters
        self.task: Any = None
        self.on_start, self.on_launch = on_start, on_launch
        self.has_results = results is not None
        self.started = 0.0
        self.step, self.step_started = None, 0.0
        self.running = False
        self.setWindowTitle(betaTitle(tr_msg('Statics calculation of {}').format(version)))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        self.text_about = QTextEdit()
        self.text_about.setReadOnly(True)
        self.text_about.setPlainText(staticsBetaNote() + '\n\n' + tr_msg(
            'Rigid steel pipes: an FE model per connected part (3D beams on non-linear soil springs) with three runs '
            'after EN 13941-1 Table 9: upper friction factored (checks and expansion pads), lower friction '
            'characteristic (movements), upper friction characteristic (manufacturer check). Then the checks, the '
            'fatigue (B1) and the flexible and plastic pipes; the results are written at the end, until then the '
            'previous results stay.'))
        self.text_about.setFixedHeight(150)
        layout.addWidget(self.text_about)
        self.table_assumptions = QTableWidget(0, 3)
        self.table_assumptions.setHorizontalHeaderLabels([tr_msg('Assumption'), tr_msg('Value'), tr_msg('Source')])
        self.table_assumptions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_assumptions.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_assumptions.verticalHeader().hide()
        self.table_assumptions.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table_assumptions.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table_assumptions)
        row = QHBoxLayout()
        self.label_overrides = QLabel()
        row.addWidget(self.label_overrides, 1)
        self.btn_parameters = QPushButton(tr_msg('Statics parameters…'))
        self.btn_parameters.setToolTip(tr_msg('Opens the statics parameters; the list is read again when they are closed.'))
        self.btn_parameters.clicked.connect(self.openParameters)
        row.addWidget(self.btn_parameters)
        layout.addLayout(row)
        visible = assumptions is not None
        for widget in (self.table_assumptions, self.label_overrides, self.btn_parameters):
            widget.setVisible(visible)
        self.btn_parameters.setVisible(visible and on_parameters is not None)
        self.refreshAssumptions()
        self.label_step = QLabel()
        self.label_step.setWordWrap(True)
        font = self.label_step.font()
        font.setBold(True)
        self.label_step.setFont(font)
        layout.addWidget(self.label_step)
        self.label_detail = QLabel()
        self.label_detail.setWordWrap(True)
        layout.addWidget(self.label_detail)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        layout.addWidget(self.bar)
        self.label_time = QLabel()
        layout.addWidget(self.label_time)
        self.list_steps = QListWidget()
        self.list_steps.setMinimumHeight(120)
        layout.addWidget(self.list_steps)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.btn_report = QPushButton(tr_msg('Report'))
        self.btn_report.setToolTip(tr_msg('HTML report of the calculation: overview, pipes, flexible pipes, findings, pads and the '
                                          'parameters with their sources'))
        self.btn_report.setVisible(self.has_results)
        if on_report is not None:
            self.btn_report.clicked.connect(on_report)
        buttons.addWidget(self.btn_report)
        self.btn_start = QPushButton(tr_msg('Start'))
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.start)
        buttons.addWidget(self.btn_start)
        self.btn_background = QPushButton(tr_msg('Run in background'))
        self.btn_background.setToolTip(tr_msg('Closes this window; the calculation goes on and its report opens when it is done.'))
        self.btn_background.clicked.connect(self.hide)
        self.btn_background.hide()
        buttons.addWidget(self.btn_background)
        self.btn_cancel = QPushButton(tr_msg('Close'))
        self.btn_cancel.clicked.connect(self.cancelOrClose)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.label_step.setText(results or tr_msg('No statics results: calculate the version first.'))

    def refreshAssumptions(self):
        """reads the assumptions of the next run again (the parameters may have changed)"""
        if self.assumptions is None:
            return
        data = self.assumptions() or {}
        rows = data.get('rows') or []
        self.table_assumptions.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.table_assumptions.setItem(r, c, QTableWidgetItem(str(text)))
        self.table_assumptions.resizeRowsToContents()
        height = self.table_assumptions.horizontalHeader().height() + 4
        height += sum(self.table_assumptions.rowHeight(r) for r in range(len(rows)))
        self.table_assumptions.setFixedHeight(height)
        self.label_overrides.setText(data.get('note') or '')

    def openParameters(self):
        if self.on_parameters is not None and not self.running:
            self.on_parameters(self.refreshAssumptions)

    def _enableAssumptions(self, enabled):
        self.table_assumptions.setEnabled(enabled)
        self.btn_parameters.setEnabled(enabled)

    def start(self):
        #what the list shows is what the run reads
        self.refreshAssumptions()
        task = self.on_start() if self.on_start is not None else None
        if task is None:
            return
        previous = self.task
        if previous is not None:
            #a second calculation in the same window: the finished task must not drive it any more
            previous.stageChanged.disconnect(self.setStage)
            previous.progressChanged.disconnect(self.setProgress)
        self.task = task
        task.stageChanged.connect(self.setStage)
        task.progressChanged.connect(self.setProgress)
        self.started = time.monotonic()
        self.step, self.step_started = None, self.started
        self.running = True
        self.list_steps.clear()
        self.bar.setValue(0)
        self.btn_start.hide()
        self._enableAssumptions(False)
        #until the new results are written the report would show the previous ones
        self.btn_report.hide()
        self.btn_background.show()
        self.btn_cancel.setText(tr_msg('Cancel'))
        self.timer.start(1000)
        self.setStage(tr_msg('Waiting for the start'), '')
        self.tick()
        if self.on_launch is not None:
            self.on_launch(task)

    def setStage(self, step, detail):
        if not self.running:
            return
        now = time.monotonic()
        if step != self.step:
            self._logStep(now)
            self.step, self.step_started = step, now
            self.label_step.setText(step)
        self.label_detail.setText(detail)

    def _logStep(self, now):
        if self.step is not None:
            self.list_steps.addItem('{}  ({})'.format(self.step, clock(now - self.step_started)))
            self.list_steps.scrollToBottom()

    def setProgress(self, value):
        if self.running:
            self.bar.setValue(int(value))

    def tick(self):
        if self.task is not None:
            self.label_time.setText(tr_msg('Elapsed: {}').format(clock(time.monotonic() - self.started)))

    def cancelOrClose(self):
        if self.running:
            self.btn_cancel.setEnabled(False)
            self.label_detail.setText(tr_msg('Cancelling after the current run …'))
            if self.task is not None:
                self.task.cancel()
        else:
            self.close()

    def finish(self, ok, text):
        """the task is done: shows the summary, or the reason why there are no new results, and the report button
        when the version has results (new or kept); a dialog sent to the background comes back"""
        self._logStep(time.monotonic())
        self.running = False
        self.timer.stop()
        self.tick()
        if ok:
            self.bar.setValue(100)
            self.label_step.setText(tr_msg('Calculation done in {}.').format(clock(time.monotonic() - self.started)))
            self.label_detail.setText(text)
            self.has_results = True
        else:
            self.label_step.setText(text)
            self.label_detail.setText('')
        self.btn_report.setVisible(self.has_results)
        self.btn_start.show()
        self._enableAssumptions(True)
        self.btn_background.hide()
        self.btn_cancel.setText(tr_msg('Close'))
        self.btn_cancel.setEnabled(True)
        self.show()
