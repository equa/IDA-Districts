# coding=utf-8
"""Pipe potential (OpenSpec change pipe-potential), pure functions: allowed flow, the levels a, b1, b2, b3 on small
networks, the approximation outside trees, steps without flow and the kW conversion.

    python -m pytest test/test_pipe_potential.py -v
"""
import datetime
import math

import numpy as np
import pytest

from districts.utility_functions import pipe_potential as pp
from districts.utility_functions import pipe_potential_validation as pv

LIMITS = {'r_max': 300.0, 'v_max': 3.0, 'dp_min': 0.5e5}
PAIR = (1, 2)
EP, J, C1, C2 = ('ep', 1), ('j', 1), ('c', 1), ('c', 2)
DN100, DN65 = 0.1071, 0.0703
K = 1e-5


def network(lines, flows, n=3, temp=70.0, pressures=None):
    """lines {lid: (start, end, d, length)}, flows {lid: supply flow (+ start->end)}; the return carries the same flow
    back; pressures {lid: (supply start, supply end, return start, return end)} [Pa]"""
    graph = {lid: (a, b) for lid, (a, b, _, _) in lines.items()}
    pipes, mdot, temps, pressure = {}, {}, {}, {}
    for lid, (_, _, d, length) in lines.items():
        flow = np.broadcast_to(np.asarray(flows[lid], dtype=float), (n,)).copy()
        for seq, sign in ((1, 1), (2, -1)):
            pipes[(lid, seq)] = {'d': d, 'k': K, 'length': length, 'p_max': None}
            mdot[(lid, seq)] = sign * flow
            temps[(lid, seq)] = np.full(n, temp if seq == 1 else temp - 30)
        if pressures:
            ss, se, rs, re = pressures[lid]
            pressure[(lid, 1)] = (np.full(n, ss), np.full(n, se))
            pressure[(lid, 2)] = (np.full(n, rs), np.full(n, re))
    return graph, pipes, mdot, temps, pressure if pressures else None


def loss(m, d, length, temp):
    rho, mu = pp.waterProperties(np.array([temp]))
    return float(pp.specificLoss(np.array([m]), d, K, rho, mu)[0]) * length


# ---------------------------------------------------------------- level a
def test_allowed_flow_of_dn100_reaches_r_max():
    allowed, by_velocity = pp.allowedFlow(DN100, K, np.array([70.0]), 300.0, 3.0)
    rho, mu = pp.waterProperties(np.array([70.0]))
    assert float(pp.specificLoss(allowed, DN100, K, rho, mu)[0]) == pytest.approx(300.0, rel=1e-4)
    assert not by_velocity[0]
    assert float(allowed[0] / (rho[0] * math.pi * DN100 ** 2 / 4)) < 3.0


def test_margin_of_a_dn100_pipe():
    graph, pipes, mdot, temp, _ = network({1: (EP, C1, DN100, 50.0)}, {1: [4.0, 5.0, 3.0]})
    result, _ = pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)
    a = result[1]['a']
    allowed_supply = float(pp.allowedFlow(DN100, K, np.array([70.0]), 300.0, 3.0)[0][0])
    allowed_return = float(pp.allowedFlow(DN100, K, np.array([40.0]), 300.0, 3.0)[0][0])
    assert a['mdot'] == pytest.approx(min(allowed_supply, allowed_return) - 5.0, rel=1e-6)
    assert a['step'] == 1 and a['criterion'] == 'R_max'


def test_pipe_over_its_limit():
    over = float(pp.allowedFlow(DN100, K, np.array([70.0]), 450.0, 10.0)[0][0])
    graph, pipes, mdot, temp, _ = network({1: (EP, C1, DN100, 50.0)}, {1: over})
    a = pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)[0][1]['a']
    assert a['mdot'] < 0 and a['utilisation'] > 1


def test_velocity_limit_binds_when_lower():
    graph, pipes, mdot, temp, _ = network({1: (EP, C1, DN100, 50.0)}, {1: 1.0})
    a = pp.calculate(graph, pipes, mdot, temp, None, {}, dict(LIMITS, v_max=0.5), PAIR)[0][1]['a']
    assert a['criterion'] == 'v_max'


# ---------------------------------------------------------------- b1
def tree(main_flow_margin=0.5):
    allowed = float(pp.allowedFlow(DN65, K, np.array([40.0]), 300.0, 3.0)[0][0])
    main = allowed - main_flow_margin
    lines = {1: (EP, J, DN65, 100.0), 2: (J, C1, DN100, 30.0), 3: (J, C2, DN100, 30.0)}
    return lines, {1: main, 2: main / 2, 3: main / 2}


