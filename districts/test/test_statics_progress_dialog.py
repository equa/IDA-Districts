"""Window of "Calculate statics": start, steps, progress, cancel, the end of the task and the report of stored
results, with a fake task."""
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtWidgets import QAbstractItemView

from districts.statics_progress_dialog import StaticsProgressDialog, clock


class FakeTask(QObject):
    stageChanged = pyqtSignal(str, str)
    progressChanged = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


def started(task, **kwargs):
    dlg = StaticsProgressDialog('base', on_start=lambda: task, **kwargs)
    dlg.btn_start.click()
    return dlg


def steps(dlg):
    return [dlg.list_steps.item(i).text() for i in range(dlg.list_steps.count())]


def test_nothing_runs_before_start(qgis_app):
    task = FakeTask()
    calls = []

    def start():
        calls.append(True)
        return task
    launched = []
    dlg = StaticsProgressDialog('base', on_start=start, on_launch=launched.append)
    dlg.show()
    assert dlg.text_about.isReadOnly() and 'EN 13941-1' in dlg.text_about.toPlainText()
    assert calls == [] and dlg.btn_start.isVisible() and not dlg.btn_background.isVisible()
    #no stored results: no report yet
    assert not dlg.btn_report.isVisible()
    task.stageChanged.emit('Part 1', '')
    assert steps(dlg) == [] and dlg.bar.value() <= 0
    dlg.btn_start.click()
    assert calls == [True] and launched == [task] and not dlg.btn_start.isVisible() and dlg.btn_background.isVisible()
    task.stageChanged.emit('Part 1', '')
    assert dlg.label_step.text() == 'Part 1'


def test_close_without_start(qgis_app):
    task = FakeTask()
    dlg = StaticsProgressDialog('base', on_start=lambda: task)
    dlg.show()
    dlg.btn_cancel.click()
    assert not dlg.isVisible() and not task.cancelled


def test_start_refused(qgis_app):
    dlg = StaticsProgressDialog('base', on_start=lambda: None)
    dlg.show()
    dlg.btn_start.click()
    assert dlg.btn_start.isVisible() and not dlg.running


def test_report_of_stored_results(qgis_app):
    task = FakeTask()
    opened = []
    dlg = StaticsProgressDialog('base', on_start=lambda: task, on_report=lambda: opened.append(True),
                                results='Results of base, calculated 2026-12-01 10:00.')
    dlg.show()
    assert dlg.label_step.text().startswith('Results of base') and dlg.btn_report.isVisible()
    dlg.btn_report.click()
    assert opened == [True]
    #while a calculation runs the report is away; a cancelled one keeps the previous results and their report
    dlg.btn_start.click()
    assert not dlg.btn_report.isVisible()
    dlg.finish(False, 'cancelled')
    assert dlg.btn_report.isVisible() and dlg.btn_start.isVisible()


def test_second_start_in_the_same_window(qgis_app):
    first, second = FakeTask(), FakeTask()
    tasks = [first, second]
    dlg = StaticsProgressDialog('base', on_start=lambda: tasks.pop(0))
    dlg.show()
    dlg.btn_start.click()
    first.stageChanged.emit('Part 1', '')
    dlg.finish(True, 'done')
    dlg.btn_start.click()
    assert steps(dlg) == [] and dlg.bar.value() == 0 and dlg.running
    first.stageChanged.emit('late', '')
    assert dlg.label_step.text() != 'late'
    second.stageChanged.emit('Part 1 again', '')
    assert dlg.label_step.text() == 'Part 1 again'


def test_steps_and_progress(qgis_app):
    task = FakeTask()
    dlg = started(task)
    assert 'base' in dlg.windowTitle()
    task.stageChanged.emit('Part 1 of 2: 5 pipes', 'lower friction')
    task.progressChanged.emit(42.5)
    assert dlg.label_step.text() == 'Part 1 of 2: 5 pipes' and dlg.label_detail.text() == 'lower friction'
    assert dlg.bar.value() == 42
    #a new detail of the same step is no new entry; a new step logs the previous one with its time
    task.stageChanged.emit('Part 1 of 2: 5 pipes', 'upper friction')
    task.stageChanged.emit('Part 2 of 2: 3 pipes', '')
    logged = steps(dlg)
    assert len(logged) == 2 and logged[1].startswith('Part 1 of 2: 5 pipes  (')


