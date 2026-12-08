"""Progress of "Calculate statics": what is calculated, the current step, the progress bar and the finished steps; at
the end the summary and the report. The calculation runs as a QgsTask; the dialog only listens to it, so closing it
leaves the task running."""
import time

from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QProgressBar, QPushButton, QVBoxLayout,
)

from .utility_functions.translations import tr_msg


def clock(seconds):
    seconds = int(seconds)
    return '{}:{:02d}'.format(seconds // 60, seconds % 60)


class StaticsProgressDialog(QDialog):

    def __init__(self, task, version, parent=None, on_report=None):
        super().__init__(parent)
        self.task = task
        self.started = time.monotonic()
        self.step, self.step_started = None, self.started
        self.running = True
        self.setWindowTitle(tr_msg('Statics calculation of {}').format(version))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        about = QLabel(tr_msg(
            'Rigid steel pipes: an FE model per connected part (3D beams on non-linear soil springs) with three runs '
            'after EN 13941-1 Table 9: upper friction factored (checks and expansion pads), lower friction '
            'characteristic (movements), upper friction characteristic (manufacturer check). Then the checks, the '
            'fatigue (B1) and the flexible and plastic pipes; the results are written at the end, until then the '
            'previous results stay.'))
        about.setWordWrap(True)
        layout.addWidget(about)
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
        self.btn_report.hide()
        if on_report is not None:
            self.btn_report.clicked.connect(on_report)
        buttons.addWidget(self.btn_report)
        self.btn_background = QPushButton(tr_msg('Run in background'))
        self.btn_background.setToolTip(tr_msg('Closes this window; the calculation goes on and its report opens when it is done.'))
        self.btn_background.clicked.connect(self.hide)
        buttons.addWidget(self.btn_background)
        self.btn_cancel = QPushButton(tr_msg('Cancel'))
        self.btn_cancel.clicked.connect(self.cancelOrClose)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)
        task.stageChanged.connect(self.setStage)
        task.progressChanged.connect(self.setProgress)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.setStage(tr_msg('Waiting for the start'), '')
        self.tick()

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
        self.label_time.setText(tr_msg('Elapsed: {}').format(clock(time.monotonic() - self.started)))

    def cancelOrClose(self):
        if self.running:
            self.btn_cancel.setEnabled(False)
            self.label_detail.setText(tr_msg('Cancelling after the current run …'))
            self.task.cancel()
        else:
            self.close()

    def finish(self, ok, text):
        """the task is done: shows the summary with the report button, or the reason why there are no new results;
        a dialog sent to the background comes back"""
        self._logStep(time.monotonic())
        self.running = False
        self.timer.stop()
        self.tick()
        if ok:
            self.bar.setValue(100)
            self.label_step.setText(tr_msg('Calculation done in {}.').format(clock(time.monotonic() - self.started)))
            self.label_detail.setText(text)
            self.btn_report.show()
        else:
            self.label_step.setText(text)
            self.label_detail.setText('')
        self.btn_background.hide()
        self.btn_cancel.setText(tr_msg('Close'))
        self.btn_cancel.setEnabled(True)
        self.show()
