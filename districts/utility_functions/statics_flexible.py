#checks of flexible and plastic pipes and of their transitions to rigid pipes (change statics-plastic-flexible): pure
#functions on plain values, no QGIS, no DB; practice treats these systems as self-compensating and checks limits
import math

from . import statics_catalog as cat
from . import statics_checks as sc

PLASTIC_SYSTEMS = ('flexible_plastic', 'bare_plastic')
METAL_SYSTEM = 'flexible_metal'
#an extrapolated rating line can give astronomic times; capped, which only makes Miner's sum larger
MAX_YEARS = 1000.0
SOURCE_SERIES = 'pipe series ({})'


def isChecked(system_type):
    return system_type in PLASTIC_SYSTEMS or system_type == METAL_SYSTEM


# ---------------------------------------------------------------- temperature hours (P3)
def temperatureHours(samples):
    """{temperature class in degC (1 K): hours per year} from [(values, hours, weight)]: a simulated stretch of
    `hours` stands for `weight` hours of the year (annual run 8760, a period week the sum of its hours' weights), so
    each of its n samples counts weight / n hours."""
    out: dict = {}
    for values, hours, weight in samples:
        vals = [float(v) for v in values if v is not None]
        if not vals or hours <= 0:
            continue
        per = weight / len(vals)
        for v in vals:
            c = int(round(v))
            out[c] = out.get(c, 0.0) + per
    return out


# ---------------------------------------------------------------- permissible time from the ratings (P3)
def ratingLines(rows):
    """{temperature: [(years, pressure)] by years} of the series' rows (years, temperature, pressure)."""
    lines: dict = {}
    for years, t, p in rows:
        if years and p is not None and t is not None:
            lines.setdefault(float(t), []).append((float(years), float(p)))
    return {t: sorted(pts) for t, pts in lines.items()}


def _logYears(a, b, p):
    """log10(years) at pressure p on the straight line through two (years, pressure) points, None when flat."""
    (y0, p0), (y1, p1) = a, b
    if abs(p1 - p0) < 1e-12:
        return None
    return math.log10(y0) + (math.log10(y1) - math.log10(y0)) * (p - p0) / (p1 - p0)


def yearsOnLine(points, p):
    """(years, extrapolated) at pressure p on one rating temperature: log10(years) linear in the pressure between the
    table's years, extended beyond them (marked); a single point holds only up to its pressure."""
    if len(points) == 1:
        y, q = points[0]
        return (y, p < q) if p <= q + 1e-9 else (0.0, False)
    pressures = [q for _, q in points]
    if pressures[0] + 1e-9 >= p >= pressures[-1] - 1e-9:
        for a, b in zip(points, points[1:]):
            if b[1] - 1e-9 <= p <= a[1] + 1e-9:
                ly = _logYears(a, b, p)
                return (b[0] if ly is None else min(MAX_YEARS, 10 ** ly)), False
    #outside the table: the nearest pair that is not flat
    pairs = list(zip(points, points[1:]))
    if p < pressures[0]:
        pairs = pairs[::-1]
    for a, b in pairs:
        ly = _logYears(a, b, p)
        if ly is not None:
            return min(MAX_YEARS, 10 ** ly), True
    return (points[-1][0], True) if p <= pressures[-1] else (0.0, True)


def permissibleYears(rows, t, p):
    """(years, extrapolated) at temperature t and pressure p: linear in temperature between the rating temperatures
    (in log10 years), the lowest column below them, 0 above the highest."""
    lines = ratingLines(rows)
    if not lines:
        return None, False
    temps = sorted(lines)
    if t > temps[-1] + 1e-9:
        return 0.0, False
    if t <= temps[0]:
        return yearsOnLine(lines[temps[0]], p)
    #a rating column itself: the neighbour column must not mark it as extrapolated
    exact = [c for c in temps if abs(c - t) < 1e-9]
    if exact:
        return yearsOnLine(lines[exact[0]], p)
    for t0, t1 in zip(temps, temps[1:]):
        if t0 <= t <= t1:
            y0, e0 = yearsOnLine(lines[t0], p)
            y1, e1 = yearsOnLine(lines[t1], p)
            if y0 <= 0 or y1 <= 0:
                #a zero end: the time falls to 0 at the hotter column, linear in between
                return y0 + (y1 - y0) * (t - t0) / (t1 - t0), e0 or e1
            ly = math.log10(y0) + (math.log10(y1) - math.log10(y0)) * (t - t0) / (t1 - t0)
            return 10 ** ly, e0 or e1
    return 0.0, False


