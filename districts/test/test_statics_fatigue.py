"""Fatigue B1 (change statics-fatigue): rainflow count, equivalent full cycles, Table 14 floor, S-N curves and Miner's
sum against hand values and the spec scenarios (EN 13941-1 6.7, 7.2.3)."""
from collections import Counter

import numpy as np
import pytest

from districts.utility_functions import statics_catalog as cat
from districts.utility_functions import statics_fatigue as sf


def counted(series):
    c: Counter = Counter()
    for r, n in sf.rainflow(series):
        c[r] += n
    return dict(c)


def test_rainflow_astm_example():
    #ASTM E1049 5.4.4: ranges 3 (0.5), 4 (1.5), 6 (0.5), 8 (1.0), 9 (0.5)
    assert counted([-2, 1, -3, 5, -1, 3, -4, 4, -2]) == {3.0: 0.5, 4.0: 1.5, 6.0: 0.5, 8.0: 1.0, 9.0: 0.5}


def test_reversals_drop_plateaus_and_monotone_points():
    assert list(sf.reversals([1, 2, 2, 3, 1, 1, 0, 4])) == [1, 3, 0, 4]
    assert counted([5, 5, 5]) == {}


def test_daily_cycle_equivalent_cycles():
    #a 20 K square wave once a day for a year: 365 full cycles of 20 K (two half cycles of the residue at the ends)
    t = np.array([70.0 + 20.0 * (np.sin(2 * np.pi * (h + 0.5) / 24) > 0) for h in range(8760)])
    assert sf.equivalentCycles(t) == pytest.approx(365 * (20 / 110) ** 4, rel=0.01)


def test_night_setback_below_the_floor():
    #spec: 365 cycles of 40 K a year, 30 years: about 190, the lower end 250 applies
    per_year = 365 * (40 / 110) ** 4
    assert per_year * 30 == pytest.approx(191.5, abs=0.5)
    assert sf.serviceCycles(per_year, 30, 'distribution_pipe') == (250.0, sf.SOURCE_LOWER)


def test_counted_cycles_above_the_floor():
    assert sf.serviceCycles(20.0, 30, 'transmission_pipe') == (600.0, sf.SOURCE_SIMULATION)


def test_no_results_upper_end():
    assert sf.serviceCycles(None, 30, 'service_pipe') == (2500.0, sf.SOURCE_UPPER)
    assert sf.serviceCycles(None, 50, 'station_pipe') == (840.0, sf.SOURCE_UPPER)


def test_table14_rows_and_service_life():
    assert sf.table14Row('transmission_pipe') == 'transmission'
    assert sf.table14Row('service_pipe') == 'house_connection'
    #a buried customer pipe is in function the pipe to the customer (statics-assumptions)
    assert sf.table14Row('customer_pipe') == 'house_connection'
    assert sf.table14Row('distribution_pipe') == sf.table14Row(None) == 'distribution'
    assert sf.table14Cycles('distribution', 40, False) == pytest.approx(335.0)
    assert sf.table14Cycles('distribution', 20, False) == 250.0
    assert sf.table14Cycles('distribution', 60, True) == pytest.approx(840.0 * 60 / 50)


def test_period_weighting():
    #spec: three weeks weighted 2000, 3000 and 3760 hours; each week's count times its weight per simulated hour
    weeks = [(1.0, 168.0, 2000.0), (2.0, 168.0, 3000.0), (0.5, 168.0, 3760.0)]
    assert sf.cyclesPerYear(weeks) == pytest.approx((1.0 * 2000 + 2.0 * 3000 + 0.5 * 3760) / 168)
    assert sf.cyclesPerYear([(10.0, 4380.0, 8760.0)]) == pytest.approx(20.0)


def test_sn_curves():
    assert sf.cyclesToFailure(500.0, 'butt_weld') == pytest.approx(10000.0)
    #curve 2: lower envelope with m = 4, at N = 100 the traced 1129 MPa
    assert cat.SN_CURVES['fillet_weld'][0] * 100 ** -0.25 == pytest.approx(1129, rel=0.01)
    assert sf.cyclesToFailure(0.0, 'butt_weld') == float('inf')


def test_miner_bend_and_class_override():
    #spec: S = 600 N/mm2, N0 = 500: N = (5000/600)^4 = 4823, D = 0.104; class B 0.69, class C 1.04
    b = sf.fatigueCheck(600.0, 500.0, 'butt_weld', 'B')
    assert b['damage'] == pytest.approx(500 / (5000 / 600) ** 4)
    assert b['utilisation'] == pytest.approx(0.69, abs=0.005) and b['verdict'] == 'pass'
    c = sf.fatigueCheck(600.0, 500.0, 'butt_weld', 'C')
    assert c['utilisation'] == pytest.approx(1.04, abs=0.005) and c['verdict'] == 'fail'
    assert 'Table 15' in c['source'] and 'class C' in c['source']


def test_applied_class():
    assert sf.appliedClass('B', None) == ('B', False)
    assert sf.appliedClass('B', 'C') == ('C', False)
    assert sf.appliedClass('B', 'A') == ('B', True)
    assert sf.appliedClass('A', 'x') == ('A', False)


def test_tresca_range():
    assert sf.trescaRange(100.0, -50.0) == 150.0
    assert sf.trescaRange(-80.0, -30.0) == 80.0
