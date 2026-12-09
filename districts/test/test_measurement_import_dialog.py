# coding=utf-8
"""Measurement import dialog (change measurement-import-fixes): normalised aliases, settings problems without a worker,
the closing message and the problem list."""
from types import SimpleNamespace

from qgis.PyQt.QtWidgets import QTableWidgetItem

from .. import ida_rv, ida_rv_dialog
from ..ida_rv_dialog import MAX_PROBLEMS_SHOWN, ImportMeasuremntsDialog
from ..utility_functions.dialog import checkState, qt_item_flag


def fake_bar(monkeypatch, module):
    messages = []
    bar = SimpleNamespace(pushMessage=lambda title, text, **kwargs: messages.append(text))
    monkeypatch.setattr(module, 'iface', SimpleNamespace(messageBar=lambda: bar))
    return messages


def dialog_with(variables):
    """variables: [(name, alias, checked)]"""
    dlg = ImportMeasuremntsDialog()
    dlg.lineEditSourceName.setText('C:/data')
    for row, (name, alias, checked) in enumerate(variables):
        dlg.tableVars.insertRow(row)
        item = QTableWidgetItem(name)
        item.setFlags(qt_item_flag("ItemIsUserCheckable") | qt_item_flag("ItemIsEnabled"))
        item.setCheckState(checkState() if checked else ida_rv.uncheckState())
        dlg.tableVars.setItem(row, 0, item)
        for column, text in ((1, alias), (2, ''), (3, '')):
            dlg.tableVars.setItem(row, column, QTableWidgetItem(text))
    return dlg


def test_alias_is_normalised_in_the_cell():
    dlg = dialog_with([('tsup', '', True)])
    dlg.tableVars.item(0, 1).setText('T-Sup [°C]')
    assert dlg.tableVars.item(0, 1).text() == 't_sup_c'


def test_settings_of_the_dialog():
    dlg = dialog_with([('tsup', 'supply', True), ('tret', '', True), ('x', '', False)])
    dlg.tableVars.item(1, 2).setText('-5')
    dlg.checkbox_timestep.setChecked(True)
    dlg.interpolation_dt.setText('900')
    dlg.delete_existing_data.setChecked(True)
    settings, problems = ida_rv.importSettings(dlg)
    assert problems == []
    assert [(v['name'], v['alias'], v['min']) for v in settings['variables']] == [('tsup', 'supply', None), ('tret', 'tret', -5.0)]
    assert settings['dt_s'] == 900.0 and settings['delete_all'] and not settings['delete_ids']
    assert settings['feature_type'] == 'customers' and settings['source'] == 'C:/data'


def test_settings_problems_start_no_worker(monkeypatch):
    fake_bar(monkeypatch, ida_rv)
    monkeypatch.setattr(ida_rv, 'newWorker', lambda *a: (_ for _ in ()).throw(AssertionError('no worker')))
    dlg = dialog_with([('a', 'same', True), ('b', 'same', True)])
    dlg.checkbox_timestep.setChecked(True)
    dlg.interpolation_dt.setText('0')
    assert ida_rv.importMeasurementData(dlg, {'versionName': 'v1'}, '') is False
    text = dlg.problems.toPlainText()
    assert not dlg.problems.isHidden() and 'same' in text and len(text.splitlines()) == 2
    dlg = dialog_with([('a', '', False)])
    assert ida_rv.importMeasurementData(dlg, {'versionName': 'v1'}, '') is False
    assert len(dlg.problems.toPlainText().splitlines()) == 1


def test_finished_closes_on_success(monkeypatch):
    messages = fake_bar(monkeypatch, ida_rv_dialog)
    dlg = dialog_with([])
    dlg.show()
    dlg.start_import()
    dlg.update_finished({'ok': True, 'files': 3, 'values': 120, 'tables': ['customer_m_a']})
    assert not dlg.isVisible() and '3' in messages[0] and '120' in messages[0] and 'customer_m_a' in messages[0]


def test_finished_lists_problems_and_stays_open(monkeypatch):
    messages = fake_bar(monkeypatch, ida_rv_dialog)
    dlg = dialog_with([])
    dlg.show()
    dlg.update_finished({'ok': False, 'problems': ['p{}'.format(i) for i in range(MAX_PROBLEMS_SHOWN + 5)]})
    lines = dlg.problems.toPlainText().splitlines()
    assert dlg.isVisible() and not messages
    assert len(lines) == MAX_PROBLEMS_SHOWN + 1 and '5' in lines[-1]
    dlg.close()