def minerPerYear(hours, rows, p, t_peak=None):
    """(Miner's sum per year D = sum h_i / (8760 t_i), extrapolated): t_i from the ratings at pressure p; a class above
    the peak limit has t = 0 (D infinite)."""
    damage, extrapolated = 0.0, False
    for t, h in hours.items():
        if h <= 0:
            continue
        if t_peak is not None and t > t_peak + 1e-9:
            return math.inf, extrapolated
        years, e = permissibleYears(rows, t, p)
        extrapolated = extrapolated or e
        if not years or years <= 0:
            return math.inf, extrapolated
        damage += h / (8760.0 * years)
    return damage, extrapolated


def lifetimeCheck(damage, service_life, extrapolated):
    """Check flex_lifetime: the lifetime 1/D against the service life, utilisation = service life * D."""
    #finite values only: they go into JSON and numeric columns; above the peak the lifetime is 0 and the utilisation 100
    if math.isinf(damage):
        life, u = 0.0, 100.0
    else:
        life = MAX_YEARS if damage <= 1.0 / MAX_YEARS else 1.0 / damage
        u = service_life * damage
    return {'rule': 'flex_lifetime', 'value': life, 'limit': service_life, 'source': cat.SOURCE_ISO13760 + '; ' + cat.SOURCE_RATINGS,
            'utilisation': u, 'verdict': 'pass' if u <= 1.0 + 1e-9 else 'fail', 'extrapolated': extrapolated, 'damage': damage}


# ---------------------------------------------------------------- limits (P2)
def limitCheck(rule, value, limit, source, lower=False):
    """A limit of the series or the pipe: a verdict when both value and limit exist, else none with the reason."""
    if value is None or limit is None:
        return {'rule': rule, 'value': value, 'limit': limit, 'source': source, 'utilisation': None, 'verdict': 'no data'}
    value, limit = float(value), float(limit)
    if lower:
        ok = value >= limit - 1e-9
        u = None
    else:
        ok = value <= limit + 1e-9
        u = sc.utilisation(value, limit)
    return {'rule': rule, 'value': value, 'limit': limit, 'source': source, 'utilisation': u, 'verdict': 'pass' if ok else 'fail'}


# ---------------------------------------------------------------- axial stress of flexible metal pipes (P4)
def runLengths(sections, free_nodes):
    """{section: length of its straight run}: sections {id: (node_a, node_b, length)} joined at nodes that do not end a
    run; a run with branches takes its total length (on the safe side)."""
    parent = {s: s for s in sections}

    def find(s):
        while parent[s] != s:
            parent[s] = parent[parent[s]]
            s = parent[s]
        return s

    at: dict = {}
    for s, (a, b, _length) in sections.items():
        for n in (a, b):
            if n not in free_nodes:
                at.setdefault(n, []).append(s)
    for members in at.values():
        for s in members[1:]:
            parent[find(s)] = find(members[0])
    total: dict = {}
    for s, (_a, _b, length) in sections.items():
        total[find(s)] = total.get(find(s), 0.0) + float(length or 0.0)
    return {s: total[find(s)] for s in sections}


def frictionStress(e_n7mm2, alpha, dt, friction_n_m, run_length_m, area_m2):
    """Axial stress in N/mm2 of a run that friction restrains from both ends: min(E alpha dT, f L/2 / A)."""
    restrained = e_n7mm2 * alpha * abs(dt)
    if area_m2 <= 0:
        return restrained
    return min(restrained, friction_n_m * run_length_m / 2.0 / area_m2 / 1e6)


# ---------------------------------------------------------------- transitions (P5)
def transitionMovement(axial_mm, lateral_mm, limit, source):
    """Check transition_movement: the larger movement of the rigid end; no verdict while the limit is not set or its
    source is 'to be confirmed'."""
    value = max(abs(axial_mm or 0.0), abs(lateral_mm or 0.0))
    confirmed = limit is not None and source and not source.startswith(sc.TO_CONFIRM)
    if not confirmed:
        return {'rule': 'transition_movement', 'value': value, 'limit': limit, 'source': source, 'utilisation': None,
                'verdict': 'not confirmed', 'axial_mm': axial_mm, 'lateral_mm': lateral_mm}
    out = limitCheck('transition_movement', value, limit, source)
    out.update({'axial_mm': axial_mm, 'lateral_mm': lateral_mm})
    return out


def rigidPieceLength(start, adjacency, is_tee, reach):
    """Length of rigid pipe from a transition to the nearest tee, None when no tee lies within `reach` metres:
    adjacency {node: [(node, length)]} of the rigid sections."""
    if is_tee(start):
        return 0.0
    best, seen, front = None, {start: 0.0}, [(0.0, start)]
    while front:
        front.sort()
        dist, n = front.pop(0)
        if dist > reach:
            break
        for other, length in adjacency.get(n, ()):
            d = dist + float(length or 0.0)
            if other in seen and seen[other] <= d:
                continue
            seen[other] = d
            if is_tee(other):
                best = d if best is None else min(best, d)
                continue
            front.append((d, other))
    return best if best is not None and best <= reach else None
