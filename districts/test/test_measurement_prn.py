# coding=utf-8
"""Change measurement-import-fixes: header rule, numeric rows and names of the measurement .prn files."""
import pytest

from ..utility_functions.measurement_prn import (
    MeasurementFileError, aliasProblems, fileId, headerNames, normaliseName, prnFiles, readPrn, selectableNames,
    variableColumn,
)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    return str(path)


def problem(path):
    with pytest.raises(MeasurementFileError) as info:
        readPrn(path)
    return info.value.key, info.value.values


@pytest.mark.parametrize('header, selectable', [
    ('# time a b', ['a', 'b']),
    ('#Time TAir RelHum', ['tair', 'relhum']),
    ('# time order a b', ['a', 'b']),
    ('time a b', ['a', 'b']),
    ('# TIME Order A', ['a']),
])
def test_header_layouts(header, selectable):
    assert selectableNames(headerNames(header)) == selectable


def test_values_by_header_position(tmp_path):
    for header, row, expected in [('# time a b', '0.0 1.0 2.0', (1.0, 2.0)),
                                  ('# time order a b', '0.0 0 1.0 2.0', (1.0, 2.0)),
                                  ('# time b a', '0.0 2.0 1.0', (1.0, 2.0))]:
        names, data = readPrn(write(tmp_path, '1.prn', header + '\n' + row + '\n'))
        a = data[0, variableColumn(names, 'a', '1.prn')]
        b = data[0, variableColumn(names, 'b', '1.prn')]
        assert (a, b) == expected, header


def test_blank_and_comment_lines_are_skipped(tmp_path):
    names, data = readPrn(write(tmp_path, '1.prn', '# time a\n0 1\n\n   \n# note\n1 2\n\n'))
    assert data.tolist() == [[0, 1], [1, 2]]


def test_column_count_mismatch(tmp_path):
    key, values = problem(write(tmp_path, '1.prn', '# time order a b\n0 1 2\n'))
    assert key == 'column_count' and values['header'] == 4 and values['row'] == 3 and values['line'] == 2


def test_non_numeric_value_names_the_line(tmp_path):
    key, values = problem(write(tmp_path, '2.prn', '# time a\n0 1\n1 2\n2 3\n3 x\n'))
    assert key == 'not_numeric' and values == {'file': '2.prn', 'line': 5}


def test_no_rows_and_no_header(tmp_path):
    assert problem(write(tmp_path, '1.prn', '# time a\n\n\n'))[0] == 'no_rows'
    assert problem(write(tmp_path, '2.prn', '0 1\n1 2\n'))[0] == 'no_header'
    assert problem(write(tmp_path, '3.prn', ''))[0] == 'no_header'


def test_times_must_increase(tmp_path):
    assert problem(write(tmp_path, '1.prn', '# time a\n0 1\n1 1\n1 2\n2 3\n'))[0] == 'time_not_increasing'


def test_missing_and_double_variable():
    with pytest.raises(MeasurementFileError) as info:
        variableColumn(['time', 'a'], 'b', '1.prn')
    assert info.value.key == 'variable_missing'
    with pytest.raises(MeasurementFileError) as info:
        variableColumn(['time', 'a', 'a'], 'a', '1.prn')
    assert info.value.key == 'variable_twice'


def test_file_id():
    assert fileId('C:/data/12.prn') == 12
    assert fileId('12.5.prn') is None and fileId('abc.PRN') is None and fileId('-3.prn') is None


def test_directory_takes_only_prn_files(tmp_path):
    write(tmp_path, '1.prn', '# time a\n0 1\n')
    write(tmp_path, '2.PRN', '# time a\n0 1\n')
    write(tmp_path, 'readme.txt', 'x')
    (tmp_path / 'sub.prn').mkdir()
    assert [p.replace('\\', '/').split('/')[-1] for p in prnFiles(str(tmp_path))] == ['1.prn', '2.PRN']
    assert prnFiles(str(tmp_path / 'missing')) == []


def test_normalised_names():
    assert normaliseName('T-Sup [°C]') == 't_sup_c'
    assert normaliseName('  Tsup ') == 'tsup'
    assert normaliseName('--') == ''


def test_alias_problems():
    assert aliasProblems(['a', 'b'], 'customers') == []
    keys = dict((k, n) for k, n in aliasProblems(['', 't_m_sup', 'x' * 60, 't_sup', 't_sup'], 'energy_plants'))
    assert set(keys) == {'name_empty', 'name_m', 'name_long', 'name_twice'} and keys['name_twice'] == 't_sup'
    # 63 bytes is the limit: customer_m_ has 11
    assert aliasProblems(['x' * 52], 'customers') == [] and aliasProblems(['x' * 53], 'customers')[0][0] == 'name_long'
