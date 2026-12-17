# coding=utf-8
"""Sensor signals between customers, energy plants and the supervisory control: the dialog, the template and
supervisory files it writes, and the sensor macro of a built network."""
import difflib
import os
import re
import shutil

import pytest

from districts.ida_mosim import buildModel
from districts.invoke_sensors import sensorProjectIdmConns
from districts.supervisory_control import Supervisory_control
from districts.utility_functions.dialog import closeDialog
from districts.utility_functions.sensor_signals import (
    delSensorComp, delSensorConnection, getSensorData, missingSensorIrefs, setSensorTestValue,
)

from .conftest import wait, wait_for_process
from .test_workflow import HEATING, create_project, delete_project, project_name_for

ADDER = ('((:EO :N "Sensor_Target_{0}" :T ADDER)\n'
         ' (:VAR :N INSIGNAL :B #S(MS-SPARSE DEFAULT-VALUE NIL DIMENSION 1 VALUE ((1 . {1}))))\n'
         ' (:PAR :N N_IN :V 1))\n')


# ---------------- without a database ----------------
def test_removed_sensor_names_are_exact():
    """sensor 1 took the references and components of the sensors 10 to 19 with it"""
    lines = ['(:IREF :N "Int_Ref_Sensor_Target_1" :T OUT :F 224)\n', '(:IREF :N "Int_Ref_Sensor_Target_10" :T OUT :F 224)\n',
             '(:IREF :N "Int_Ref_Sensor_Target_1_7_X_X" :T OUT :F 224)\n', '(:IREF :N "Int_Ref_Sensor_Source_1" :T IN :F 208)\n']
    left = delSensorConnection(['head\n'] + lines, [{'sensor_id': 1}], 'Target')
    assert left == ['head\n', lines[1], lines[3]]
    assert delSensorConnection(['head\n'] + lines, [], 'Target') == ['head\n'] + lines
    comps = (ADDER.format(1, 1.0) + ADDER.format(10, 1.0) + ADDER.format('1_7_X_X', 1.0)).splitlines(True)
    assert ''.join(delSensorComp(['head\n'] + comps, [{'sensor_id': 1}], 'Target')) == 'head\n' + ADDER.format(10, 1.0)


def test_test_value_is_written_in_place():
    bound = ('((:EO :N "Sensor_Target_3" :T ADDER)\n'
             ' (:VAR :N INSIGNAL :B #S(MS-SPARSE DEFAULT-VALUE NIL DIMENSION 1 VALUE ((1 :SYSTEM "a" "b" c))))\n')
    text = ADDER.format(2, 1.0) + ADDER.format('2_7_X_X', 1.0) + ADDER.format(20, 1.0) + bound
    new = ''.join(setSensorTestValue(text.splitlines(True), 2, 2.5))
    assert new == ADDER.format(2, 2.5) + ADDER.format('2_7_X_X', 2.5) + ADDER.format(20, 1.0) + bound
    assert ''.join(setSensorTestValue(text.splitlines(True), 3, 9)) == text


def test_only_missing_supervisory_irefs_are_added(tmp_path):
    macro = tmp_path / 'Supervisory_control.idm'
    macro.write_text('head\n(:IREF :N "Int_Ref_Sensor_Source_4_1_X_X" :T OUT :F 224)\n'
                     '(:IREF :N "Int_Ref_Sensor_Source_5_X_X_X" :T OUT :F 224)\n'
                     '(:IREF :N "Int_Ref_Sensor_Target_4_2_X_X" :T IN :F 208)\n', encoding='utf-8')
    data = [{'sensor_id': 4, 'irefs_source': ['4_1_X_X', '4_2_X_X']}, {'sensor_id': 5, 'irefs_source': ['5_X_X_X']}]
    assert missingSensorIrefs(str(macro), data, 'irefs_source', 'Source') == [{'sensor_id': 4, 'irefs_source': ['4_2_X_X']}]
    # the IREFs of a sensor that is removed in the same pass are written again
    assert [s['sensor_id'] for s in missingSensorIrefs(str(macro), data, 'irefs_source', 'Source', [5])] == [4, 5]
    assert missingSensorIrefs(str(tmp_path / 'none.idm'), data, 'irefs_source', 'Source') == data