def test_cancel_then_close(qgis_app):
    task = FakeTask()
    dlg = started(task)
    dlg.show()
    dlg.btn_cancel.click()
    assert task.cancelled and not dlg.btn_cancel.isEnabled()
    dlg.finish(False, 'cancelled')
    assert dlg.isVisible() and dlg.label_step.text() == 'cancelled'
    assert dlg.btn_cancel.isEnabled() and not dlg.btn_background.isVisible() and not dlg.btn_report.isVisible()
    #after the end the signals of a reused task change nothing
    task.stageChanged.emit('late', '')
    assert dlg.label_step.text() == 'cancelled'
    dlg.btn_cancel.click()
    assert not dlg.isVisible()


def test_success_shows_summary_and_report(qgis_app):
    task = FakeTask()
    opened = []
    dlg = started(task, on_report=lambda: opened.append(True))
    assert not dlg.btn_report.isVisibleTo(dlg)
    task.stageChanged.emit('Writing the results', '')
    #sent to the background, it comes back at the end
    dlg.hide()
    dlg.finish(True, 'Statics calculated: 3 parts')
    assert dlg.isVisible() and dlg.bar.value() == 100
    assert dlg.label_detail.text() == 'Statics calculated: 3 parts'
    assert steps(dlg)[-1].startswith('Writing the results')
    assert dlg.btn_report.isVisible() and not dlg.btn_background.isVisible()
    dlg.btn_report.click()
    assert opened == [True]
    dlg.btn_cancel.click()
    assert not dlg.isVisible()


def test_background_hides_without_cancel(qgis_app):
    task = FakeTask()
    dlg = started(task)
    dlg.show()
    dlg.btn_background.click()
    assert not dlg.isVisible() and not task.cancelled


def test_assumptions_listed_and_read_again(qgis_app):
    """the window lists what the run assumes; the parameters open from it and the list is read again when they
    close; while a calculation runs neither can be used (change statics-assumptions)"""
    task = FakeTask()
    state: dict = {'rows': [('Design temperature', '120 °C (no simulation results)', 'EN 253'), ('Operation', 'unknown', 'Table 14')],
             'note': 'Overrides by location: 0 sections, 2 points.'}
    opened = []
    dlg = StaticsProgressDialog('base', on_start=lambda: task, assumptions=lambda: state, on_parameters=opened.append)
    dlg.show()
    table = dlg.table_assumptions

    def cells():
        return [[table.item(r, c).text() for c in range(3)] for r in range(table.rowCount())]
    assert cells() == [list(r) for r in state['rows']] and dlg.label_overrides.text() == state['note']
    assert table.isVisible() and dlg.btn_parameters.isVisible() and dlg.btn_parameters.isEnabled()
    #read-only: no cell can be edited
    assert table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    dlg.btn_parameters.click()
    assert len(opened) == 1
    state['rows'][1] = ('Operation', 'continuous', 'Table 14')
    opened[0]()
    assert cells()[1] == ['Operation', 'continuous', 'Table 14']
    dlg.btn_start.click()
    assert not dlg.btn_parameters.isEnabled() and not table.isEnabled()
    dlg.btn_parameters.click()
    dlg.openParameters()
    assert len(opened) == 1
    dlg.finish(True, 'done')
    assert dlg.btn_parameters.isEnabled() and table.isEnabled()


def test_window_without_assumptions(qgis_app):
    dlg = StaticsProgressDialog('base', on_start=lambda: None)
    dlg.show()
    assert not dlg.table_assumptions.isVisible() and not dlg.btn_parameters.isVisible()


def test_clock():
    assert clock(0) == '0:00' and clock(75.4) == '1:15' and clock(3600) == '60:00'
