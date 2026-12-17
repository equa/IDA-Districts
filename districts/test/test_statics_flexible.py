# coding=utf-8
"""Checks of flexible and plastic pipes (OpenSpec change statics-plastic-flexible), pure functions: the pressure
ratings as permissible times, Miner's sum (ISO 13760) with the spec scenarios, the hours of representative weeks,
the friction-limited axial stress of isoflex, straight runs, and the transition rules.

    python -m pytest test/test_statics_flexible.py -v
"""
import math

import pytest

from districts.utility_functions import statics_checks as sc, statics_fe as fe, statics_flexible as sx

from .flexible_pipe_catalog import RATINGS

ISOPEX_H = RATINGS['isoplus isopex H']
ISOCLIMA = RATINGS['isoplus isoclima']


# ---------------------------------------------------------------- ratings
def test_rating_point_gives_its_years():
    #80 degC: 1 a 8.0, 5 a 7.8, 10 a 7.7, 25 a 7.6 bar
    years, extrapolated = sx.permissibleYears(ISOPEX_H, 80, 7.7)
    assert years == pytest.approx(10.0) and not extrapolated


def test_between_rating_years_log_interpolation():
    years, _ = sx.permissibleYears(ISOPEX_H, 80, 7.75)
    assert years == pytest.approx(10 ** ((math.log10(5) + 1.0) / 2), rel=1e-6)


def test_between_rating_temperatures():
    #75 degC lies between the 70 and 80 degC columns
    y70, _ = sx.permissibleYears(ISOPEX_H, 70, 8.0)
    y80, _ = sx.permissibleYears(ISOPEX_H, 80, 8.0)
    y75, _ = sx.permissibleYears(ISOPEX_H, 75, 8.0)
    assert y80 < y75 < y70


def test_below_the_lowest_column_uses_it():
    assert sx.permissibleYears(ISOPEX_H, 5, 17.4) == sx.permissibleYears(ISOPEX_H, 10, 17.4)


def test_above_the_highest_column_is_zero():
    assert sx.permissibleYears(ISOPEX_H, 96, 6.0)[0] == 0.0


def test_low_pressure_extrapolated_and_capped():
    years, extrapolated = sx.permissibleYears(ISOPEX_H, 70, 6.0)
    assert extrapolated and years == sx.MAX_YEARS


def test_single_point_column():
    #isoclima has only (5 a, 60 degC, 7.7 bar)
    assert sx.yearsOnLine([(5.0, 7.7)], 7.0) == (5.0, True)
    assert sx.yearsOnLine([(5.0, 7.7)], 8.0) == (0.0, False)
    assert sx.permissibleYears(ISOCLIMA, 40, 11.6)[0] == pytest.approx(50.0)


# ---------------------------------------------------------------- Miner's sum
def test_continuous_operation_at_a_rating_point():
    damage, extrapolated = sx.minerPerYear({80: 8760.0}, ISOPEX_H, 7.7, t_peak=95)
    check = sx.lifetimeCheck(damage, 30.0, extrapolated)
    assert check['value'] == pytest.approx(10.0) and check['utilisation'] == pytest.approx(3.0)
    assert check['verdict'] == 'fail' and 'ISO 13760' in check['source']


def test_low_pressure_passes_extrapolated():
    damage, extrapolated = sx.minerPerYear({70: 8760.0}, ISOPEX_H, 6.0, t_peak=95)
    check = sx.lifetimeCheck(damage, 30.0, extrapolated)
    assert check['verdict'] == 'pass' and check['extrapolated'] and check['value'] > 30


def test_class_above_the_peak_fails():
    damage, _ = sx.minerPerYear({97: 10.0, 70: 8750.0}, ISOPEX_H, 6.0, t_peak=95)
    assert math.isinf(damage)
    assert sx.lifetimeCheck(damage, 30.0, False)['verdict'] == 'fail'


def test_profile_of_the_standard_is_about_its_life():
    #EN 15632-2 profile: 29 a at 80 degC + 1 a at 90 degC (+100 h at 95 degC) for 30 years at 6 bar
    hours = {80: 8760.0 * 29 / 30, 90: 8760.0 / 30}
    damage, _ = sx.minerPerYear(hours, ISOPEX_H, 6.0, t_peak=95)
    assert 1.0 / damage > 30.0


