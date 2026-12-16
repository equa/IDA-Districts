"""Assumptions of a statics run (change statics-assumptions) without a database: the project's laying method, the
operation of Table 14, the line type of a section, line ends at buildings held or free, their force and movement, the
assumptions list of the start window and the report, the statics parameters of a template."""
import json
import os

import pytest

from districts.utility_functions import statics_checks as sc
from districts.utility_functions import statics_db as sdb
from districts.utility_functions import statics_fatigue as sf
from districts.utility_functions import statics_solve_db as ssd

D_O, WALL, CASING = 0.1143, 0.0036, 0.2
LINE_TYPES = {1: 'transmission_pipe', 2: 'distribution_pipe', 5: 'customer_pipe'}


def inputs(length=40.0, line_type=5, section=None, node2=None, **params):
    """The inputs of readInputs for one straight DN 100 line: node 1 stops in the ground, node 2 is a line end at a
    building; no simulation results."""
    defaults = sdb.parameterDefaults()
    values = {k: v[0] for k, v in defaults.items()}
    #coarse solver: the checks of these tests do not depend on the mesh
    values.update({'element_length_m': 2.0, 'load_increment_k': 40.0}, **params)

    def node(i, x, building):
        n = {'id': i, 'x': x, 'y': 0.0, 'z': 0.0, 'kind': 'end', 'junction_type': None, 'angle_deg': None,
             'bend_class': None, 'radius_m': None, 'override_kind': None, 'line_ids': [7], 'building_end': building}
        n.update({c: None for c in sdb.POINT_OVERRIDE_COLUMNS})
        return n
    nodes = {1: node(1, 0.0, False), 2: dict(node(2, length, True), **(node2 or {}))}
    sec = {'id': 1, 'line_id': 7, 'node_from': 1, 'node_to': 2, 'length_m': length, 'line_type': line_type}
    sec.update({c: None for c in sdb.SECTION_OVERRIDE_COLUMNS})
    sec.update(section or {})
    pipe = {'id': 1, 'section_id': 1, 'line_id': 7, 'sequences': [1], 'pipe_ids': [3], 'twin': False,
            'system_type': 'rigid_single', 'series_id': None, 'd_inner_m': [D_O - 2 * WALL], 'd_outer_m': [D_O],
            'wall_m': [WALL], 'casing_d_m': CASING, 'cover_m': 0.8, 'x_m': 0.0, 'y_m': 0.9}
    steel = {'e': 210000.0, 'alpha': 1.2e-5, 're': 235.0, 'nu': 0.3, 'rho': 7850.0, 'material': 'P235GH'}
    return {'params': values, 'sources': {k: v[3] for k, v in defaults.items()}, 'nodes': nodes, 'sections': {1: sec},
            'pipes': [pipe], 'materials': {3: steel}, 'series': {}, 'positions': {(7, 1): (0.0, 0.9)}, 'sim_temp': {},
            'sim_p': {}, 'sim_p_min': {}, 'sim_cycles': {}, 'line_types': LINE_TYPES, 'cycles_s': 0.0, 'flex_series': {},
            'flex_ratings': {}, 'flex_p_max': {}, 'flex_geoms': {}, 'sim_temp_min': {}, 'flex_samples': {}}


def calculate(monkeypatch, data):
    assert ssd.sm.isRigid(data['pipes'][0]['system_type'])
    monkeypatch.setattr(ssd, 'readInputs', lambda cur, schema, periods=None: data)
    monkeypatch.setattr(ssd, 'overrideCounts', lambda cur, schema: (0, 0))
    monkeypatch.setattr(sdb, 'lastBuild', lambda cur, schema: {'fingerprint': 'm'})
    monkeypatch.setattr(sdb, 'solverFingerprint', lambda cur, schema: 's')
    return ssd.calculate(None, 'v')


def movement(result, node):
    """largest displacement of a model node over all runs and steps, in mm"""
    return max(max(abs(r[5]), abs(r[6]), abs(r[7])) for r in result['node_rows'] if r[1] == node)


def findings(result, rule):
    return [f for f in result['findings'] if f['rule'] == rule]


