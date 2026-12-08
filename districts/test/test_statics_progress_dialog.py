"""Progress dialog of "Calculate statics": steps, progress, cancel and the end of the task, with a fake task."""
from qgis.PyQt.QtCore import QObject, pyqtSignal

from districts.statics_progress_dialog import StaticsProgressDialog, clock


class FakeTask(QObject):
    stageChanged = pyqtSignal(str, str)
    progressChanged = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


def steps(dlg):
    return [dlg.list_steps.item(i).text() for i in range(dlg.list_steps.count())]


def test_steps_and_progress(qgis_app):
    task = FakeTask()
    dlg = StaticsProgressDialog(task, 'base')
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
    dlg = StaticsProgressDialog(task, 'base')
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
    dlg = StaticsProgressDialog(task, 'base', on_report=lambda: opened.append(True))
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
    dlg = StaticsProgressDialog(task, 'base')
    dlg.show()
    dlg.btn_background.click()
    assert not dlg.isVisible() and not task.cancelled


def test_clock():
    assert clock(0) == '0:00' and clock(75.4) == '1:15' and clock(3600) == '60:00'