def test_same_signal_of_the_supervisory_control_is_connected_once():
    sensor = {'sensor_id': 7, 'source_type': 3, 'target_type': 1, 'measure': 5, 'function': 5,
              'irefs_source': [{'iref': '7_X_X_X', 'submodel': 1, 'cosim': None, 'network_side': False}],
              'irefs_target': [{'iref': '7_3_X_X', 'submodel': 1, 'cosim': None, 'network_side': False}]}
    conns = sensorProjectIdmConns(1, 1, [sensor], '')
    assert len(re.findall('"Int_Ref_Sensor_Source_7_X_X_X"', conns)) == 2  # the two ends of one connection
    assert conns.count('"Int_Ref_Sensor_Target_7_3_X_X"') == 1


# ---------------- dialog, files and build (test database) ----------------
def setCombo(combo, data):
    i = combo.findData(data)
    assert i != -1, (data, [combo.itemData(k) for k in range(combo.count())])
    combo.setCurrentIndex(i)


def checkTemplates(table, row, col, skip='99:'):
    """check every item of a checkable dropdown but the template 99, which holds the customer that joins later"""
    combo = table.cellWidget(row, col)
    for i in range(1, combo.count()):
        combo.setItemChecked(i, not combo.itemText(i).startswith(skip))
    if combo.count() > 1:
        combo.activated.emit(1)


def addSensor(dlg, source, target, measure, function):
    src, tgt = dlg.tableWidget_source, dlg.tableWidget_target
    dlg.btn_add.click()
    row = src.rowCount() - 1
    if source == 'supervisory':
        setCombo(tgt.cellWidget(row, 1), target)
        setCombo(src.cellWidget(row, 1), source)
    else:
        setCombo(src.cellWidget(row, 1), source)
        setCombo(tgt.cellWidget(row, 1), target)
        checkTemplates(src, row, 2)
    setCombo(src.cellWidget(row, 5), measure)
    if source != 'supervisory' and measure != 'custom':
        checkTemplates(src, row, 3)
        if measure != 'power':
            checkTemplates(src, row, 4)
    setCombo(src.cellWidget(row, 6), function)
    if target != 'supervisory':
        checkTemplates(tgt, row, 2)
    return int(src.item(row, 0).text())


def dialogRows(dlg):
    src, tgt = dlg.tableWidget_source, dlg.tableWidget_target
    return {int(src.item(row, 0).text()): (src.cellWidget(row, 1).currentData(), tgt.cellWidget(row, 1).currentData(),
                                           src.cellWidget(row, 5).currentData(), src.cellWidget(row, 6).currentData())
            for row in range(src.rowCount())}


def rowOf(dlg, sensor_id):
    table = dlg.tableWidget_source
    return [r for r in range(table.rowCount()) if int(table.item(r, 0).text()) == sensor_id][0]


def dbRows(cur):
    cur.execute("""SELECT s.sensor_id, ts.name AS s, tt.name AS t, m.measure AS m, f.function AS f
        FROM sensor_source s JOIN sensor_target t ON t.sensor_id = s.sensor_id JOIN public.type ts ON ts.id = s.type
        JOIN public.type tt ON tt.id = t.type JOIN public.measure m ON m.id = s.measure
        JOIN public.signal_function f ON f.id = s.function ORDER BY s.sensor_id;""")
    return {r['sensor_id']: (r['s'], r['t'], r['m'], r['f']) for r in cur.fetchall()}


def modelFiles(root):
    """the template and supervisory files, without the built networks"""
    for folder, _, files in os.walk(root):
        if os.sep + 'network_' in folder or os.sep + 'invoked_' in folder:
            continue
        for name in files:
            if name.lower().endswith(('.idm', '.idc')) and not name.startswith('network_'):
                yield os.path.join(folder, name)


def contents(root):
    """the lines of the model files; a rewritten file may end with another line break"""
    return {os.path.relpath(path, root): [line.rstrip() for line in read(path).splitlines()] for path in modelFiles(root)}


def changes(before, after):
    """{file: the first changed lines} between two states of the model files"""
    result = {}
    for name in sorted(set(before) | set(after)):
        if before.get(name) != after.get(name):
            result[name] = list(difflib.unified_diff(before.get(name, []), after.get(name, []), lineterm='', n=0))[2:12]
    return result


def read(path):
    with open(path, encoding='utf-8-sig') as fh:
        return fh.read()


def fileFaults(root):
    """per file: sensor objects written twice and an unbalanced bracket count"""
    faults = {}
    for path in modelFiles(root):
        if not path.lower().endswith('.idm'):
            continue
        text = read(path)
        names = re.findall(r'^\(:IREF :N "(Int_Ref_Sensor_[^"]+)"', text, re.M) + re.findall(r'\(:EO :N "(Sensor_Target_[^"]+)"', text)
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice or text.count('(') != text.count(')'):
            faults[os.path.relpath(path, root)] = (twice[:5], text.count('(') - text.count(')'))
    return faults