# ---------------------------------------------------------------- representative weeks
def test_week_weights_count_like_a_year():
    week = 168.0
    winter = ([85.0] * 168, week, 26 * week)
    summer = ([65.0] * 168, week, 26 * week)
    hours = sx.temperatureHours([winter, summer])
    assert hours == pytest.approx({85: 26 * week, 65: 26 * week})
    year = sx.temperatureHours([([85.0] * 4368 + [65.0] * 4368, 8736.0, 8736.0)])
    assert year == pytest.approx(hours)


def test_annual_run_counts_8760_hours():
    hours = sx.temperatureHours([([70.0, 70.4, 71.6, None], 3.0, 8760.0)])
    assert sum(hours.values()) == pytest.approx(8760.0) and set(hours) == {70, 72}


# ---------------------------------------------------------------- flexible metal pipes
def _isoflex28_friction():
    carriers = [{'d_o': 0.028, 'wall': 0.002, 'rho': 7850.0}]
    weight = fe.pipeWeight(carriers, 0.075)
    return fe.soil(0.8, 0.075, weight, 0.4, 19.0, 32.5)['f_ax'], fe.carrierProps(carriers[0])['A']


def test_short_house_connection_passes():
    f, area = _isoflex28_friction()
    sigma = sx.frictionStress(210000.0, 11.3e-6, 110.0, f, 8.0, area)
    assert sigma == pytest.approx(f * 4.0 / area / 1e6) and sigma < 150.0


def test_long_straight_run_reaches_full_restraint():
    f, area = _isoflex28_friction()
    sigma = sx.frictionStress(210000.0, 11.3e-6, 110.0, f, 150.0, area)
    assert sigma == pytest.approx(210000.0 * 11.3e-6 * 110.0) and sigma == pytest.approx(261.0, abs=0.5)
    assert sx.limitCheck('flex_axial_stress', sigma, 150.0, 'isoplus')['verdict'] == 'fail'


def test_run_lengths_end_at_free_nodes():
    sections = {1: ('a', 'b', 3.0), 2: ('b', 'c', 4.0), 3: ('c', 'd', 5.0), 4: ('b', 'e', 2.0)}
    #c ends a run (a bend above the angle); b joins 1, 2 and the branch 4
    runs = sx.runLengths(sections, free_nodes={'c'})
    assert runs == {1: 9.0, 2: 9.0, 4: 9.0, 3: 5.0}


# ---------------------------------------------------------------- limits and transitions
def test_temperature_and_pressure_limits():
    assert sx.limitCheck('flex_temperature_peak', 97, 95, 'isoplus')['verdict'] == 'fail'
    assert sx.limitCheck('flex_pressure', 6.5, 6, 'pipe')['verdict'] == 'fail'
    assert sx.limitCheck('flex_temperature_min', -45, -40, 'isoplus', lower=True)['verdict'] == 'fail'
    assert sx.limitCheck('flex_pressure', 6.5, None, 'pipe')['verdict'] == 'no data'


def test_transition_movement_without_a_limit():
    check = sx.transitionMovement(18.0, -3.0, None, sc.SOLVER_PARAMETERS['transition_max_movement_mm'][3])
    assert check['value'] == 18.0 and check['verdict'] == 'not confirmed'
    assert sx.transitionMovement(18.0, 3.0, 10.0, 'project')['verdict'] == 'fail'


def test_rigid_piece_to_the_tee():
    adjacency = {'t': [('tee', 1.2)], 'tee': [('t', 1.2), ('x', 30.0)], 'x': [('tee', 30.0)]}
    assert sx.rigidPieceLength('t', adjacency, lambda n: n == 'tee', 2.5) == pytest.approx(1.2)
    assert sx.rigidPieceLength('tee', adjacency, lambda n: n == 'tee', 2.5) == 0.0
    #no tee within reach: the rule does not apply
    assert sx.rigidPieceLength('x', adjacency, lambda n: False, 2.5) is None


def test_parameters_and_sources():
    defaults = sc.SOLVER_PARAMETERS
    assert defaults['transition_min_rigid_m'][0] == 2.5 and 'p. 12' in defaults['transition_min_rigid_m'][3]
    assert defaults['transition_max_movement_mm'][0] is None
    assert defaults['transition_max_movement_mm'][3].startswith(sc.TO_CONFIRM)
    assert defaults['flex_free_end_angle_deg'] == (30.0, 'deg', defaults['flex_free_end_angle_deg'][2], 'plugin assumption')
