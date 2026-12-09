"""Measurement import of the import tab as a background worker (change measurement-import-fixes, design D2, D4-D6):
every file and table is checked first, then all deletes and inserts run in one transaction."""
import hashlib
import os
from typing import Any

import numpy as np
import psycopg2
import psycopg2.extras
from qgis.PyQt.QtCore import QObject, QRunnable, pyqtSignal, pyqtSlot

from .utility_functions.db import StringIteratorIO, dbConnect
from .utility_functions.debug_log import dprint
from .utility_functions.measurement_prn import (
    MeasurementFileError, fileId, interpolationHours, prnFiles, readPrn, tableName, variableColumn,
)
from .utility_functions.translations import tr, tr_msg
from .utility_functions.workers import closesOwnConnection


def problemText(key, values):
    """user text of a problem key of measurement_prn"""
    if key == 'no_header':
        return tr_msg("{file}: the first line must be the header with the column names!").format(**values)
    if key == 'column_count':
        return tr_msg("{file}, line {line}: {row} values, but the header has {header} columns!").format(**values)
    if key == 'not_numeric':
        return tr_msg("{file}, line {line}: a value is not a number!").format(**values)
    if key == 'no_rows':
        return tr_msg("{file} has no data rows!").format(**values)
    if key == 'time_not_increasing':
        return tr_msg("{file}: the times in the first column must increase from row to row!").format(**values)
    if key == 'variable_missing':
        return tr_msg("{file} has no column {variable}!").format(**values)
    if key == 'variable_twice':
        return tr_msg("{file} has the column {variable} twice!").format(**values)
    if key == 'name_empty':
        return tr_msg("A selected variable has no name!")
    if key == 'name_m':
        return tr_msg("The name {name} must not contain _m_!").format(**values)
    if key == 'name_long':
        return tr_msg("The name {name} is too long for a table name!").format(**values)
    if key == 'name_twice':
        return tr_msg("Two selected variables have the name {name}!").format(**values)
    return key


def indexName(table):
    # index names share the schema's namespace and are truncated at 63 bytes like table names: a hash keeps them apart
    return '{}_{}_fid_time'.format(table[:44], hashlib.md5(table.encode('utf-8')).hexdigest()[:8])


def timestamps(base_time, hours):
    return np.datetime64(base_time, 'ms') + np.round(np.asarray(hours) * 3600000).astype('timedelta64[ms]')


class ImportSignals(QObject):
    progress = pyqtSignal(int)
    status = pyqtSignal(str)
    finished = pyqtSignal(object)
    error = pyqtSignal(str)