# ---------------------------------------------------------------- choices
def test_choices_and_defaults():
    assert sc.projectLayingMethod({}) == sc.projectLayingMethod({'laying_method': None}) == 'conventional'
    assert [sc.projectLayingMethod({'laying_method': v}) for v in (0.0, 1.0, 2.0)] == ['cold', 'conventional', 'thermal_prestress']
    #one-time compensators and self-prestressing are no project choice: an index beyond the list is the default
    assert sc.projectLayingMethod({'laying_method': 3.0}) == sc.projectLayingMethod({'laying_method': -1.0}) == 'conventional'
    assert not sc.continuousOperation({}) and sc.continuousOperation({'fatigue_operation': 1.0})
    assert sc.buildingEndsHeld({}) and not sc.buildingEndsHeld({'building_ends': 0.0})
    choices = sdb.parameterChoices()
    assert {k: [v for v, _t in c] for k, c in choices.items()} == {
        'tee_type': ['0', '1', '2'], 'laying_method': ['0', '1', '2'], 'fatigue_operation': ['0', '1'],
        'building_ends': ['0', '1']}
    assert all(len({t for _v, t in c}) == len(c) for c in choices.values())
    assert sc.SOLVER_PARAMETERS['end_max_movement_mm'][0] is None
    assert sc.SOLVER_PARAMETERS['end_max_movement_mm'][3].startswith(sc.TO_CONFIRM)
    assert sc.SOLVER_PARAMETERS['fatigue_operation'][3] == sc.EN + ' 6.7.2, Table 14 Note 1'


def test_end_held():
    #(building end, override kind, held by the project) -> fixed
    assert sc.endHeld(True, None, True) and not sc.endHeld(True, None, False)
    assert not sc.endHeld(True, 'free_end', True) and sc.endHeld(True, 'fixed_point', False)
    #an end in the ground and any other point: only a fixed point holds it
    assert not sc.endHeld(False, None, True) and not sc.endHeld(False, 'free_end', True)
    assert sc.endHeld(False, 'fixed_point', False) and not sc.endHeld(False, 'valve', True)
    assert 'free_end' in sdb.POINT_KINDS and "'free_end'" in sdb.STATICS_TABLES_SQL


def test_end_movement_check():
    chk = sc.endMovement(25.0, 3.0, None, sc.TO_CONFIRM + 'x')
    assert chk['verdict'] == 'not confirmed' and chk['value'] == 25.0 and chk['utilisation'] is None
    #a value alone is no confirmed limit: the source must name where it comes from
    assert sc.endMovement(25.0, 3.0, 10.0, sc.TO_CONFIRM + 'x')['verdict'] == 'not confirmed'
    chk = sc.endMovement(25.0, 30.0, 10.0, 'manufacturer p. 4')
    assert chk['verdict'] == 'fail' and chk['value'] == 30.0 and chk['limit'] == 10.0
    assert sc.endMovement(5.0, 3.0, 10.0, 'manufacturer p. 4')['verdict'] == 'pass'


# ---------------------------------------------------------------- Table 14
def test_table14_by_line_type_and_operation():
    cycles = [sf.serviceCycles(None, 30, t) for t in ('customer_pipe', 'service_pipe', 'distribution_pipe', 'transmission_pipe', None)]
    assert cycles == [(2500.0, sf.SOURCE_UPPER)] * 2 + [(500.0, sf.SOURCE_UPPER), (250.0, sf.SOURCE_UPPER), (500.0, sf.SOURCE_UPPER)]
    lower = [sf.serviceCycles(None, 30, t, True) for t in ('customer_pipe', 'distribution_pipe', 'transmission_pipe')]
    assert lower == [(1000.0, sf.SOURCE_LOWER), (250.0, sf.SOURCE_LOWER), (100.0, sf.SOURCE_LOWER)]
    #with a count the operation changes nothing
    assert sf.serviceCycles(320.0 / 30, 30, 'distribution_pipe') == sf.serviceCycles(320.0 / 30, 30, 'distribution_pipe', True)
    assert sf.serviceCycles(320.0 / 30, 30, 'distribution_pipe', True) == (pytest.approx(320.0), sf.SOURCE_SIMULATION)


@pytest.mark.parametrize('line_type, operation, expected', [(5, 0.0, 2500.0), (1, 0.0, 250.0), (2, 0.0, 500.0),
                                                            (None, 0.0, 500.0), (5, 1.0, 1000.0), (2, 1.0, 250.0)])
def test_line_type_of_the_section_reaches_the_fatigue(line_type, operation, expected):
    problem = ssd.buildProblem(inputs(line_type=line_type, fatigue_operation=operation))
    fatigue = problem['members'][0]['fatigue']
    assert fatigue['cycles'] == expected and fatigue['line_type'] == LINE_TYPES.get(line_type)
    assert fatigue['source'] == (sf.SOURCE_LOWER if operation else sf.SOURCE_UPPER)


# ---------------------------------------------------------------- laying method
def test_laying_method_of_the_project():
    values = {'laying_temperature_c': 10.0, 'design_temperature_c': 90.0}
    member = ssd.buildProblem(inputs(**values))['members'][0]
    assert member['method'] == 'conventional' and member['t0'] == 10.0
    member = ssd.buildProblem(inputs(laying_method=2.0, **values))['members'][0]
    assert member['method'] == 'thermal_prestress' and member['t0'] == 50.0
    #the section override wins
    member = ssd.buildProblem(inputs(laying_method=2.0, section={'laying_method': 'cold'}, **values))['members'][0]
    assert member['method'] == 'cold' and member['t0'] == 10.0


