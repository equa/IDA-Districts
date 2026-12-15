"""Geometry rules of the statics model (change statics-model): no DB, no IDA."""
import math
from types import SimpleNamespace

import pytest

from districts.utility_functions import statics_model as sm


def curve(n, spacing, angle_deg):
    """Polyline with n interior vertices, each turning angle_deg (left), segments of the given length."""
    coords, heading, p = [(0.0, 0.0, 0.0)], 0.0, (0.0, 0.0)
    for _ in range(n + 1):
        p = (p[0] + spacing * math.cos(heading), p[1] + spacing * math.sin(heading))
        coords.append((p[0], p[1], 0.0))
        heading += math.radians(angle_deg)
    return coords


def test_height_difference_counts():
    coords = [(0, 0, 0), (10, 0, 0), (20, 0, 1)]
    vertices, _ = sm.classifyVertices(coords, True, 0.0761, sm.defaultParameters())
    assert vertices[0]['angle_deg'] == pytest.approx(5.71, abs=0.01)
    assert vertices[0]['bend_class'] == sm.BEND_PREFAB
    assert vertices[0]['radius_m'] == pytest.approx(1.5 * 0.0761)


@pytest.mark.parametrize('angle, rigid, expected', [
    (3.0, True, sm.BEND_KINK),
    (0.5, True, sm.BEND_NONE),
    (20.0, True, sm.BEND_PREFAB),
    (20.0, False, sm.BEND_ELASTIC),
    (0.5, False, sm.BEND_NONE),
])
def test_classes(angle, rigid, expected):
    vertices, _ = sm.classifyVertices(curve(1, 10.0, angle), rigid, 0.1143, sm.defaultParameters())
    assert vertices[0]['bend_class'] == expected
    assert vertices[0]['source'] == 'rule'


def test_flexible_radius_from_geometry():
    vertices, _ = sm.classifyVertices(curve(1, 10.0, 20.0), False, None, sm.defaultParameters())
    assert vertices[0]['radius_m'] == pytest.approx(10.0 / math.radians(20.0))


def test_digitised_curve_merged():
    vertices, not_merged = sm.classifyVertices(curve(10, 2.0, 0.5), True, 0.0603, sm.defaultParameters())
    assert not not_merged
    assert {v['bend_class'] for v in vertices} == {sm.BEND_ELASTIC}
    assert {v['source'] for v in vertices} == {'merge'}
    assert {v['bend_id'] for v in vertices} == {1}
    assert vertices[0]['radius_m'] == pytest.approx(2.0 / math.radians(0.5), rel=1e-6)


def test_run_too_tight_for_steel():
    vertices, not_merged = sm.classifyVertices(curve(4, 1.0, 4.0), True, 0.2191, sm.defaultParameters())
    assert [v['bend_class'] for v in vertices] == [sm.BEND_KINK] * 4
    assert not_merged[0]['vertex_indexes'] == [1, 2, 3, 4]
    assert not_merged[0]['radius_m'] == pytest.approx(1.0 / math.radians(4.0))


def test_run_too_tight_merged_for_flexible():
    vertices, not_merged = sm.classifyVertices(curve(4, 1.0, 4.0), False, None, sm.defaultParameters())
    assert not not_merged
    assert {v['source'] for v in vertices} == {'merge'}


def test_zigzag_not_merged():
    coords = [(0, 0, 0), (2, 0, 0), (4, 0.05, 0), (6, 0, 0), (8, 0.05, 0), (10, 0, 0)]
    vertices, _ = sm.classifyVertices(coords, True, 0.0603, sm.defaultParameters())
    assert all(v['source'] == 'rule' for v in vertices)


def test_spacing_breaks_run():
    coords = curve(2, 2.0, 0.8) + []
    params = dict(sm.defaultParameters(), merge_distance_m=1.0)
    vertices, _ = sm.classifyVertices(coords, True, 0.0603, params)
    assert all(v['source'] == 'rule' for v in vertices)


