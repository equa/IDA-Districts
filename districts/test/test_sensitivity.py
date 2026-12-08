# coding=utf-8
"""Sensitivity analysis of the cost optimization (OpenSpec change cost-sensitivity): parameter rows, variant designs,
overrides, statistics (unit tests)."""
import pytest

from districts.utility_functions.economics import netPresentValue
from districts.utility_functions.sensitivity import (
    applyOverrides, boundValue, correlations, designVariants, flips, parameterRows, robustness, spearman, tornado, variantCount,
    variantParameters, variedBounds,
)


def scenario():
    groups = {'electricity': {'cost_group': 'electricity', 'start_price': 0.25, 'escalation_pct': 2.0},
              'investment': {'cost_group': 'investment', 'start_price': None, 'escalation_pct': 2.0},
              'heat': {'cost_group': 'heat', 'start_price': None, 'escalation_pct': 2.0}}
    return {'scenario': {'interest_pct': 3.0, 'period_a': 40, 'residual_value': True, 'default_surface': 'paved'},
            'components': {'pumps': {'a_eur': 0.0, 'b_eur': 100.0, 'n_exp': 1.0, 'maintenance_pct': 2.5, 'lifetime_a': 15.0}},
            'groups': groups, 'levels': {}, 'curves': {'heat': [(70, 0.10), (95, 0.14)]}, 'trench': {'paved': (155.0, 9.4)}}


PARMS = {'price_kh': 1.0, 'price_kwh': 0.5, 'dp_spez_max': 300.0, 'v_max': 3.0}


def test_rows_with_base_values():
    rows = {r['key']: r for r in parameterRows(scenario(), PARMS)}
    assert rows['interest_pct']['base'] == 3.0 and rows['period_a']['base'] == 40
    assert rows['price:electricity']['base'] == 0.25 and rows['price:heat']['base'] == 1.0
    # no start price, no curve: not offered
    assert 'price:fuel' not in rows and 'price:cold' not in rows
    assert rows['escalation:investment']['base'] == 2.0 and rows['factor:pipe']['base'] == 1.0
    assert rows['dp_spez_max']['base'] == 300.0 and rows['v_max']['base'] == 3.0


def test_relative_and_absolute_bounds():
    assert boundValue(3.0, 'rel', -50) == pytest.approx(1.5) and boundValue(3.0, 'rel', 50) == pytest.approx(4.5)
    assert boundValue(3.0, 'abs', 5) == 5.0
    bounds = variedBounds([{'key': 'period_a', 'base': 40.0, 'mode': 'rel', 'minus': -33, 'plus': 10}])
    assert bounds['period_a'] == (40.0, 27.0, 44.0)  # whole years


def test_one_at_a_time_and_combinations():
    bounds = {'interest_pct': (3.0, 1.5, 4.5), 'price:electricity': (0.25, 0.2, 0.35)}
    variants = designVariants(bounds)
    assert len(variants) == 5 == variantCount(2, 'one_at_a_time', 0)
    assert variants[0] == {'name': 'base', 'values': {'interest_pct': 3.0, 'price:electricity': 0.25}}
    assert {'name': 'interest_pct +', 'values': {'interest_pct': 4.5, 'price:electricity': 0.25}} in variants
    combos = designVariants(bounds, 'combinations')
    assert len(combos) == 9 == variantCount(2, 'combinations', 0)
    assert len({tuple(sorted(v['values'].items())) for v in combos}) == 9


def test_sample_is_reproducible_and_stratified():
    bounds = {'interest_pct': (3.0, 1.0, 5.0), 'period_a': (40.0, 20.0, 50.0)}
    first, second = designVariants(bounds, 'sample', 20, seed=7), designVariants(bounds, 'sample', 20, seed=7)
    assert first == second and len(first) == 21 == variantCount(2, 'sample', 20)
    assert designVariants(bounds, 'sample', 20, seed=8) != first
    # one value in each fifth of the range per 5 strata
    values = sorted(v['values']['interest_pct'] for v in designVariants(bounds, 'sample', 5, seed=1)[1:])
    assert all(1.0 + 0.8 * k <= value <= 1.0 + 0.8 * (k + 1) for k, value in enumerate(values))
    assert all(float(v['values']['period_a']).is_integer() for v in first)


