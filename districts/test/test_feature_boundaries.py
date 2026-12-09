# coding=utf-8
"""Boundary sources of a connection (OpenSpec change plant-concepts): the series of a file, the coverage and the
start-up days, the .prn written for the model and the invoked wrapper bound to a SOURCE-FILE (no database, no IDA)."""
import numpy as np
import pytest

from districts.utility_functions.feature_boundaries import (
    BoundaryError, coveredSeries, loadPrnData, readPrnColumns, seriesFromFile, sfMacroWithSources, storedPath, wrapperWithSources,
    writeBoundaryPrn,
)

WRAPPER = '''((MACRO-OBJECT :N "Energy_plant_1" :T DISTRICTS-MACRO)
 (:IREF :N "11_1_10_1" :F 192)
 (:IREF :N "11_1_10_3" :F 192))
((MODEL :N "11_1_10_1" :T PMT2\\m\\u\\x)
 (:VAR :N |M_var| :B (-1 M 0))
 ((CONNECTOR :N |term_a|)
  (:VAR :N |inStream(T)| :B 70)))
((SOURCE-CONSTANT :N "11_1_10_1_M" :T CONSTANT)
 (:PAR :N X :V -0.1))
((MODEL :N "11_1_10_3" :T PMT2\\m\\u\\x)
 (:VAR :N |P_var| :B (-1 P 0))
 ((CONNECTOR :N |term_a|)
  (:VAR :N |inStream(T)| :B 30)))
((SOURCE-CONSTANT :N "11_1_10_3_P" :T CONSTANT)
 (:PAR :N X :V 100000))
((MACRO-OBJECT :N "sf-macro" :T DISTRICTS-MACRO))
(CONNECTIONS
 (("Energy_plant_1" "11_1_10_3") ("11_1_10_3" |term_b|) 0 2 NIL)
 (("11_1_10_3" P) ("11_1_10_3_P" LINK) 0 0 NIL)
 (("Energy_plant_1" "11_1_10_1") ("11_1_10_1" |term_b|) 0 2 NIL)
 (("11_1_10_1" M) ("11_1_10_1_M" LINK) 0 0 NIL))'''


def test_wrapper_bound_to_a_source_file():
    """the mass flow and the inflow temperature come from the file; the constant and its link are gone; the other
    connection keeps its constant"""
    text = wrapperWithSources(WRAPPER, {'11_1_10_1': ('C:\\p\\b 1.prn', 'M')})
    assert '(:VAR :N |M_var| :B (:SYSTEM "sf-macro" "11_1_10_1_src" FLOW))' in text
    assert '(:VAR :N |inStream(T)| :B (:SYSTEM "sf-macro" "11_1_10_1_src" TEMP))' in text
    assert '(SOURCE-FILE' not in text  # the source files go into the feature's sf-macro
    idm, idc = sfMacroWithSources(';IDA\n(DOCUMENT-HEADER :TYPE DISTRICTS-MACRO)', ';IDA\n(SELF-FRAME)', {'11_1_10_1': ('C:\\p\\b 1.prn', 'M')})
    assert '(SOURCE-FILE :DOCUMENT-PATH "C:\\\\p\\\\b 1.prn"' in idm and ':N "11_1_10_1_src"' in idm and ':SLOT ("11_1_10_1_src")' in idc
    assert '"11_1_10_1_M"' not in text
    assert '(("Energy_plant_1" "11_1_10_1") ("11_1_10_1" |term_b|) 0 2 NIL)' in text
    assert '"11_1_10_3_P"' in text and '(:VAR :N |inStream(T)| :B 30)' in text
    assert text.count('(') == text.count(')')
    both = wrapperWithSources(WRAPPER, {'11_1_10_1': ('a.prn', 'M'), '11_1_10_3': ('b.prn', 'P')})
    assert '(:VAR :N |P_var| :B (:SYSTEM "sf-macro" "11_1_10_3_src" FLOW))' in both and 'SOURCE-CONSTANT' not in both
    assert both.count('(') == both.count(')')


def test_wrapper_saved_by_ida():
    """a wrapper saved by IDA holds the variables' current values"""
    saved = WRAPPER.replace('|M_var| :B', '|M_var| :V -0.1 :B').replace('|inStream(T)| :B 70', '|inStream(T)| :V 70.0 :B 70')
    text = wrapperWithSources(saved, {'11_1_10_1': ('a.prn', 'M')})
    assert '(:VAR :N |M_var| :V -0.1 :B (:SYSTEM "sf-macro" "11_1_10_1_src" FLOW))' in text
    assert '(:VAR :N |inStream(T)| :V 70.0 :B (:SYSTEM "sf-macro" "11_1_10_1_src" TEMP))' in text


def test_wrapper_without_the_connection_is_refused():
    with pytest.raises(BoundaryError, match='11_1_10_9'):
        wrapperWithSources(WRAPPER, {'11_1_10_9': ('a.prn', 'M')})