def test_clean_coordinates():
    assert sm.cleanCoordinates([(0, 0), (0, 0, 0), (1, 0, None)]) == [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]


def test_snap_points():
    nodes = {1: (0.0, 0.0), 2: (10.0, 0.0), 3: (10.3, 0.0)}
    applied, ambiguous, unmatched = sm.snapPoints({7: (0.2, 0.0), 8: (10.15, 0.0), 9: (50.0, 0.0)}, nodes, 0.5)
    assert applied == {7: 1}
    assert ambiguous == [8]
    assert unmatched == [9]


def test_snap_sections():
    midpoints = {1: (5.0, 0.0), 2: (15.0, 0.0), 3: (5.0, 10.0)}
    applied, unmatched = sm.snapSections({4: [(0.0, 0.2), (20.0, 0.2)], 5: [(0.0, 30.0), (1.0, 30.0)]}, midpoints, 0.5)
    assert applied == {1: 4, 2: 4}
    assert unmatched == [5]


def test_default_sql_files_match_the_code():
    import os
    from districts.utility_functions import statics_db
    plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(plugin_dir, 'DB_versionTablesDefault.txt'), encoding='utf-8') as f:
        assert statics_db.STATICS_TABLES_SQL.replace('\r\n', '\n') in f.read().replace('\r\n', '\n')
    with open(os.path.join(plugin_dir, 'DB_projectTablesDefault.txt'), encoding='utf-8') as f:
        project = f.read().replace('\r\n', '\n')
    assert statics_db.STATICS_PARAMETERS_SQL.replace('\r\n', '\n') in project
    assert all("VALUES ('{}', {}".format(key, value) in project for key, (value, _, _) in sm.PARAMETER_DEFAULTS.items())


def test_network_build_not_shadowed():
    """districts.py imports two functions named buildModel; the network dialog must get the network one."""
    from districts import districts as plugin, ida_mosim
    from districts.utility_functions import statics_db
    assert plugin.buildModel is ida_mosim.buildModel
    assert plugin.buildStaticsModelTables is statics_db.buildModel


def test_every_parameter_has_a_translated_name_and_description():
    """the parameter dialog shows the name instead of the key and saves the key again: per language every name and
    description needs a translation, and the names must differ"""
    from districts.test.test_messages import LANGUAGES, messages
    from districts.utility_functions import statics_db as sdb
    defaults, labels = sdb.parameterDefaults(), sdb.parameterLabels()
    assert set(labels) == set(defaults)
    assert len(set(labels.values())) == len(labels)
    for code in LANGUAGES:
        translated = messages(code)
        names = [translated.get(text) for text in labels.values()]
        assert all(names) and len(set(names)) == len(names), code
        missing = sorted(v[2] for v in defaults.values() if not translated.get(v[2]))
        assert not missing, 'descriptions without translation in districts_{}.ts: {}'.format(code, missing)


def test_parameter_table_shows_the_name_and_saves_the_key(monkeypatch):
    import districts.ida_resources as resources
    translated = {'key': {'kink_max_deg': 'Grösster Knickwinkel'}, 'description': {'largest kink': 'grösster Knick'}}
    assert resources.displayValue('key', 'kink_max_deg', translated) == 'Grösster Knickwinkel'
    assert resources.displayValue('key', 'my_own_key', translated) == 'my_own_key'
    assert resources.displayValue('key', 'kink_max_deg') == 'kink_max_deg'
    assert resources.storedValue('key', 'Grösster Knickwinkel', translated) == 'kink_max_deg'
    assert resources.storedValue('description', 'grösster Knick', translated) == 'largest kink'
    assert resources.storedValue('key', 'my_own_key', translated) == 'my_own_key'