def invoked(cur, kind):
    cur.execute('SELECT sensor_id FROM invoked_sensor_{}_signals ORDER BY sensor_id'.format(kind))  # nosec B608
    return [r['sensor_id'] for r in cur.fetchall()]


class State:
    def __init__(self, plugin):
        self.plugin = plugin
        self.project_name = project_name_for('sensor_signals')
        self.root = self.version = self.supervisory = ''
        self.late = 0
        self.ids = {}
        self.expected = {}


@pytest.fixture(scope='module')
def st(districts_plugin):
    return State(districts_plugin)


def openDialog(st):
    st.plugin.sensorSignals()
    return st.plugin.updateSensor.dlg


def pressOk(st, errors):
    """OK of the sensor dialog; returns the files it changed, each with its first changed lines"""
    dlg = st.plugin.updateSensor.dlg
    before = contents(st.root)
    dlg.btn_ok.click()
    wait_for_process(dlg, timeout=300)
    wait(500)
    errors.check()
    if dlg.isVisible():
        closeDialog(dlg)
    assert fileFaults(st.root) == {}
    return changes(before, contents(st.root))


def okWithoutChange(st, errors):
    openDialog(st)
    assert pressOk(st, errors) == {}


@pytest.mark.e2e
@pytest.mark.incremental
class TestSensorSignals:
    SENSORS = {'a': ('customer', 'energy_plant', 'custom', 'max'),
               'b': ('energy_plant', 'customer', 'custom', 'min'),
               'c': ('customer', 'supervisory', 'temperature', 'individual_signals'),
               'd': ('customer', 'supervisory', 'power', 'individual_signals'),
               'e': ('customer', 'energy_plant', 'temperature', 'add'),
               'f': ('supervisory', 'customer', 'custom', 'same_signal'),
               'g': ('supervisory', 'customer', 'custom', 'individual_signals')}

    def sensorData(self, st):
        return {s['sensor_id']: s for s in getSensorData(st.plugin.cur, st.plugin.config, networks=['1'])}

    def test_create_project(self, st, errors):
        plugin = st.plugin
        create_project(plugin, errors, st.project_name, HEATING)
        st.root = plugin.config['pathProjects'] + plugin.config['projectName']
        st.version = plugin.config['versionName']
        st.supervisory = os.path.join(st.root, 'versions', st.version, 'supervisory_control')
        cur = plugin.cur
        # one customer in a template of its own that no sensor uses: it joins the sensors' template later
        cur.execute('SELECT max(id) AS id FROM "{}".customers'.format(st.version))  # nosec B608
        st.late = cur.fetchone()['id']
        cur.execute("INSERT INTO public.customer_templates (id, template, template_name, conn_bundle_type, description) "
                    "VALUES (99, 99, 'other', 1, 'test')")
        cur.execute('UPDATE "{}".customers SET template = 99 WHERE id = %s'.format(st.version), (st.late,))  # nosec B608

    def test_add_sensors(self, st, errors):
        dlg = openDialog(st)
        st.expected = dbRows(st.plugin.cur)
        st.ids = {}
        for key, combo in self.SENSORS.items():
            st.ids[key] = addSensor(dlg, *combo)
            st.expected[st.ids[key]] = combo
        pressOk(st, errors)
        cur = st.plugin.cur
        # every row is saved with its own function (the function dropdown of a new row went to the fifth row)
        assert dbRows(cur) == st.expected
        # every sensor of one OK is recorded: an unrecorded one was written a second time by the next OK
        feature_custom = [i for i, c in st.expected.items() if c[0] != 'supervisory' and c[2] == 'custom']
        supervisory = [i for i, c in st.expected.items() if c[0] == 'supervisory']
        assert invoked(cur, 'source') == sorted(feature_custom + supervisory)
        assert invoked(cur, 'target') == sorted(st.expected)

    def test_unchecked_template_is_no_source_and_no_target(self, st):
        data = self.sensorData(st)
        for key, sensor_id in st.ids.items():
            sensor = data[sensor_id]
            features = {i.split('_')[1] for i in sensor['irefs_source'] + sensor['irefs_target']}
            assert str(st.late) not in features, (key, self.SENSORS[key])
            assert len(features - {'X'}) > 1 or self.SENSORS[key][:2] == ('supervisory', 'supervisory'), key
        # individual signals: one supervisory IREF per source
        text = read(os.path.join(st.supervisory, 'Supervisory_control', 'Supervisory_control.idm'))
        for key in ('c', 'd'):
            irefs = re.findall(r'\(:IREF :N "Int_Ref_Sensor_Target_({}_[^"]+)"'.format(st.ids[key]), text)
            assert sorted(irefs) == sorted(data[st.ids[key]]['irefs_source'])

    def test_ok_again_changes_nothing(self, st, errors):
        dlg = openDialog(st)
        # a supervisory source shows its measure (the cell was overwritten by an empty checkable dropdown)
        assert dialogRows(dlg) == st.expected
        assert pressOk(st, errors) == {}
        assert dbRows(st.plugin.cur) == st.expected

    def test_test_value_and_description(self, st, errors):
        dlg = openDialog(st)
        for key, value in (('a', '2.5'), ('c', '4.0')):
            dlg.tableWidget_source.item(rowOf(dlg, st.ids[key]), 7).setText(value)
        dlg.tableWidget_source.item(rowOf(dlg, st.ids['a']), 8).setText("customers' weak point, 100 %")
        changed = pressOk(st, errors)
        cur = st.plugin.cur
        cur.execute("""SELECT s.sensor_id, s.test_value AS source, t.test_value AS target, s.description
            FROM sensor_source s JOIN sensor_target t USING (sensor_id) WHERE s.sensor_id IN (%s, %s) ORDER BY 1""",
                    (st.ids['a'], st.ids['c']))
        rows = cur.fetchall()
        assert [(float(r['source']), float(r['target'])) for r in rows] == [(2.5, 2.5), (4.0, 4.0)]
        assert rows[0]['description'] == "customers' weak point, 100 %"
        # only the constants change: the IREFs stay, with what the user wired to them
        plant = os.path.join('energy_plant_templates', '1_ideal_heat_source', 'Sensor-macro.idm')
        supervisory = os.path.relpath(os.path.join(st.supervisory, 'Supervisory_control', 'Sensor-macro.idm'), st.root)
        assert sorted(c.lower() for c in changed) == sorted([plant.lower(), supervisory.lower()]), changed
        value = r'"Sensor_Target_{}(?:_[^"]*)?" :T ADDER\)\n[^\n]*VALUE \(\(1 \. ([^)]*)\)'
        assert re.findall(value.format(st.ids['a']), read(os.path.join(st.root, plant))) == ['2.5']
        values = re.findall(value.format(st.ids['c']), read(os.path.join(st.root, supervisory)))
        assert len(values) > 1 and set(values) == {'4.0'}
        okWithoutChange(st, errors)

    def test_new_target_type_keeps_the_function(self, st, errors):
        dlg = openDialog(st)
        row = rowOf(dlg, st.ids['a'])
        setCombo(dlg.tableWidget_target.cellWidget(row, 1), 'customer')
        checkTemplates(dlg.tableWidget_target, row, 2)
        pressOk(st, errors)
        st.expected[st.ids['a']] = ('customer', 'customer', 'custom', 'max')
        assert dbRows(st.plugin.cur) == st.expected
        name = '"Int_Ref_Sensor_Target_{}"'.format(st.ids['a'])
        assert name not in read(os.path.join(st.root, 'energy_plant_templates', '1_ideal_heat_source', '1_ideal_heat_source.idm'))
        assert name in read(os.path.join(st.root, 'customer_templates', '1_simplified_consumer', '1_simplified_consumer.idm'))
        okWithoutChange(st, errors)

    def test_customer_added_after_the_sensors(self, st, errors):
        plugin, cur = st.plugin, st.plugin.cur
        macro = os.path.join(st.supervisory, 'Supervisory_control', 'Supervisory_control.idm')
        before = re.findall(r'\(:IREF :N "(Int_Ref_Sensor_[^"]+)"', read(macro))
        cur.execute('UPDATE "{}".customers SET template = 1 WHERE id = %s'.format(st.version), (st.late,))  # nosec B608
        cur.execute('DELETE FROM public.customer_templates WHERE template = 99')
        Supervisory_control(plugin.plugin_dir, plugin.config)  # as the network build calls it
        after = re.findall(r'\(:IREF :N "(Int_Ref_Sensor_[^"]+)"', read(macro))
        new = sorted(set(after) - set(before))
        # the individual signals of the customer: temperature per connection, power, and the signal to it
        assert new and all(n.split('_')[5] == str(st.late) for n in new)
        assert {int(n.split('_')[4]) for n in new} == {st.ids['c'], st.ids['d'], st.ids['g']}
        assert len(after) == len(before) + len(new) and fileFaults(st.root) == {}
        sensor_macro = read(os.path.join(st.supervisory, 'Supervisory_control', 'Sensor-macro.idm'))
        for n in new:
            if '_Target_' in n:
                assert sensor_macro.count('"{}"'.format(n.replace('Int_Ref_', ''))) == 2  # the adder and its connection
        state = contents(st.root)
        Supervisory_control(plugin.plugin_dir, plugin.config)
        assert changes(state, contents(st.root)) == {}
        errors.check()

    def test_build_network_model(self, st, errors):
        plugin = st.plugin
        plugin.showBuildModel()
        dlg = plugin.dlg_buildModel
        dlg.combo_network_models.setItemChecked(1, True)
        dlg.combo_submodels.setItemChecked(1, True)
        buildModel(dlg, plugin)
        wait_for_process(dlg, timeout=300)
        closeDialog(dlg)
        errors.check()
        network = os.path.join(st.root, 'versions', st.version, 'network_1')
        text = read(os.path.join(network, 'Sensor-macro.idm'))
        # an individual signal reads the one variable of its measure (it read the meter's power as a second input,
        # and the build of a power sensor failed)
        for key, variable in (('c', r'\|T_var\|'), ('d', 'P')):
            inputs = re.findall(r'\(:EO :N "Sensor_{}_[^"]+" :T ADDER\)\n[^\n]*VALUE \((.*)\)\)\)\n'.format(st.ids[key]), text)
            assert len(inputs) >= 44 and all(re.fullmatch(r'\(1 :SYSTEM "Customer_\d+" "[^"]+" {}\)'.format(variable), i) for i in inputs), key
        project = read(network + '.idm')
        ends = [tuple(sorted([(c[0], c[1]), (c[2], c[3])])) for c in re.findall(
            r'\(\("([^"]+)" "(Int_Ref_Sensor_[^"]+)"\) \("([^"]+)" "(Int_Ref_Sensor_[^"]+)"\)', project)]
        assert ends and len(ends) == len(set(ends))
        # the late customer is part of every sensor
        late = 'Customer_{}'.format(st.late)
        for key, sensor_id in st.ids.items():
            assert [e for e in ends if late in (e[0][0], e[1][0]) and re.search('_(Source|Target)_{}(_|$)'.format(sensor_id), e[0][1])] \
                or self.SENSORS[key][2] != 'custom' and self.SENSORS[key][0] == 'customer', key

    def test_removed_feature_source_keeps_the_supervisory_rows(self, st, errors):
        dlg = openDialog(st)
        dlg.tableWidget_source.selectRow(rowOf(dlg, st.ids['b']))
        dlg.btn_del.click()
        pressOk(st, errors)
        del st.expected[st.ids['b']]
        cur = st.plugin.cur
        assert dbRows(cur) == st.expected
        assert {st.ids['f'], st.ids['g']} <= set(invoked(cur, 'source')) and st.ids['b'] not in invoked(cur, 'source')
        assert st.ids['b'] not in invoked(cur, 'target')
        for path in modelFiles(st.root):
            assert not re.search(r'Sensor_(Source|Target)_{}[_"]'.format(st.ids['b']), read(path)), path
        okWithoutChange(st, errors)

    def test_supervisory_sensor_without_supervisory_files(self, st, errors):
        shutil.rmtree(st.supervisory)
        dlg = openDialog(st)
        new = addSensor(dlg, 'supervisory', 'energy_plant', 'custom', 'same_signal')
        pressOk(st, errors)
        text = read(os.path.join(st.supervisory, 'Supervisory_control', 'Supervisory_control.idm'))
        project = read(os.path.join(st.supervisory, 'supervisory_control.idm'))
        # the new files hold every supervisory signal, not only the new one
        for sensor_id in (new, st.ids['c'], st.ids['f'], st.ids['g']):
            assert re.search(r'"Int_Ref_Sensor_(Source|Target)_{}_'.format(sensor_id), text), sensor_id
        assert project.count('"Int_Ref_Sensor_Source_{}_X_X_X"'.format(new)) == 4  # two macro objects, one connection
        assert project.count('(CONNECTIONS') == 1
        okWithoutChange(st, errors)

    def test_delete_project(self, st, errors):
        delete_project(st.plugin, errors, st.project_name)