def test_bottleneck_upstream_binds_b1():
    lines, flows = tree()
    graph, pipes, mdot, temp, _ = network(lines, flows)
    result, _ = pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)
    b1 = result[3]['b1']
    assert b1['mdot'] == pytest.approx(0.5, rel=1e-3)
    assert b1['binding_lid'] == 1 and not b1['approximate']
    assert result[3]['a']['mdot'] > 0.5


def test_no_pressures_leaves_b2_b3_empty():
    lines, flows = tree()
    graph, pipes, mdot, temp, _ = network(lines, flows)
    result, _ = pp.calculate(graph, pipes, mdot, temp, None, {1: 4e5}, LIMITS, PAIR)
    assert result[2]['b2']['mdot'] is None and result[2]['b2']['reason'] == 'outputs missing: p_lines'
    assert result[2]['b3']['reason'] == 'outputs missing: p_lines'


# ---------------------------------------------------------------- b2, b3
def pressured_tree():
    lines = {1: (EP, J, DN65, 100.0), 2: (J, C1, DN100, 30.0), 3: (J, C2, DN100, 30.0)}
    flows = {1: 4.0, 2: 2.0, 3: 2.0}
    # C1 has 2.0 bar, C2 only 0.6 bar (dp_min 0.5 bar); the plant 4.0 bar
    pressures = {1: (6.0e5, 5.5e5, 2.0e5, 2.5e5), 2: (5.5e5, 4.5e5, 2.5e5, 2.5e5), 3: (5.5e5, 3.1e5, 2.5e5, 2.5e5)}
    return network(lines, flows, pressures=pressures)


def test_customer_sharing_the_main_line_binds_b2():
    graph, pipes, mdot, temp, pressure = pressured_tree()
    result, _ = pp.calculate(graph, pipes, mdot, temp, pressure, {1: None}, LIMITS, PAIR)
    b2 = result[2]['b2']
    assert b2['binding_cid'] == 2 and b2['criterion'] == 'dp_min'
    # the added loss of the shared main line (supply 70 degC + return 40 degC) uses up C2's 0.1 bar
    added = (loss(4.0 + b2['mdot'], DN65, 100.0, 70.0) - loss(4.0, DN65, 100.0, 70.0)
             + loss(4.0 + b2['mdot'], DN65, 100.0, 40.0) - loss(4.0, DN65, 100.0, 40.0))
    assert added == pytest.approx(0.1e5, rel=1e-3)


def test_no_plant_limit_leaves_b3_empty():
    graph, pipes, mdot, temp, pressure = pressured_tree()
    result, _ = pp.calculate(graph, pipes, mdot, temp, pressure, {1: None}, LIMITS, PAIR)
    assert result[2]['b3']['mdot'] is None and result[2]['b3']['reason'] == 'no plant limit'


def test_plant_limit_binds_b3():
    graph, pipes, mdot, temp, pressure = pressured_tree()
    # the plant delivers 4.0 bar, its limit 4.2 bar: the raise for C1 is the path loss of line 2 and the main line
    result, _ = pp.calculate(graph, pipes, mdot, temp, pressure, {1: 4.2e5}, LIMITS, PAIR)
    b3 = result[2]['b3']
    assert b3['criterion'] == 'dp_plant' and b3['binding_epid'] == 1
    m = b3['mdot']
    added = sum(loss(f + m, d, length, t) - loss(f, d, length, t)
                for f, d, length in ((4.0, DN65, 100.0), (2.0, DN100, 30.0)) for t in (70.0, 40.0))
    assert added == pytest.approx(0.2e5, rel=1e-3)


def test_pipe_rating_binds_b3():
    graph, pipes, mdot, temp, pressure = pressured_tree()
    pipes[(1, 1)]['p_max'] = 6.05e5
    b3 = pp.calculate(graph, pipes, mdot, temp, pressure, {1: 10e5}, LIMITS, PAIR)[0][2]['b3']
    assert b3['criterion'] == 'p_max' and b3['binding_lid'] == 1


# ---------------------------------------------------------------- approximation, no flow
def test_ring_is_approximate():
    J2 = ('j', 2)
    lines = {1: (EP, J, DN100, 50.0), 2: (J, J2, DN100, 50.0), 3: (EP, J2, DN100, 80.0), 4: (J2, C1, DN100, 20.0)}
    graph, pipes, mdot, temp, _ = network(lines, {1: 2.0, 2: 1.0, 3: 1.0, 4: 2.0})
    b1 = pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)[0][4]['b1']
    assert b1['approximate'] and b1['mdot'] is not None


def test_line_without_flow_follows_the_graph():
    lines, flows = tree()
    flows[3] = 0.0
    graph, pipes, mdot, temp, _ = network(lines, flows)
    b1 = pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)[0][3]['b1']
    assert b1['approximate'] and b1['binding_lid'] == 1