def test_overrides_leave_the_scenario_unchanged():
    base = scenario()
    changed = applyOverrides(base, {'interest_pct': 5.0, 'period_a': 30.0, 'price:electricity': 0.3, 'price:heat': 2.0,
                                    'escalation:investment': 0.0, 'factor:trench': 1.5, 'factor:pumps': 0.5, 'factor:pipe': 1.2})
    assert base == scenario()
    sc = changed['scenario']
    assert sc['interest_pct'] == 5.0 and sc['period_a'] == 30 and changed['components']['pumps']['b_eur'] == 50.0
    assert changed['groups']['electricity']['start_price'] == 0.3 and changed['groups']['investment']['escalation_pct'] == 0.0
    assert changed['curves']['heat'] == [(70, pytest.approx(0.20)), (95, pytest.approx(0.28))]
    assert changed['trench']['paved'] == (pytest.approx(232.5), pytest.approx(14.1)) and changed['cost_factors']['pipe'] == 1.2
    # the NPV follows the overridden interest as netPresentValue does
    items = [{'cost': 1000.0, 'lifetime': 40, 'maintenance_pct': 0.0}]
    assert netPresentValue(changed, items, {})['npv'] == pytest.approx(netPresentValue(dict(base, scenario=dict(base['scenario'], interest_pct=5.0, period_a=30)), items, {})['npv'])
    assert applyOverrides(base, {}) is base


def test_variant_parameters_split_run_and_scenario_values():
    parms = variantParameters(dict(PARMS, scenario=1), {'interest_pct': 5.0, 'dp_spez_max': 200.0, 'price_kh': 2.0})
    assert parms['overrides'] == {'interest_pct': 5.0} and parms['dp_spez_max'] == 200.0 and parms['price_kh'] == 2.0
    assert parms['scenario'] == 1 and PARMS['dp_spez_max'] == 300.0


def test_spearman():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 1, 1], [1, 2, 3]) == 0.0
    assert spearman([1, 2, 2, 3], [1, 2, 2, 3]) == pytest.approx(1.0)  # ties


def analysis():
    change = {'version': 'v', 'line': 114, 'before': [5], 'after': [4], 'larger': False}
    variants = [{'name': 'base', 'values': {'interest_pct': 3.0, 'price:electricity': 0.25}, 'result': {'npv': 100.0, 'npv_after': 100.0, 'changes': []}},
                {'name': 'interest_pct -', 'values': {'interest_pct': 1.5, 'price:electricity': 0.25}, 'result': {'npv': 120.0, 'npv_after': 118.0, 'changes': []}},
                {'name': 'interest_pct +', 'values': {'interest_pct': 4.5, 'price:electricity': 0.25}, 'result': {'npv': 90.0, 'npv_after': 85.0, 'changes': [change]}},
                {'name': 'price:electricity -', 'values': {'interest_pct': 3.0, 'price:electricity': 0.2}, 'result': {'npv': 98.0, 'npv_after': 98.0, 'changes': []}},
                {'name': 'price:electricity +', 'values': {'interest_pct': 3.0, 'price:electricity': 0.35}, 'result': {'npv': 104.0, 'npv_after': 104.0, 'changes': []}}]
    return {'design': 'one_at_a_time', 'bounds': {'interest_pct': [3.0, 1.5, 4.5], 'price:electricity': [0.25, 0.2, 0.35]}, 'variants': variants}


def test_tornado_flips_and_robustness():
    result = analysis()
    assert tornado(result) == [('interest_pct', 118.0, 85.0), ('price:electricity', 98.0, 104.0)]
    assert flips(result) == {('v', 114): {'before': [5], 'base': None, 'after': {'interest_pct +': [4]}}}
    assert robustness(result) == {('v', 114): pytest.approx(0.25)}
    ranked = correlations(result)
    assert ranked[0][0] == 'interest_pct' and ranked[0][1] < 0
    assert tornado(dict(result, design='sample')) == []


