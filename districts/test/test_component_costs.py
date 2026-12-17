# coding=utf-8
"""Costed components (OpenSpec change component-costs): the formula parser, the parameters of a template, the detection
and the sizes, the cost of a component (type or override), the stage rules (no database)."""
import os

import pytest

from districts.utility_functions.component_list import (
    detectComponents, entrySize, evaluateFormula, newEntry, readTemplate, templateParameters,
)

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(PLUGIN, 'templates', 'db_default_values')
IDA = os.environ.get('DISTRICTS_TEST_PATH_DISTRICTS', 'C:\\Program Files (x86)\\IDA Districts\\')


def template(feature, name):
    return os.path.join(TEMPLATES, feature + '_templates', name, name + '.idm')


def test_formula_parser():
    values = {'rTank': 0.5, 'hTank': 2.0, 'Q_cond_1': 10500.0, 'nUnits': 0.4}
    assert evaluateFormula('pi*rTank^2*hTank', values) == pytest.approx(3.14159265 * 0.25 * 2)
    assert evaluateFormula('Q_cond_1*nUnits/1000', values) == pytest.approx(4.2)
    assert evaluateFormula('2^3^2', {}) == 512  # power is right-associative
    assert evaluateFormula('-(1+2)*3 - 4/2', {}) == -11
    assert evaluateFormula('qrat/1000', {'QRat': 5000.0}) == 5.0  # names case-insensitive, as IDA writes some upper case
    assert evaluateFormula('nUnits', {}, defaults={'nUnits': 1.0}) == 1.0
    for wrong in ('rTank*', 'unknown*2', '(1+2', '1 2', 'import os'):
        with pytest.raises(ValueError):
            evaluateFormula(wrong, values)


def test_parameters_skip_the_stored_state_of_a_sub_model():
    """the first line of a block may hold :X (...) with values of an earlier solution; the component's own :PAR lines count"""
    text = ('((MODEL :N "hx_substation" :T |hx| :X ((MODEL :N "hx2" :T |hx2|) (:PAR :N |QRat| :V 100000)))\n'
            ' (:PAR :N |VolA| :V 0.01)\n (:PAR :N |QRat| :V 10000)\n (:RES :N |model| :V "HP_MODEL"))\n'
            '((:EO :N "BOIL1CIRC" :T BOIL1CIRC)\n (:PAR :N ETAPRIMARY :V 0.9))\n')
    params = templateParameters(text)
    assert params['hx_substation']['QRat'] == 10000.0 and params['hx_substation']['@model'] == 'HP_MODEL'
    assert params['BOIL1CIRC'] == {'ETAPRIMARY': 0.9}


def test_detection_and_sizes_of_the_default_templates():
    """a customer's heat exchanger is its substation, sized by QRat; an ideal boiler (QMax unlimited) by its simulated
    peak; valves and expansion vessels are not proposed (included in the substation and plant prices)"""
    customer = {c['component']: c for c in detectComponents(template('customer', '1_simplified_consumer'), 'customer')}
    assert set(customer) == {'hx_substation'}
    hx = customer['hx_substation']
    assert (hx['type'], hx['source'], hx['expr'], hx['stage_rule']) == ('heat_exchanger', 'formula', 'QRat/1000', 'all_stages')
    params = readTemplate(template('customer', '1_simplified_consumer'))[1]
    entry = newEntry('customer', '1_simplified_consumer', 'hx_substation', 'heat_exchanger', 'formula', 'QRat/1000', 'kW', 'all_stages', ida_type='|hx|')
    assert entrySize(entry, params) == pytest.approx(10.0)
    plant = {c['component']: c for c in detectComponents(template('energy_plant', '1_ideal_heat_source'), 'energy_plant')}
    boiler = plant['BOIL1CIRC']
    assert (boiler['type'], boiler['source'], boiler['expr']) == ('boiler', 'peak', 'heat')
    entry = newEntry('energy_plant', 't', 'BOIL1CIRC', 'boiler', 'peak', 'heat', 'kW', 'steps')
    assert entrySize(entry, {}, {'heat': 640.0, 'cold': 0.0}) == 640.0
    assert entrySize(entry, {}, None) is None  # no simulated results: no size
    tank = {c['component']: c for c in detectComponents(template('customer', '4_simplified_consumer_hp'), 'customer')}['dhw_tank_sub']
    assert (tank['type'], tank['expr']) == ('tank', 'pi*rTank^2*hTank')


def test_heat_pump_size_from_its_model_resource():
    """HP_B2B takes Q_cond_1 from its model (:RES model): the template's DB-RESOURCE, else IDA's dbdata.lsp"""
    if not os.path.exists(os.path.join(IDA, 'lib', 'districts', 'dbdata.lsp')):
        pytest.skip('IDA Districts not installed')
    path = template('customer', '4_simplified_consumer_hp')
    params = readTemplate(path, IDA)[1]
    entry = newEntry('customer', 't', 'HP_B2B_substation', 'heat_pump_brine', 'formula', 'Q_cond_1*nUnits/1000', 'kW', 'steps', ida_type='HP_B2B')
    assert params['HP_B2B_substation']['Q_cond_1'] == 10500.0 and entrySize(entry, params) == pytest.approx(4.2)
    # without the resource nothing is guessed
    assert entrySize(entry, readTemplate(path)[1]) is None