class WorkerImportMeasurements(QRunnable):
    """settings: importSettings of ida_rv plus base_time (1 January of the simulated year) and srid"""

    def __init__(self, config, settings):
        super().__init__()
        self.signals = ImportSignals()
        self.settings = settings
        self.schema = config['versionName']
        # newWorker hands out a worker only with a connection, so run() always has a cursor
        self.cur: Any = None
        # opened here: dbConnect reads the QGIS authentication database, which belongs to the main thread
        self.conn = dbConnect(config, True)
        if self.conn:
            self.conn.autocommit = False
            self.cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    @pyqtSlot()
    @closesOwnConnection
    def run(self):
        try:
            parsed, tables, problems = self.check()
            if problems:
                self.conn.rollback()
                self.signals.finished.emit({'ok': False, 'problems': problems})
                return
            result = self.write(parsed, tables)
            self.conn.commit()
            self.signals.progress.emit(100)
            self.signals.finished.emit(result)
        except Exception as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            self.signals.finished.emit({'ok': False, 'problems': [
                tr_msg("The import failed and nothing was written: {}").format(e)]})

    def feature_label(self):
        return tr('@default', self.settings['feature_type'])

    def check(self):
        """(parsed files, table states, problems); nothing is written"""
        s = self.settings
        source = s['source']
        if not source or not os.path.exists(source):
            return [], {}, [tr_msg("Please select a file or directory!")]
        files = prnFiles(source)
        if not files:
            return [], {}, [tr_msg("There is no .prn file in {}!").format(source)]
        problems = []
        parsed = []
        by_id = {}
        for k, path in enumerate(files):
            name = os.path.basename(path)
            self.signals.status.emit(tr_msg("checking {}").format(name))
            self.signals.progress.emit(int(30 * k / len(files)))
            fid = fileId(path)
            if fid is None:
                problems.append(tr_msg("The file name ({}) must be an ID, which refers to the {} layer!").format(
                    name, self.feature_label()))
                continue
            if fid in by_id:
                problems.append(tr_msg("The files {} and {} stand for the same ID {}!").format(by_id[fid], name, fid))
                continue
            by_id[fid] = name
            try:
                names, data = readPrn(path)
            except MeasurementFileError as e:
                problems.append(problemText(e.key, e.values))
                continue
            values = {}
            for variable in s['variables']:
                try:
                    values[variable['name']] = data[:, variableColumn(names, variable['name'], name)]
                except MeasurementFileError as e:
                    problems.append(problemText(e.key, e.values))
            parsed.append({'file': name, 'fid': fid, 'hours': data[:, 0], 'values': values})
        if by_id:
            self.cur.execute('SELECT id FROM "{}"."{}" WHERE id = ANY(%s);'.format(  # nosec B608
                self.schema, s['feature_type']), (sorted(by_id),))
            present = {row['id'] for row in self.cur.fetchall()}
            for fid in sorted(set(by_id) - present):
                problems.append(tr_msg("The ID ({}) is not present in the feature layer ({})!").format(
                    fid, self.feature_label()))
        tables = {}
        for variable in s['variables']:
            table = tableName(s['feature_type'], variable['alias'])
            column = '$' + variable['alias']
            self.cur.execute('SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s;',
                             (self.schema, table))
            columns = [row['column_name'] for row in self.cur.fetchall()]
            old_column = bool(columns) and column not in columns
            if old_column and not s['delete_all']:
                old = [c for c in columns if c.startswith('$')]
                problems.append(tr_msg("Table {} has the column {} of an older import; check '{}' to re-create it!").format(
                    table, old[0] if old else '?', tr('@default', 'delete_data_selected_variables')))
            tables[variable['alias']] = {'exists': bool(columns), 'recreate': old_column}
        return parsed, tables, problems

    def write(self, parsed, tables):
        s = self.settings
        cur = self.cur
        ids = [p['fid'] for p in parsed]
        geometry = 'LineStringZ' if s['feature_type'] == 'lines' else 'PointZ'
        for variable in s['variables']:
            table = tableName(s['feature_type'], variable['alias'])
            state = tables[variable['alias']]
            if state['recreate']:
                cur.execute('DROP TABLE "{}"."{}";'.format(self.schema, table))
            cur.execute("""CREATE TABLE IF NOT EXISTS "{s}"."{t}"
(
    id serial,
    fid INTEGER,
    time timestamp,
    geom geometry({g},{srid}),
    "{c}" numeric,
    CONSTRAINT "{t}_pkey" PRIMARY KEY (id));""".format(s=self.schema, t=table, g=geometry, srid=s['srid'],  # nosec B608
                                                       c='$' + variable['alias']))
            if s['delete_all'] and state['exists'] and not state['recreate']:
                cur.execute('TRUNCATE "{}"."{}";'.format(self.schema, table))
            elif s['delete_ids']:
                cur.execute('DELETE FROM "{}"."{}" WHERE fid = ANY(%s);'.format(self.schema, table), (ids,))  # nosec B608
            cur.execute('CREATE INDEX IF NOT EXISTS "{}" ON "{}"."{}" (fid, time);'.format(indexName(table), self.schema, table))
            # older imports wrote explicit ids without advancing the sequence
            cur.execute("""SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE(MAX(id), 0) + 1, false)
                FROM "{}"."{}";""".format(self.schema, table), ('"{}"."{}"'.format(self.schema, table),))  # nosec B608
        cur.execute('SELECT id, geom FROM "{}"."{}" WHERE id = ANY(%s);'.format(self.schema, s['feature_type']),  # nosec B608
                    (ids,))
        geoms = {row['id']: row['geom'] for row in cur.fetchall()}
        steps = max(1, len(parsed) * len(s['variables']))
        step = 0
        count = 0
        for p in parsed:
            self.signals.status.emit(tr_msg("writing {}").format(p['file']))
            for variable in s['variables']:
                values = np.clip(p['values'][variable['name']],
                                 -np.inf if variable['min'] is None else variable['min'],
                                 np.inf if variable['max'] is None else variable['max'])
                hours = p['hours']
                if s['dt_s']:
                    hours_out = interpolationHours(hours[0], hours[-1], s['dt_s'])
                    values = np.interp(hours_out, hours, values)
                    hours = hours_out
                count += len(values)
                self.copy(tableName(s['feature_type'], variable['alias']), '$' + variable['alias'], p['fid'],
                          geoms.get(p['fid']), timestamps(s['base_time'], hours), values)
                step += 1
                self.signals.progress.emit(30 + int(70 * step / steps))
        dprint('measurement import', len(parsed), count)
        return {'ok': True, 'files': len(parsed), 'values': count,
                'tables': [tableName(s['feature_type'], v['alias']) for v in s['variables']]}

    def copy(self, table, column, fid, geom, times, values):
        # FORMAT csv reads an unquoted empty field as NULL, not \N
        geom_text = geom if geom else ''
        rows = StringIteratorIO('{}|{}|{}|{}\n'.format(fid, str(t).replace('T', ' '), geom_text, repr(float(v)))
                                for t, v in zip(times, values))
        with self.conn.cursor() as cursor:
            cursor.copy_expert('COPY "{}"."{}" (fid, time, geom, "{}") FROM STDIN WITH (FORMAT csv, DELIMITER \'|\')'.format(
                self.schema, table, column), rows)


def newWorker(config, settings):
    """the worker, or None without a DB connection (dbConnect has shown the error)"""
    worker = WorkerImportMeasurements(config, settings)
    return worker if worker.conn else None