def test_cold_project_above_the_limit():
    problem = ssd.buildProblem(inputs(laying_method=0.0, design_temperature_c=100.0))
    hot = [f for f in problem['findings'] if f['rule'] == 'cold_laying_too_hot']
    assert len(hot) == 1 and hot[0]['values']['key'] == 'cold_laying_max_single_c'
    assert not [f for f in ssd.buildProblem(inputs(laying_method=0.0, design_temperature_c=80.0))['findings']]


# ---------------------------------------------------------------- line ends at buildings
def test_held_by_default(monkeypatch):
    result = calculate(monkeypatch, inputs())
    ends = result['summary']['building_ends']
    assert ends['mode'] == 'held' and (ends['held'], ends['free']) == (1, 0) and ends['free_ends'] == []
    assert movement(result, 2) == pytest.approx(0.0, abs=1e-9) and movement(result, 1) > 1.0
    force = ends['largest_force']
    assert force['model_node_id'] == 2 and force['line_id'] == 7 and force['kn'] > 10.0
    assert not findings(result, 'end_movement')
    text = '\n'.join(ssd.buildingEndsReport(ends))
    assert '1' in text and '{:.0f} kN'.format(force['kn']) in text


def test_free_by_the_project(monkeypatch):
    result = calculate(monkeypatch, inputs(building_ends=0.0))
    ends = result['summary']['building_ends']
    assert ends['mode'] == 'free' and (ends['held'], ends['free']) == (0, 1) and ends['largest_force'] is None
    assert movement(result, 2) > 1.0
    #the end in the ground moves as well and is no line end at a building: one finding only
    found = findings(result, 'end_movement')
    assert [(f['severity'], f['model_node_id'], f['values']['verdict']) for f in found] == [('warning', 2, 'not confirmed')]
    assert found[0]['values']['value'] == pytest.approx(ends['free_ends'][0]['axial_mm']) and found[0]['values']['value'] > 1.0
    assert 'no limit is confirmed' in ssd.findingText(found[0])
    assert 'end_max_movement_mm' in '\n'.join(ssd.buildingEndsReport(ends))


def test_limit_set(monkeypatch):
    data = inputs(building_ends=0.0, end_max_movement_mm=1.0)
    data['sources']['end_max_movement_mm'] = 'manufacturer, house entry p. 4'
    result = calculate(monkeypatch, data)
    found = findings(result, 'end_movement')
    assert [(f['severity'], f['values']['verdict'], f['values']['limit']) for f in found] == [('error', 'fail', 1.0)]
    assert 'more than 1 mm' in ssd.findingText(found[0]) and 'p. 4' in ssd.findingText(found[0])
    assert 'end_max_movement_mm' not in '\n'.join(ssd.buildingEndsReport(result['summary']['building_ends']))
    #within the limit: reported in the summary, no finding
    data = inputs(building_ends=0.0, end_max_movement_mm=500.0)
    data['sources']['end_max_movement_mm'] = 'manufacturer, house entry p. 4'
    result = calculate(monkeypatch, data)
    assert not findings(result, 'end_movement') and result['summary']['building_ends']['free_ends'][0]['verdict'] == 'pass'


def test_point_override_wins(monkeypatch):
    freed = calculate(monkeypatch, inputs(node2={'override_kind': 'free_end'}))
    ends = freed['summary']['building_ends']
    assert ends['mode'] == 'held' and (ends['held'], ends['free']) == (0, 1) and len(findings(freed, 'end_movement')) == 1
    held = calculate(monkeypatch, inputs(building_ends=0.0, node2={'override_kind': 'fixed_point'}))
    ends = held['summary']['building_ends']
    assert ends['mode'] == 'free' and (ends['held'], ends['free']) == (1, 0) and not findings(held, 'end_movement')
    assert movement(held, 2) == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------- assumptions list and report
def test_assumption_rows():
    defaults = sdb.parameterDefaults()
    params, sources = {k: v[0] for k, v in defaults.items()}, {k: v[3] for k, v in defaults.items()}
    rows = ssd.assumptionRows(params, sources, False)
    assert [r[0] for r in rows] == [sdb.parameterLabel(k) for k in ssd.ASSUMPTION_KEYS]
    values = dict(zip(ssd.ASSUMPTION_KEYS, (r[1] for r in rows)))
    assert values['design_temperature_c'] == '120 °C (no simulation results)' and values['design_pressure_bar'] == '16 bar'
    choices = {k: dict(c) for k, c in sdb.parameterChoices().items()}
    assert values['laying_method'] == choices['laying_method']['1'] and values['building_ends'] == choices['building_ends']['1']
    assert values['fatigue_operation'] == choices['fatigue_operation']['0'] and values['tee_type'] == choices['tee_type']['0']
    assert [r[2] for r in rows] == [sources[k] for k in ssd.ASSUMPTION_KEYS]
    params.update({'design_temperature_c': 70.0, 'tee_type': 2.0})
    values = dict(zip(ssd.ASSUMPTION_KEYS, (r[1] for r in ssd.assumptionRows(params, sources, True))))
    assert values['design_temperature_c'].startswith('70 °C (') and 'simulated maximum' in values['design_temperature_c']
    assert values['tee_type'] == choices['tee_type']['2']