def test_feature_parameters_over_the_template_values():
    """the parameter mapping's values of a feature override the template's, names compared case-insensitively"""
    from districts.utility_functions.component_costs import featureParameters
    template_values = {'dhw_tank_sub': {'rTank': 0.55, 'hTank': 1.2}, 'hx_substation': {'QRat': 10000.0}}
    merged = featureParameters(template_values, {'dhw_tank_sub': {'RTANK': 0.3}, 'hx_substation': {'QRat': 30000.0}})
    assert merged['dhw_tank_sub'] == {'hTank': 1.2, 'RTANK': 0.3} and merged['hx_substation'] == {'QRat': 30000.0}
    assert featureParameters(template_values, None) is template_values
    entry = newEntry('customer', 't', 'dhw_tank_sub', 'tank', 'formula', 'pi*rTank^2*hTank', 'm³', 'all_stages', ida_type='TANKSTRAT')
    assert entrySize(entry, merged) == pytest.approx(3.14159265 * 0.09 * 1.2)


def test_override_of_one_feature_and_of_all():
    from districts.utility_functions.component_costs import componentNotes, overrideFor
    scenario = {'overrides': [{'component_name': 'hx', 'feature_id': None, 'investment_eur': 4000.0},
                              {'component_name': 'hx', 'feature_id': 12, 'investment_eur': 10.0}]}
    assert overrideFor(scenario, 'hx', 12)['investment_eur'] == 10.0
    assert overrideFor(scenario, 'hx', 13)['investment_eur'] == 4000.0
    assert overrideFor(scenario, 'boiler', 12) is None
    summary = [{'name': 'a', 'type': 'chiller', 'no_size': 0, 'has_costs': False, 'overridden': 0, 'outside': 0},
               {'name': 'b', 'type': 'tank', 'no_size': 2, 'has_costs': True, 'overridden': 0, 'outside': 1}]
    assert componentNotes(summary) == [('no_costs', 'a', 'chiller'), ('no_size', 'b', 2), ('outside', 'b', 1)]


def stage_scenario():
    groups = {g: {'cost_group': g, 'start_price': None, 'escalation_pct': 0.0} for g in ('electricity', 'maintenance', 'investment')}
    return {'scenario': {'interest_pct': 0.0, 'period_a': 40, 'residual_value': False}, 'groups': groups, 'levels': {}}


def evaluation(items):
    return {'items': items, 'pump_item': {'cost': 0.0, 'lifetime': 15, 'maintenance_pct': 0.0}, 'pump_kw': 0.0, 'costs': {}, 'npv_yearly': {},
            'by_carrier': None}


def test_stage_rules_of_components():
    """spec: a boiler growing in steps buys f(700) - f(500) in year 10; a heat exchanger sized for all stages of a customer
    new in stage 2 is bought in year 10, an existing customer's once in year 0"""
    from districts.utility_functions.network_stages import stagesNpv
    stages = [{'version': 'v1', 'start': 0}, {'version': 'v2', 'start': 10}]
    boiler1 = {'cost': 50000.0, 'lifetime': 40, 'maintenance_pct': 0.0, 'name': 'boiler', 'stage_rule': 'steps', 'feature_costs': {'1': 50000.0}}
    boiler2 = dict(boiler1, cost=70000.0, feature_costs={'1': 70000.0})
    hx1 = {'cost': 3000.0, 'lifetime': 40, 'maintenance_pct': 0.0, 'name': 'hx', 'stage_rule': 'all_stages', 'feature_costs': {'7': 3000.0}}
    hx2 = dict(hx1, cost=6000.0, feature_costs={'7': 3000.0, '8': 3000.0})
    result = stagesNpv(stage_scenario(), stages, [evaluation({('component', 'boiler'): boiler1, ('component', 'hx'): hx1}),
                                                  evaluation({('component', 'boiler'): boiler2, ('component', 'hx'): hx2})], [0.0, 0.0])
    bought = {(inputs['start'], item['name']): item['cost'] for inputs in result['inputs'] for item in inputs['investments']}
    assert bought == {(0, 'boiler'): 50000.0, (10, 'boiler'): pytest.approx(20000.0), (0, 'hx'): 3000.0, (10, 'hx'): 3000.0}
    # sized for all stages: a substation that grows later is bought once at its largest size
    hx2_bigger = dict(hx1, cost=4000.0, feature_costs={'7': 4000.0})
    result = stagesNpv(stage_scenario(), stages, [evaluation({('component', 'hx'): hx1}), evaluation({('component', 'hx'): hx2_bigger})], [0.0, 0.0])
    bought = {(inputs['start'], item['name']): item['cost'] for inputs in result['inputs'] for item in inputs['investments']}
    assert bought == {(0, 'hx'): 4000.0}