def test_cancel_returns_none():
    lines = {lid: (('j', lid - 1) if lid > 1 else EP, ('j', lid), DN100, 10.0) for lid in range(1, 80)}
    graph, pipes, mdot, temp, _ = network(lines, {lid: 1.0 for lid in lines})
    assert pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR, cancelled=lambda: True) is None


# ---------------------------------------------------------------- units
def test_kw_and_delta_t():
    assert pp.toKw(1.0, 30.0) == pytest.approx(125.7)
    assert pp.defaultDeltaT(70, 40) == 30 and pp.defaultDeltaT(None, None) == 15 and pp.defaultDeltaT(None, None, cooling=True) == 4
    # a changed ΔT scales the kW, the stored kg/s stays
    assert pp.toKw(2.0, 20.0) / pp.toKw(2.0, 30.0) == pytest.approx(2 / 3)


def test_mean_simulated_delta_t():
    graph, pipes, mdot, temp, _ = network({1: (EP, C1, DN100, 50.0)}, {1: 2.0})
    assert pp.calculate(graph, pipes, mdot, temp, None, {}, LIMITS, PAIR)[1][1] == pytest.approx(30.0)


# ---------------------------------------------------------------- validation (pure)
def test_period_base_keeps_its_weeks():
    base = {'annual': False, 'weeks': [{'start_day': 10}, {'start_day': 100}, {'start_day': 200}]}
    assert pv.validationWeeks(base, [5, 50], datetime.datetime(2026, 4, 12, 8)) == ([10, 100, 200], False)


def test_annual_base_adds_the_week_of_t_star():
    t_star = datetime.datetime(2026, 1, 14, 8)  # day 13
    starts, sample = pv.validationWeeks({'annual': True}, [40, 150, 300], t_star)
    assert sample and starts == [10, 40, 150, 300] and any(pv.covers(s, 7, 13) for s in starts)
    # already covered: nothing added
    assert pv.validationWeeks(None, [9, 150], t_star) == ([9, 150], True)
    # at the end of the year the week stays inside it
    assert pv.validationWeeks(None, [], datetime.datetime(2026, 12, 31, 12))[0] == [358]


def comparison_series():
    times = [datetime.datetime(2026, 1, 14, h) for h in range(3)]
    series = {'R_max': {(1, 1): np.array([0.8, 0.99, 0.9]), (2, 1): np.array([0.5, 0.6, 0.7])}, 'dp_min': {7: np.array([0.4, 0.5, 0.6])}}
    return times, series


def test_comparison_of_a_confirmed_forecast():
    times, series = comparison_series()
    forecast = {'mdot': 0.8, 'criterion': 'R_max', 'time': times[1]}
    result = pv.comparison(forecast, series, times, (1, 1), False, ['v1_p1'])
    assert result['utilisation'] == pytest.approx(0.99) and result['error_pct'] == pytest.approx(-1.0)
    assert result['other_binding'] == [] and result['maxima']['dp_min']['utilisation'] == pytest.approx(0.6)


def test_comparison_names_another_binding_limit():
    times, series = comparison_series()
    series['dp_min'][7] = np.array([0.4, 0.5, 1.3])
    result = pv.comparison({'mdot': 0.8, 'criterion': 'R_max', 'time': times[1]}, series, times, (1, 1), True, ['v1_p1'])
    assert [o['criterion'] for o in result['other_binding']] == ['dp_min'] and result['sample']


def test_conservative_estimate_has_a_negative_error():
    times, series = comparison_series()
    series['R_max'][(1, 1)] = np.array([0.6, 0.7, 0.65])
    assert pv.comparison({'mdot': 0.8, 'criterion': 'R_max', 'time': times[1]}, series, times, (1, 1), False, [])['error_pct'] == pytest.approx(-30.0)


def test_failed_validation_keeps_the_message():
    failed = pv.failedComparison({'mdot': 0.8, 'criterion': 'R_max', 'time': None}, 'Solver failed', ['v1_p1'])
    assert failed['status'] == 'failed' and failed['message'] == 'Solver failed'


def test_utilisations_of_a_run():
    graph, pipes, mdot, temp, pressure = pressured_tree()
    series = pv.utilisations(graph, pipes, mdot, temp, pressure, {1: 4.2e5}, LIMITS, PAIR)
    # C2 has 0.6 bar with Δp_min 0.5 bar, the plant 4.0 of 4.2 bar
    assert series['dp_min'][2][0] == pytest.approx(0.5 / 0.6)
    assert series['dp_plant'][1][0] == pytest.approx(4.0 / 4.2)
    assert series['R_max'][(1, 1)][0] == pytest.approx(loss(4.0, DN65, 1.0, 70.0) / 300.0)