def test_file_columns_by_name_and_sign(tmp_path):
    path = tmp_path / 'measured.prn'
    path.write_text('# time T_ret m_ret\n0 40 2.0\n1 41 2.5\n2 42 3.0\n')
    hours, flow, temp = readPrnColumns(str(path), 'M_RET', 't_ret')
    assert list(hours) == [0, 1, 2] and list(flow) == [2.0, 2.5, 3.0] and list(temp) == [40, 41, 42]
    supply = {'type': 1, 'mdot': 0.1, 'boundary_col_flow': 'm_ret', 'boundary_col_temp': 'T_ret'}
    assert list(seriesFromFile(str(path), supply)[1]) == [-2.0, -2.5, -3.0]  # the wrapper's sign of a supply
    assert list(seriesFromFile(str(path), dict(supply, type=2))[1]) == [2.0, 2.5, 3.0]
    with pytest.raises(BoundaryError, match='flow'):
        readPrnColumns(str(path), 'flow', 'T_ret')


def test_coverage_and_start_up_days():
    hours = np.arange(24.0, 72.0)  # 2 January 00:00 to 3 January 23:00
    flow, temp = hours * 0 + 1.0, hours.copy()
    with pytest.raises(BoundaryError, match='needs 0 to 48'):
        coveredSeries(hours, flow, temp, 0, 48, label='connection 7_1_6_1')
    h, f, t = coveredSeries(hours, flow, temp, 24, 71, startup_h=0)
    assert h[0] == 0 and len(h) == 72 and list(t[:24]) == list(temp[:24])  # the first day repeated before it
    assert list(np.diff(h)) == [1.0] * 71
    assert len(coveredSeries(hours, flow, temp, 24, 71)[0]) == 48


def test_prn_written_and_paths(tmp_path):
    path = tmp_path / 'b.prn'
    writeBoundaryPrn(str(path), [0, 1], [-0.5, -0.25], [70, 69.5])
    assert path.read_text().splitlines() == ['0.000000\t-0.5\t70', '1.000000\t-0.25\t69.5']
    project = str(tmp_path)
    assert storedPath(str(tmp_path / 'data' / 'm.prn'), project) == 'data\\m.prn' or storedPath(
        str(tmp_path / 'data' / 'm.prn'), project) == 'data/m.prn'
    assert storedPath('Z:\\elsewhere\\m.prn', project) == 'Z:\\elsewhere\\m.prn'


def test_simulation_period_with_more_attributes():
    import datetime
    from districts.utility_functions.feature_boundaries import simulationPeriod, withSimulationPeriod
    text = ('((SIMULATION_DATA :N SIMULATION_DATA)\n ((SIMULATION_PHASE :N STARTUP-PHASE)\n  (:PAR :N FROM-TIME :V 3849984000)\n'
            '  (:PAR :N TO-TIME :V 3850070400))\n ((SIMULATION_PHASE :N CALCULATION-PHASE)\n'
            '  (:PAR :N FROM-TIME :V 3849984000 :IE 3.8500704E9)\n  (:PAR :N TO-TIME :V 3850070400)\n  (:PAR :N OUTPUT-STEP :V 0.1)))')
    day = (datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 2))
    changed = withSimulationPeriod(text, {'startup': day, 'calc': day})
    assert simulationPeriod(changed) == {'startup': day, 'calc': day} and ':IE 3.8500704E9)' in changed


def test_model_files_keep_crlf(tmp_path):
    from districts.utility_functions.feature_boundaries import readModel, writeModel
    path = tmp_path / 'm.idm'
    path.write_bytes(b';IDA 5.2 Data UTF-8\r\n(A)\r\n')
    text, crlf = readModel(str(path))
    assert crlf and text == ';IDA 5.2 Data UTF-8\n(A)\n'
    writeModel(str(path), text + '(B)\n', crlf)
    assert path.read_bytes() == b';IDA 5.2 Data UTF-8\r\n(A)\r\n(B)\r\n'


def test_form_without_the_replaced_constants():
    from districts.utility_functions.feature_boundaries import formWithoutConstants
    form = ('(EQUATION-FRAME :AT ((667 240)) :R (28 10) :SLOT ("11_1_10_1_M") :NAME "11_1_10_1_M" :DATA SOURCE-CONSTANT) \n'
            '(CONNECTION-LINE :AT ((635 240) (606 240)) :FIRST-LINK ("11_1_10_1" (1.0 0.5) M) :LAST-LINK ("11_1_10_1_M" (0 0.5) LINK)) \n'
            '(EQUATION-FRAME :AT ((667 280)) :R (28 10) :SLOT ("11_1_10_2_M") :NAME "11_1_10_2_M" :DATA SOURCE-CONSTANT) \n'
            '(EQUATION-FRAME :AT ((500 240)) :SLOT ("11_1_10_1") :NAME "11_1_10_1" :DATA :EO) \n')
    kept = formWithoutConstants(form, {'11_1_10_1': None})
    assert '"11_1_10_1_M"' not in kept and '"11_1_10_2_M"' in kept and ':NAME "11_1_10_1" ' in kept


def test_prn_numbers_with_a_three_digit_exponent(tmp_path):
    """IDA writes -4.47202E+103 as -4.47202+103 (the pressure of a standalone plant without a fixed level)"""
    path = tmp_path / 'Connection type sequence_1.prn'
    path.write_text('#      time         mdot_1       p_1          temp_1\n'
                    '  0.000000000      1.51096E-05 -4.47202+103   70.000\n'
                    ' 0.4000000000       53.159     -4.47232+103   1.98521E-11\n', encoding='utf-8')
    data = loadPrnData(path)
    assert data.shape == (2, 4)
    assert data[0, 2] == pytest.approx(-4.47202e103) and data[1, 3] == pytest.approx(1.98521e-11) and data[1, 1] == 53.159