def test_text_report_names_the_assumptions(monkeypatch):
    result = calculate(monkeypatch, inputs(laying_method=0.0, design_temperature_c=70.0, fatigue_operation=1.0, tee_type=2.0))
    assert result['summary']['assumptions'] == {'section_overrides': 0, 'point_overrides': 0, 'simulated': False}
    #as stored: the summary goes through json
    summary = json.loads(json.dumps(result['summary'], default=ssd._py))
    details = ssd.formatReport(summary, [])[1]
    choices = {k: dict(c) for k, c in sdb.parameterChoices().items()}
    for text in (choices['laying_method']['0'], choices['fatigue_operation']['1'], choices['tee_type']['2'],
                 choices['building_ends']['1'], '70 °C (no simulation results)', sc.EN + ' 6.7.2, Table 14 Note 1'):
        assert text in details
    #a run stored before this change has neither block and is still reported
    old = {k: v for k, v in summary.items() if k not in ('assumptions', 'building_ends')}
    assert ssd.formatReport(old, [])[1]


# ---------------------------------------------------------------- template values
def template(tmp_path, content):
    (tmp_path / sdb.TEMPLATE_PARAMETERS_FILE).write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')
    return str(tmp_path)


def test_template_parameters(tmp_path):
    assert sdb.templateParameters(str(tmp_path)) == ({}, [])
    path = template(tmp_path, {'design_temperature_c': {'value': 70, 'source': 'template x'}, 'laying_method': {'value': 0},
                               'end_max_movement_mm': {'value': None, 'source': 'to be confirmed: y'},
                               'desing_temperature_c': {'value': 80}, 'gamma_m': {'value': '1.1'}, 'tee_type': {'value': 3},
                               'building_ends': {'value': True}, 'fatigue_operation': 1})
    values, problems = sdb.templateParameters(path)
    assert values == {'design_temperature_c': (70.0, 'template x'), 'laying_method': (0.0, None),
                      'end_max_movement_mm': (None, 'to be confirmed: y')}
    assert len(problems) == 5 and any('desing_temperature_c' in p for p in problems)
    assert sdb.templateParameters(template(tmp_path, '{broken'))[0] == {}
    assert len(sdb.templateParameters(template(tmp_path, '[1]'))[1]) == 1


def test_apply_template_parameters(tmp_path):
    class Cursor:
        def __init__(self):
            self.calls = []

        def execute(self, sql, args=None):
            self.calls.append(args)
    cur = Cursor()
    path = template(tmp_path, {'tee_type': {'value': 2, 'source': 's'}, 'unknown': {'value': 1}})
    problems = sdb.applyTemplateParameters(cur, path)
    assert cur.calls == [(2.0, 's', 'tee_type')] and len(problems) == 1


def test_heating_network_ships_its_assumptions():
    """the template's file: only known keys, valid choices, a source each; the values follow its plant (constant
    boiler set point of 70 degC): cold laying, continuous operation, a prefabricated T-piece"""
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates', 'heating_network')
    values, problems = sdb.templateParameters(folder)
    assert problems == [] and all(source for _value, source in values.values())
    assert {k: v for k, (v, _s) in values.items()} == {'design_temperature_c': 70.0, 'laying_method': 0.0,
                                                      'fatigue_operation': 1.0, 'tee_type': 2.0}
    with open(os.path.join(folder, 'energy_plant_templates', '1_ideal_heat_source', '1_ideal_heat_source.idm'), encoding='utf-8') as f:
        assert '"TBoilerSet" :T CONSTANT)\n (:PAR :N X :V 70)' in f.read().replace('\r\n', '\n')
    assert values['design_temperature_c'][0] <= sc.SOLVER_PARAMETERS['cold_laying_max_single_c'][0]
    #no catalogue page names the delivered T-piece
    assert values['tee_type'][1].startswith(sc.TO_CONFIRM)
    for name in ('empty_project', 'db_default_values'):
        assert not os.path.exists(os.path.join(os.path.dirname(folder), name, sdb.TEMPLATE_PARAMETERS_FILE))
