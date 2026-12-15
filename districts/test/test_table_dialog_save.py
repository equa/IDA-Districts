# coding=utf-8
"""Saving a row of the generic sub-table dialog (e.g. the layers of a pipe construction): an edited number with a
decimal comma is saved as a number, and a failing save says so instead of leaving the dialog silently open.

    python -m pytest test/test_table_dialog_save.py -v
"""
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QComboBox, QTableWidgetItem

from districts.ida_resources import saveContent
from districts.utility_functions.db import deleteOrphanSubRows
from districts.utility_functions.dialog import TableDialog, copyTableRow
from districts.utility_functions.translations import tr

COLUMNS = ['sequence', 'materialid', 'thickness']
DROPDOWNS = [[1, 'public', 'materials', 'id', 'name']]


class Cursor:
    def __init__(self, fail=False):
        self.sql, self.fail = [], fail

    def execute(self, sql, args=None):
        self.sql.append(sql)
        if self.fail and sql.startswith('DELETE'):
            raise Exception('invalid input syntax for type numeric')

    def fetchone(self):
        return {'max': 10}


def layer_dialog(thickness):
    """One layer as showFilteredTableContent shows it, its thickness then edited by the user."""
    dlg = TableDialog('layers', ['sequence', 'material', 'thickness'], False, False, False, False)
    dlg.tableWidget.setRowCount(1)
    for col, value in ((0, '1'), (2, '0.04')):
        item = QTableWidgetItem()
        item.setText(tr('@default', value))
        item.setData(Qt.ItemDataRole.UserRole, value)
        dlg.tableWidget.setItem(0, col, item)
    box = QComboBox()
    box.addItem('3:steel', 3)
    dlg.tableWidget.setCellWidget(0, 1, box)
    dlg.traceTableValues = []  # no trace: nothing to check
    dlg.tableWidget.item(0, 2).setText(thickness)
    dlg.show()
    return dlg


def save(dlg, cur):
    return saveContent('', cur, {}, dlg, '7', 'pipe_layers', COLUMNS, 'WHERE pipe_construction_id =', DROPDOWNS, False)


def test_edited_thickness_saved(qgis_app):
    cur, dlg = Cursor(), layer_dialog('0.05')
    save(dlg, cur)
    assert 'VALUES(11,7,1,3,0.05);' in cur.sql[-1] and not dlg.isVisible()


def test_single_layer_saved_in_debug_mode(qgis_app, monkeypatch):
    # the debug output read the second row of the table: AttributeError for a construction with one layer
    monkeypatch.setattr('districts.ida_resources.debug_enabled', lambda: True)
    cur, dlg = Cursor(), layer_dialog('0.05')
    save(dlg, cur)
    assert 'VALUES(11,7,1,3,0.05);' in cur.sql[-1] and not dlg.isVisible()


def test_decimal_comma_saved_as_number(qgis_app):
    cur, dlg = Cursor(), layer_dialog('0,05')
    save(dlg, cur)
    assert 'VALUES(11,7,1,3,0.05);' in cur.sql[-1] and not dlg.isVisible()


def test_failed_save_reported(qgis_app, errors):
    errors.clear()
    dlg = layer_dialog('0.05')
    assert save(dlg, Cursor(fail=True)) is False
    reported = errors.all()
    # the expected critical messages must not reach the error check of a later test
    errors.clear()
    assert dlg.isVisible() and any('message bar' in m for m in reported)


def test_copied_row_selected(qgis_app):
    """'Save as' selects the copy: the selection stayed on the original, whose sub table 'Open' then edited."""
    dlg = TableDialog('bundles', ['id', 'description'], True, False, True, False)
    dlg.tableWidget.setRowCount(2)
    for row, (key, text) in enumerate(((1, 'single'), (2, 'twin'))):
        dlg.tableWidget.setItem(row, 0, QTableWidgetItem(str(key)))
        dlg.tableWidget.setItem(row, 1, QTableWidgetItem(text))
    dlg.traceTableValues = []
    dlg.tableWidget.selectRow(1)
    copyTableRow(Cursor(), dlg, 1, [], False, [])
    assert dlg.tableWidget.currentRow() == 0
    assert [dlg.tableWidget.item(0, col).text() for col in (0, 1)] == ['3', 'twin']


def test_orphan_sub_rows_deleted():
    """the sub rows a cancelled copy left behind go; a table without sub table is not touched"""
    cur = Cursor()
    deleteOrphanSubRows('pipe_bundle_types', ['bundle_pipes', [], [], 'WHERE pipe_bundle_type_id =', 'ORDER BY sequence'], cur)
    assert cur.sql == ['DELETE FROM public.bundle_pipes WHERE pipe_bundle_type_id NOT IN (SELECT id FROM public.pipe_bundle_types);']
    deleteOrphanSubRows('materials', ['', [], [], '', ''], cur)
    assert len(cur.sql) == 1
