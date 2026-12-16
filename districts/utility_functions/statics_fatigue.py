"""Fatigue B1 of steel pipes (change statics-fatigue, EN 13941-1 6.7, 7.2.3): rainflow count, equivalent full cycles,
Table 14 floor, S-N curves and Miner's sum. Pure functions, no QGIS or DB."""
import math

import numpy as np

from . import statics_catalog as cat

DT_REF = 110.0
M = 4.0
SOURCE_SIMULATION, SOURCE_LOWER, SOURCE_UPPER = 'simulation', 'table14_lower', 'table14_upper'
#customer_pipe: buried with a pipe bundle it is in function the pipe to the customer (statics-assumptions A1)
LINE_TYPE_ROWS = {'transmission_pipe': 'transmission', 'service_pipe': 'house_connection', 'customer_pipe': 'house_connection'}


# ---------------------------------------------------------------- cycles
def reversals(series):
    """Turning points of a series (plateaus collapsed, first and last point kept)."""
    x = np.asarray(series, dtype=float)
    x = x[np.isfinite(x)]
    if x.size < 2:
        return x
    keep = np.concatenate(([True], np.diff(x) != 0))
    x = x[keep]
    if x.size < 3:
        return x
    d = np.diff(x)
    turn = np.sign(d[1:]) != np.sign(d[:-1])
    return np.concatenate(([x[0]], x[1:-1][turn], [x[-1]]))


def rainflow(series):
    """[(range, count)] by the rainflow method of ASTM E1049 5.4.4; count 1.0 or 0.5 (half cycles of the residue)."""
    out = []
    stack: list = []
    for p in reversals(series):
        stack.append(float(p))
        while len(stack) >= 3:
            x = abs(stack[-1] - stack[-2])
            y = abs(stack[-2] - stack[-3])
            if x < y:
                break
            if len(stack) == 3:
                #Y contains the starting point: half cycle, the start is dropped
                out.append((y, 0.5))
                stack.pop(0)
            else:
                out.append((y, 1.0))
                last = stack.pop()
                stack.pop()
                stack.pop()
                stack.append(last)
    for a, b in zip(stack, stack[1:]):
        out.append((abs(b - a), 0.5))
    return out


def equivalentCycles(series, dt_ref=DT_REF, m=M):
    """Equivalent full cycles at dt_ref of one series, eq. (70)."""
    return sum(n * (r / dt_ref) ** m for r, n in rainflow(series) if r > 0)


def cyclesPerYear(counts):
    """Equivalent full cycles per year from [(cycles, hours, weight)]: a simulated stretch of `hours` stands for
    `weight` hours of the year (an annual run: one entry with weight 8760; a period week: the sum of its hours'
    weights)."""
    return sum(n * w / h for n, h, w in counts if h > 0)


# ---------------------------------------------------------------- Table 14
def table14Row(line_type):
    """Row of Table 14 for a line type; types other than transmission and service pipes count as distribution."""
    return LINE_TYPE_ROWS.get(line_type or '', 'distribution')


def table14Cycles(row, life, upper):
    """Table 14 value for a service life: the 30 and 50-year columns, linear between them, the 30-year column below
    30 years and the 50-year column scaled with the years above 50 (the standard gives no rule for these)."""
    i = 1 if upper else 0
    c30, c50 = cat.TABLE14[row][0][i], cat.TABLE14[row][1][i]
    if life <= 30.0:
        return c30
    if life <= 50.0:
        return c30 + (c50 - c30) * (life - 30.0) / 20.0
    return c50 * life / 50.0


def serviceCycles(per_year, life, line_type, continuous=False):
    """(N0 for the service life, source): the counted cycles, never below Table 14; per_year None means no
    simulation results, then the upper end, or the lower end for continuous or low temperature operation (Table 14
    Note 1)."""
    row = table14Row(line_type)
    if per_year is None:
        return table14Cycles(row, life, not continuous), SOURCE_LOWER if continuous else SOURCE_UPPER
    counted = per_year * life
    floor = table14Cycles(row, life, False)
    if counted >= floor:
        return counted, SOURCE_SIMULATION
    return floor, SOURCE_LOWER


# ---------------------------------------------------------------- S-N, Miner
def cyclesToFailure(s, curve):
    """N = (k/S)^m (eq. 72) of an S-N curve of Figure 29; infinite for S = 0."""
    k, m, _src = cat.SN_CURVES[curve]
    return math.inf if s <= 0 else (k / s) ** m


def appliedClass(computed, override):
    """(class, override ignored): the override raises the class of Figure 1, never lowers it."""
    order = 'ABC'
    if override not in ('A', 'B', 'C'):
        return computed, False
    if order.index(override) < order.index(computed):
        return computed, True
    return override, False


def fatigueCheck(s, cycles, curve, project_class):
    """Miner's sum of one element (eq. 71): damage D = N0/N, utilisation D gamma_fat."""
    gamma = cat.GAMMA_FAT[project_class]
    damage = cycles / cyclesToFailure(s, curve)
    util = damage * gamma
    source = '{}, {} 6.7.2 eq. (71), {} (class {})'.format(cat.SN_CURVES[curve][2], cat.EN, cat.SOURCE_TABLE15, project_class)
    return {'rule': 'b1_fatigue', 'value': damage, 'limit': 1.0 / gamma, 'utilisation': util,
            'verdict': 'fail' if util > 1.0 else 'pass', 'source': source, 'gamma_fat': gamma, 'damage': damage}


def trescaRange(da, dt):
    """Tresca range of an axial and a tangential stress range (plane stress, the radial stress zero)."""
    return max(abs(da), abs(dt), abs(da - dt))
