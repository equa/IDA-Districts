"""Measurement .prn files of the import tab (change measurement-import-fixes): header, numeric rows, names.
Pure functions without QGIS or DB, so the tests cover them directly."""
import os
import re

import numpy as np

# PostgreSQL truncates longer identifiers silently, which would merge two tables
MAX_IDENTIFIER_BYTES = 63
TABLE_PREFIX = {'customers': 'customer_m_', 'energy_plants': 'energy_plant_m_', 'lines': 'line_m_'}


class MeasurementFileError(Exception):
    """A file problem: key (see measurement_import.FILE_PROBLEMS) and the values of its placeholders"""

    def __init__(self, key, **values):
        super().__init__(key, values)
        self.key = key
        self.values = values


def normaliseName(text):
    return re.sub(r'[^a-z0-9]+', '_', str(text).lower()).strip('_')


def headerNames(line):
    """normalised column names of a header line; column 0 is the time"""
    tokens = line.split()
    if tokens and tokens[0] == '#':
        tokens = tokens[1:]
    elif tokens and tokens[0].startswith('#'):
        tokens[0] = tokens[0][1:]
    return [normaliseName(t) for t in tokens]


def selectableNames(names):
    """the variables a file offers: neither the time column nor 'order', each name once"""
    seen = []
    for name in names[1:]:
        if name and name != 'order' and name not in seen:
            seen.append(name)
    return seen


def _isNumber(text):
    try:
        float(text)
    except ValueError:
        return False
    return True


def readHeader(path):
    with open(path, encoding='utf-8', errors='replace') as handle:
        return headerNames(handle.readline())


def readPrn(path):
    """(names, data) of a measurement file: data has one row per time and one column per header name"""
    file = os.path.basename(path)
    with open(path, encoding='utf-8', errors='replace') as handle:
        header = handle.readline()
        names = headerNames(header)
        if not names or all(_isNumber(t) for t in header.split()):
            raise MeasurementFileError('no_header', file=file)
        rows = []
        for lineno, line in enumerate(handle, 2):
            tokens = line.split()
            if not tokens or tokens[0].startswith('#'):
                continue
            if len(tokens) != len(names):
                raise MeasurementFileError('column_count', file=file, line=lineno, header=len(names), row=len(tokens))
            try:
                rows.append([float(t) for t in tokens])
            except ValueError:
                raise MeasurementFileError('not_numeric', file=file, line=lineno) from None
    if not rows:
        raise MeasurementFileError('no_rows', file=file)
    data = np.array(rows, dtype=float)
    if len(data) > 1 and not np.all(np.diff(data[:, 0]) > 0):
        raise MeasurementFileError('time_not_increasing', file=file)
    return names, data


def variableColumn(names, name, file):
    """column of a selected variable in a file's header"""
    columns = [i for i, n in enumerate(names) if i > 0 and n == name]
    if not columns:
        raise MeasurementFileError('variable_missing', file=file, variable=name)
    if len(columns) > 1:
        raise MeasurementFileError('variable_twice', file=file, variable=name)
    return columns[0]


def fileId(path):
    """the feature id a file name stands for, or None; '12.5.prn' is not id 12"""
    stem = os.path.splitext(os.path.basename(path))[0]
    return int(stem) if stem.isdigit() else None


def prnFiles(source):
    """the .prn files of a source (a file or a directory; other files and subdirectories are ignored)"""
    if os.path.isfile(source):
        return [source]
    if os.path.isdir(source):
        return sorted(os.path.join(source, n) for n in os.listdir(source)
                      if n.lower().endswith('.prn') and os.path.isfile(os.path.join(source, n)))
    return []


def interpolationHours(start_h, end_h, dt_s):
    """time axis [h] of the interpolated measurement data: steps of dt_s seconds (the unit of the dialog, as in
    load results) on full multiples of the step, covering start_h..end_h"""
    dt = dt_s / 3600
    return np.arange(start_h - start_h % dt, end_h - end_h % dt + dt, dt)


def tableName(feature_type, name):
    return TABLE_PREFIX[feature_type] + name


def aliasProblems(aliases, feature_type):
    """[(key, name)] of the normalised aliases of the selected variables"""
    problems = []
    for alias in aliases:
        if not alias:
            problems.append(('name_empty', alias))
        elif '_m_' in alias:
            problems.append(('name_m', alias))
        elif len(tableName(feature_type, alias).encode('utf-8')) > MAX_IDENTIFIER_BYTES:
            problems.append(('name_long', alias))
    for alias in sorted({a for a in aliases if a and aliases.count(a) > 1}):
        problems.append(('name_twice', alias))
    return problems