def test_base_variant_changing_a_line():
    """the base variant's own step is the reference: a line every variant changes the same way is no flip; a variant
    keeping the run's pipe where the base changes it is one"""
    from districts.utility_functions.sensitivity import baseStep, baseStepText
    result = analysis()
    change = {'version': 'v', 'line': 117, 'before': [6], 'after': [7], 'larger': True}
    for v in result['variants']:
        v['result']['changes'] = [dict(change)]
    assert flips(result) == {} and robustness(result) == {}
    result['variants'][1]['result']['changes'] = []
    assert flips(result) == {('v', 117): {'before': [6], 'base': [7], 'after': {'interest_pct -': [6]}}}
    assert robustness(result) == {('v', 117): pytest.approx(0.25)}
    # the run simulated the same step after its best iteration and found it worse
    result.update(mode='estimate', basis={'iteration': 1})
    rows = [{'iteration': 1, 'npv': 1181627.0, 'npv_next': 1179058.0, 'steps': [{'line': 117, 'larger': True}]}, {'iteration': 2, 'npv': 1184226.0}]
    info = baseStep(result, rows)
    assert info['tested'] and info['iteration'] == 2 and info['npv_diff'] == pytest.approx(2599.0) and info['model_diff'] == pytest.approx(-2569.0)
    assert "+2'599" in baseStepText(info) and '117 larger' in baseStepText(info)
    assert baseStep(dict(result, mode='full'), rows) is None


def test_parallel_plot_selects_and_filters():
    """the interactive parallel coordinates: a click near a line selects its variant, a drag along an axis sets a
    filter rectangle (the variants outside light), a double click on that axis removes it"""
    from types import SimpleNamespace
    from districts.sensitivity_widget import ParallelPlot
    from districts.utility_functions.sensitivity_plots import parallelData
    result = analysis()
    for v in result['variants']:
        v['result']['split_after'] = {'investment': 1000.0, 'pump_energy': v['result']['npv_after'] - 1000.0}
    selected, filtered = [], []
    state: dict = {'selected': None, 'brushes': {}}
    plot = ParallelPlot(state, selected.append, lambda: filtered.append(True))
    plot.setAnalysis(result)
    _, _, scaled = parallelData(result)

    def event(x, y, dblclick=False):
        return SimpleNamespace(inaxes=plot.ax, button=1, xdata=x, ydata=y, dblclick=dblclick)
    # a click on the interest axis at the value of 'interest_pct +' (the highest interest: 1.0)
    plot.onPress(event(0.0, scaled['interest_pct +'][0]))
    plot.onRelease(event(0.0, scaled['interest_pct +'][0]))
    assert selected == ['interest_pct +']
    # a drag on the interest axis over the upper half keeps the variants with interest 3 % and 4.5 %
    plot.onPress(event(0.0, 0.45))
    plot.onMotion(event(0.0, 1.0))
    plot.onRelease(event(0.0, 1.0))
    assert set(state['brushes']) == {0} and filtered
    assert set(plot.passing()) == {'base', 'interest_pct +', 'price:electricity -', 'price:electricity +'}
    plot.onPress(event(0.0, 0.7, dblclick=True))
    assert state['brushes'] == {} and len(plot.passing()) == 5


def test_parallel_plot_without_warnings():
    """selecting the base or filtering it out draws no matplotlib warning (legend, layout)"""
    import warnings
    from matplotlib.figure import Figure
    from districts.utility_functions.sensitivity_plots import parallelCoordinates
    result = analysis()
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        for selected, brushes in (('base', {}), (None, {0: (0.9, 1.0)}), ('interest_pct +', {0: (0.9, 1.0)})):
            figure = Figure(figsize=(9, 3.6))
            parallelCoordinates(figure.add_subplot(111), result, selected, brushes)
            figure.subplots_adjust(left=0.04, right=0.9, top=0.9, bottom=0.3)
            figure.canvas.draw() if figure.canvas else None


def test_flip_matrix_columns_and_pipe_texts():
    """one column per variant changing a line; a bundle of equal pipes named once, with ↑ / ↓ against the base"""
    from districts.utility_functions.sensitivity import flipColumns, pipeText
    assert flipColumns(analysis()) == ['interest_pct +']
    catalog = {4: {'name': 'DN 40', 'd': 0.04}, 5: {'name': 'DN 50', 'd': 0.05}, 6: {'name': 'DN 65', 'd': 0.065}}
    assert pipeText([5, 5], catalog) == 'DN 50'
    assert pipeText([4, 4], catalog, [5, 5]) == 'DN 40 ↓' and pipeText([6], catalog, [5]) == 'DN 65 ↑'


