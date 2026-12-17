"""Set gross floor area / set load attribute of the customers: invalid input is refused with a message, no SQL runs."""
from unittest import mock

import pytest

from districts import ida_ph


class FakeDialog:
    def __init__(self, existing=True, attribute='name', new_name='', specific_load='30'):
        self.config = {'versionName': 'base1', 'projectName': 'p'}
        self.cur = mock.MagicMock()
        self.radioButton_newAttribute = mock.MagicMock(isChecked=lambda: not existing)
        self.comboBox_attribute = mock.MagicMock(currentData=lambda: attribute)
        self.lineEdit_newAttribute = mock.MagicMock(text=lambda: new_name)
        self.lineEdit_specificLoad = mock.MagicMock(text=lambda: specific_load)
        self.checkBox_allCustomers = mock.MagicMock(isChecked=lambda: True)


@pytest.fixture
def bar(monkeypatch):
    bar = mock.MagicMock()
    monkeypatch.setattr(ida_ph.iface, 'messageBar', lambda: bar)
    monkeypatch.setattr(ida_ph, 'getTableNumericAttr', lambda *a, **k: ['gfa_m2', 'load_w'])
    monkeypatch.setattr(ida_ph, 'getTableAttr', lambda *a, **k: ['name', 'gfa_m2', 'load_w'])
    monkeypatch.setattr(ida_ph, 'closeDialog', lambda dlg: None)
    return bar


def message(bar):
    return bar.pushMessage.call_args.args[1]


@pytest.mark.parametrize('function', [ida_ph.setGFAAttribute, ida_ph.setLoadAttribute])
def test_text_attribute_refused(bar, function):
    dlg = FakeDialog(attribute='name')
    function(dlg, 1)
    # the message names the attribute as the dialog lists it, translated
    assert "'{}'".format(ida_ph.tr('@default', 'name')) in message(bar) and 'not numeric' in message(bar)
    dlg.cur.execute.assert_not_called()


def test_existing_name_as_new_attribute_refused(bar):
    dlg = FakeDialog(existing=False, new_name='gfa_m2')
    ida_ph.setGFAAttribute(dlg, 1)
    assert 'does already exist' in message(bar)
    dlg.cur.execute.assert_not_called()


def test_specific_load_not_a_number(bar):
    dlg = FakeDialog(attribute='load_w', specific_load='abc')
    ida_ph.setLoadAttribute(dlg, 1)
    assert 'not a number' in message(bar)
    dlg.cur.execute.assert_not_called()


def test_numeric_attribute_written(bar):
    dlg = FakeDialog(attribute='load_w', specific_load='30,5')
    ida_ph.setLoadAttribute(dlg, 1)
    bar.pushMessage.assert_not_called()
    assert dlg.cur.execute.call_args.args[1] == {'factor': 30.5}


def test_database_error_reported(bar, monkeypatch):
    import psycopg2
    # the traceback would reach the message log after this test and fail the next one's check for critical messages
    log = mock.MagicMock()
    monkeypatch.setattr(ida_ph, 'QgsMessageLog', log)
    dlg = FakeDialog(attribute='gfa_m2')
    dlg.cur.execute.side_effect = psycopg2.Error('boom')
    ida_ph.setGFAAttribute(dlg, 1)
    assert 'has failed' in message(bar) and 'boom' in message(bar)
    assert 'boom' in log.logMessage.call_args.args[0]