def test_tee_type_is_a_dropdown_in_the_parameter_table(qgis_app):
    """the parameter tee_type is stored as 0, 1, 2 and shown as a dropdown in its value cell; the other rows stay
    plain cells and the table saves the stored number"""
    import districts.ida_resources as resources
    from qgis.PyQt.QtWidgets import QComboBox, QTableWidget, QTableWidgetItem
    from districts.utility_functions import statics_db as sdb
    choices = sdb.parameterChoices()
    assert [v for v, _text in choices['tee_type']] == ['0', '1', '2'] and len({t for _v, t in choices['tee_type']}) == 3
    assert set(choices) <= set(sdb.parameterDefaults())

    columns = '(id,key,value,unit,description,source)'
    translated = {'key': {'tee_type': 'Typ der T-Stuecke'}}
    rows = [['1', 'gamma_m', '1.1', '-', 'partial factor', 'EN'], ['2', 'Typ der T-Stuecke', '1.0', '-', 'type', 'EN'],
            ['3', 'tee_type', '5', '-', 'type', 'EN']]
    # a plain namespace: the functions only read and set attributes of the dialog
    dlg = SimpleNamespace()
    dlg.translatedValues = translated
    dlg.tableWidget = QTableWidget(len(rows), 6)
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            dlg.tableWidget.setItem(r, c, QTableWidgetItem(text))
    resources.setCellDropdowns(dlg, columns, {'key': 'key', 'column': 'value', 'rows': choices}, translated)
    assert dlg.tableWidget.cellWidget(0, 2) is None
    box = dlg.tableWidget.cellWidget(1, 2)
    assert isinstance(box, QComboBox) and box.count() == 3 and box.currentData() == '1'
    assert box.currentText() == choices['tee_type'][1][1]
    names = columns[1:-1].split(',')
    assert resources.getValuesFromTableRow(dlg, [], 0, names, []) == "1,'gamma_m',1.1,'-','partial factor','EN'"
    assert resources.getValuesFromTableRow(dlg, [], 1, names, []) == "2,'tee_type',1,'-','type','EN'"
    box.setCurrentIndex(2)
    assert resources.getValuesFromTableRow(dlg, [], 1, names, []) == "2,'tee_type',2,'-','type','EN'"
    #a stored value outside the list is kept as an own entry instead of being replaced silently
    other = dlg.tableWidget.cellWidget(2, 2)
    assert other.count() == 4 and other.currentData() == '5'
    #a table without cell dropdowns is read as before
    resources.setCellDropdowns(dlg, columns, None)
    assert dlg.cellDropdowns is None


def test_report_shows_the_text_of_a_choice():
    from districts.utility_functions import statics_db as sdb
    texts = [t for _v, t in sdb.parameterChoices()['tee_type']]
    assert [sdb.parameterValueText('tee_type', v) for v in (0.0, 1.0, 2.0)] == texts
    assert sdb.parameterValueText('tee_type', None) == '' and sdb.parameterValueText('tee_type', 7.0) == '7'
    assert sdb.parameterValueText('gamma_m', 1.1) == '1.1'


def test_project_defaults_hold_every_parameter():
    """DB_projectTablesDefault.txt creates the parameter table of a new project: every key with its default, in the
    order of parameterDefaults (the upgrade adds a missing key at the end only)"""
    import os
    import re
    from districts.utility_functions import statics_db as sdb
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'DB_projectTablesDefault.txt')
    with open(path, encoding='utf-8') as f:
        rows = re.findall(r"INSERT INTO public\.statics_parameters \(key, value, unit, description, source\) "
                          r"VALUES \('([^']+)', ([^,]+), '([^']*)', '((?:[^']|'')*)', '((?:[^']|'')*)'\);", f.read())
    stored = [(k, None if v == 'NULL' else float(v), u, d.replace("''", "'"), s.replace("''", "'")) for k, v, u, d, s in rows]
    assert stored == [(k,) + tuple(v) for k, v in sdb.parameterDefaults().items()]