def test_plot_undocks_and_docks():
    """a plot moves into a window of its own and back when that window closes"""
    from qgis.PyQt.QtWidgets import QLabel
    from districts.sensitivity_widget import Detachable
    content = QLabel('plot')
    box = Detachable('Tornado chart', content)
    box.undock()
    assert box.window_ is not None and content.parent() is box.window_ and box.button.text() == 'Dock'
    box.window_.close()
    assert box.window_ is None and content.parent() is box and box.button.text() == 'Undock'


# ---------------------------------------------------------------- validation by simulation (change sensitivity-validation)
def estimate():
    """an estimate whose variant 'interest_pct +' makes line 114 smaller"""
    result = analysis()
    result['mode'] = 'estimate'
    for v in result['variants']:
        v['result']['steps'] = []
        v['result']['split'] = {'investment': 50.0, 'penalties': 2.0}
    result['variants'][2]['result']['steps'] = [{'line': 114, 'stage': 1, 'after': {'1': 4, '2': 4}}]
    return result


def test_what_can_be_validated():
    from districts.utility_functions.sensitivity import canValidate, validationTargets
    est = estimate()
    assert canValidate(est) is None
    assert canValidate(dict(est, mode='full'))
    # saved before the steps were saved: run the estimate again
    old = analysis()
    old['mode'] = 'estimate'
    assert 'again' in canValidate(old)
    assert validationTargets(est, 'all') == ['interest_pct +']
    assert validationTargets(est, 'selected', selected='base') == []
    assert validationTargets(est, 'selected', selected='interest_pct +') == ['interest_pct +']
    assert validationTargets(est, 'filtered', passing=['base', 'interest_pct -']) == []


def test_next_free_validation_version():
    from districts.utility_functions.sensitivity import validationVersion
    assert validationVersion('base1', {'base1', 'base1_s0'}) == 'base1_v1'
    assert validationVersion('base1', {'base1_v1', 'base1_v2'}) == 'base1_v3'


def test_forecast_too_optimistic():
    """spec scenario: forecast -2'500 €, simulation +2'600 €: error 5'100 €, not confirmed, the point above the diagonal"""
    from matplotlib.figure import Figure
    from districts.utility_functions.sensitivity import limitText, validationResult, validationRows
    from districts.utility_functions.sensitivity_plots import validationPlot
    est = estimate()
    variant = est['variants'][2]
    variant['result'].update(npv=100000.0, npv_after=97500.0)
    row = {'iteration': 0, 'npv': 102600.0, 'split': {'investment': 50.0, 'penalties': 7.0}}
    limits = {'base1_v1': {'peak': [114], 'p_max': False}}
    check = validationResult(variant, row, ['base1_v1'], limits)
    assert check['error_eur'] == pytest.approx(5100.0) and not check['confirmed']
    assert check['penalty_change'] == pytest.approx(5.0) and check['error_pct'] == pytest.approx(100 * 5100 / 102600)
    assert limitText(limits) == '114'
    variant['validation'] = check
    rows = {r[0]: r for r in validationRows(est)}
    assert rows['interest_pct +'][3] == 102600.0 and rows['interest_pct +'][9] == 'base1_v1'
    assert 'no pipe' in rows['base'][6]
    ax = Figure().add_subplot(111)
    assert validationPlot(ax, est) == 1
    import numpy as np
    x, y = (float(value) for value in np.asarray(ax.collections[0].get_offsets())[0])
    assert (x, y) == (-2500.0, 2600.0) and y > x


def test_validation_plot_without_points():
    from matplotlib.figure import Figure
    from districts.utility_functions.sensitivity_plots import validationPlot
    assert validationPlot(Figure().add_subplot(111), estimate()) == 0


def test_lines_over_a_limit():
    """the current pipes against the limits a smaller pipe must keep: every line over a tiny velocity limit, the plant
    pressure above p_max"""
    import numpy as np
    from .test_cost_model import CATALOG, model
    m = model()
    assert m.limitLines() == {'peak': [], 'p_max': False}
    m.v_max = 1e-6
    assert m.limitLines()['peak'] == sorted(m.lines)
    m = model(p_plant=np.full(2, 17e5), p_max={pid: 16 for pid in CATALOG})
    assert m.limitLines()['p_max'] is True
