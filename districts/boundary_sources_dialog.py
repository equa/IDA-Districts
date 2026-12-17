# coding=utf-8
"""Dialog "Boundary sources" of the connections (OpenSpec change plant-concepts, D1): per connection the source of its
boundary for invoked features: constant (the connection's values), a source file (.prn, the columns of mass flow or
pressure and temperature picked from its header) or the latest simulation run. Saves only the boundary columns, row by
row; the connections table and its template update stay with the connections dialog."""
import os

from qgis.PyQt.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .utility_functions.compat import ItemIsEnabled, ItemIsSelectable
from .utility_functions.feature_boundaries import MODES, prnHeader, resolvedPath, storedPath
from .utility_functions.translations import tr_msg

COL_ID, COL_DESC, COL_CTRL, COL_MODE, COL_FILE, COL_FLOW, COL_TEMP = range(7)


def modeLabel(mode):
    return {'constant': tr_msg('constant (values of the connection)'), 'file': tr_msg('source file'),
            'run': tr_msg('latest simulation run')}[mode]


class BoundarySourcesDialog(QDialog):
    def __init__(self, conn, cur, project_dir, parent=None):
        super().__init__(parent)
        self.conn, self.cur, self.project_dir = conn, cur, project_dir
        self.setWindowTitle(tr_msg('Boundary sources'))
        layout = QVBoxLayout(self)
        info = QLabel(tr_msg('The boundary of a connection in an invoked (standalone) feature: the constant values of the '
                             'connection, an IDA .prn file (first column: hour of the year; mass flow in kg/s, pressure in Pa, '
                             'temperature in °C) or the latest network simulation of the version. The network build is not '
                             'affected.'))
        info.setWordWrap(True)
        layout.addWidget(info)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([tr_msg('Connection'), tr_msg('Description'), tr_msg('Boundary'), tr_msg('Source'),
                                              tr_msg('File'), tr_msg('Column of mass flow or pressure'), tr_msg('Column of temperature')])
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.btn_ok = QPushButton(tr_msg('Save'))
        self.btn_cancel = QPushButton(tr_msg('Cancel'))
        buttons.addWidget(self.btn_ok)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)
        self.btn_ok.clicked.connect(self.save)
        self.btn_cancel.clicked.connect(self.reject)
        self.resize(1000, 400)
        self.load()

    def load(self):
        self.cur.execute("""SELECT id, description, p_ctrl, boundary_mode, boundary_file, boundary_col_flow, boundary_col_temp
            FROM public.connections ORDER BY id;""")
        rows = self.cur.fetchall()
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for col, text in ((COL_ID, row['id']), (COL_DESC, row['description'] or ''),
                              (COL_CTRL, tr_msg('mass flow') if row['p_ctrl'] else tr_msg('pressure'))):
                item = QTableWidgetItem(str(text))
                item.setFlags(ItemIsSelectable | ItemIsEnabled)
                self.table.setItem(r, col, item)
            mode = QComboBox()
            for m in MODES:
                mode.addItem(modeLabel(m), m)
            mode.setCurrentIndex(max(0, mode.findData(row['boundary_mode'] or 'constant')))
            self.table.setCellWidget(r, COL_MODE, mode)
            file_cell = QWidget()
            file_layout = QHBoxLayout(file_cell)
            file_layout.setContentsMargins(0, 0, 0, 0)
            file_label = QLabel(row['boundary_file'] or '')
            browse = QPushButton('…')
            browse.setMaximumWidth(30)
            file_layout.addWidget(file_label, 1)
            file_layout.addWidget(browse)
            file_cell.label = file_label
            self.table.setCellWidget(r, COL_FILE, file_cell)
            for col, value in ((COL_FLOW, row['boundary_col_flow']), (COL_TEMP, row['boundary_col_temp'])):
                combo = QComboBox()
                if value:
                    combo.addItem(value)
                self.table.setCellWidget(r, col, combo)
            self.fillColumns(r, keep=(row['boundary_col_flow'], row['boundary_col_temp']))
            browse.clicked.connect(lambda _=False, r=r: self.chooseFile(r))
            mode.currentIndexChanged.connect(lambda _=0, r=r: self.updateRow(r))
            self.updateRow(r)

    def fillColumns(self, r, keep=(None, None)):
        path = resolvedPath(self.table.cellWidget(r, COL_FILE).label.text(), self.project_dir)
        names = prnHeader(path)[1:] if path and os.path.exists(path) else []
        for col, value in zip((COL_FLOW, COL_TEMP), keep):
            combo = self.table.cellWidget(r, col)
            current = value or combo.currentText()
            combo.clear()
            combo.addItems(names or ([current] if current else []))
            if current:
                combo.setCurrentText(current)

    def chooseFile(self, r):
        path, _ = QFileDialog.getOpenFileName(self, tr_msg('Boundary source file'), self.project_dir, 'IDA (*.prn *.PRN)')
        if path:
            self.table.cellWidget(r, COL_FILE).label.setText(storedPath(path, self.project_dir))
            self.fillColumns(r)

    def updateRow(self, r):
        is_file = self.table.cellWidget(r, COL_MODE).currentData() == 'file'
        for col in (COL_FILE, COL_FLOW, COL_TEMP):
            self.table.cellWidget(r, col).setEnabled(is_file)

    def rowValues(self, r):
        mode = self.table.cellWidget(r, COL_MODE).currentData()
        is_file = mode == 'file'
        return {'id': int(self.table.item(r, COL_ID).text()), 'mode': mode,
                'file': self.table.cellWidget(r, COL_FILE).label.text() or None if is_file else None,
                'flow': self.table.cellWidget(r, COL_FLOW).currentText() or None if is_file else None,
                'temp': self.table.cellWidget(r, COL_TEMP).currentText() or None if is_file else None}

    def problems(self):
        """[(connection id, text)] of file rows without a file or a column"""
        result = []
        for r in range(self.table.rowCount()):
            values = self.rowValues(r)
            if values['mode'] == 'file' and not (values['file'] and values['flow'] and values['temp']):
                result.append((values['id'], tr_msg('a source file needs the file and both columns')))
        return result

    def save(self):
        problems = self.problems()
        if problems:
            from qgis.PyQt.QtWidgets import QMessageBox
            QMessageBox.warning(self, tr_msg('Boundary sources'), '\n'.join('{}: {}'.format(c, t) for c, t in problems))
            return
        for r in range(self.table.rowCount()):
            v = self.rowValues(r)
            self.cur.execute("""UPDATE public.connections SET boundary_mode = %s, boundary_file = %s, boundary_col_flow = %s,
                boundary_col_temp = %s WHERE id = %s;""", (v['mode'], v['file'], v['flow'], v['temp'], v['id']))
        self.conn.commit()
        self.accept()
