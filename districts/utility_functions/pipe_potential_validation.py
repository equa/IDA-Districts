# coding=utf-8
"""Validation of the pipe potential (OpenSpec change pipe-potential, D10), pure functions: the weeks a validation
simulates, the utilisation of every limit from a run's results, and the comparison of the forecast with the
simulation. numpy only, no Qt and no DB."""
import datetime

import numpy as np

from .pipe_potential import NO_FLOW_SHARE, specificLoss, waterProperties

YEAR_DAYS = 365
# a utilisation above 1 by less than this counts as reaching the limit, not as another binding limit
TOLERANCE = 0.02


# ---------------------------------------------------------------- periods (T7)
def dayOfYear(moment):
    return (moment - datetime.datetime(moment.year, 1, 1)).days


def covers(start_day, days, day):
    return start_day <= day < start_day + days


def validationWeeks(base_periods, representative, t_star, days=7):
    """(start days, sample): the base run's weeks for a period run (t* lies in one of them); after an annual run the
    representative weeks plus the week of t* when none of them contains it, marked as a sample.
    base_periods: periods.json of the base version or None; representative: start days chosen from the climate."""
    if base_periods and not base_periods.get('annual') and base_periods.get('weeks'):
        return [int(w['start_day']) for w in base_periods['weeks']], False
    starts = [int(s) for s in representative]
    day = dayOfYear(t_star)
    if not any(covers(s, days, day) for s in starts):
        # t* in the middle of its week, the week within the year
        starts.append(int(min(max(0, day - days // 2), YEAR_DAYS - days)))
    return sorted(starts), True


# ---------------------------------------------------------------- utilisation of a run
def utilisations(graph, pipes, mdot, temp, pressure, plants, limits, pair):
    """{criterion: {element: array over the steps}} of a run: R/R_max and v/v_max per pipe (lid, seq), Δp_min/Δp per
    customer with flow (cid), Δp/Δp_max per plant (epid), p/p_max per supply pipe (lid, seq)"""
    s, r = pair
    out = {'R_max': {}, 'v_max': {}, 'dp_min': {}, 'dp_plant': {}, 'p_max': {}}
    for key, pipe in pipes.items():
        if key[1] not in pair or key not in mdot or not pipe.get('d'):
            continue
        rho, mu = waterProperties(temp.get(key, np.full(len(mdot[key]), 60.0)))
        area = np.pi * pipe['d'] ** 2 / 4
        out['R_max'][key] = specificLoss(mdot[key], pipe['d'], pipe['k'] or 0.0, rho, mu) / limits['r_max']
        out['v_max'][key] = np.abs(mdot[key]) / (rho * area) / limits['v_max']
    if not pressure:
        return out
    for lid, (a, b) in graph.items():
        if (lid, s) not in pressure or (lid, r) not in pressure:
            continue
        for end, node in enumerate((a, b)):
            dp = pressure[(lid, s)][end] - pressure[(lid, r)][end]
            if node[0] == 'c':
                m = np.abs(mdot.get((lid, s), np.zeros(len(dp))))
                active = m > NO_FLOW_SHARE * max(float(np.max(m)), 1e-12)
                out['dp_min'][node[1]] = np.where(active & (dp > 0), limits['dp_min'] / np.maximum(dp, 1e-9), np.where(active, np.inf, 0.0))
            elif node[0] == 'ep' and plants.get(node[1]):
                previous = out['dp_plant'].get(node[1])
                value = dp / plants[node[1]]
                out['dp_plant'][node[1]] = value if previous is None else np.maximum(previous, value)
        p_max = pipes.get((lid, s), {}).get('p_max')
        if p_max:
            out['p_max'][(lid, s)] = np.maximum(*pressure[(lid, s)]) / p_max
    return out


def maxima(series, times):
    """{criterion: (largest utilisation, time, element)} over all elements and steps"""
    out = {}
    for criterion, elements in series.items():
        best = None
        for element, values in elements.items():
            values = np.asarray(values, dtype=float)
            if not len(values):
                continue
            k = int(np.argmax(values))
            if best is None or values[k] > best[0]:
                best = (float(values[k]), times[k], element)
        if best is not None:
            out[criterion] = best
    return out


def nearestStep(times, moment):
    return int(np.argmin([abs((t - moment).total_seconds()) for t in times])) if times else None


# ---------------------------------------------------------------- comparison (D10)
def comparison(forecast, series, times, binding_element, sample, versions):
    """forecast {'mdot', 'criterion', 'time'}; series of utilisations(); binding_element the element of the binding
    criterion in the validation run (the sink customer for the node itself). The error is 100·(utilisation at t* − 1)."""
    k = nearestStep(times, forecast['time'])
    values = series.get(forecast['criterion'], {}).get(binding_element)
    at_t_star = float(values[k]) if values is not None and k is not None else None
    peaks = maxima(series, times)
    others = []
    for criterion, (value, moment, element) in sorted(peaks.items()):
        if value > 1 + TOLERANCE and not (criterion == forecast['criterion'] and element == binding_element and moment == times[k]):
            others.append({'criterion': criterion, 'utilisation': value, 'time': str(moment), 'element': str(element)})
    return {'status': 'ok', 'forecast_kg_s': forecast['mdot'], 'criterion': forecast['criterion'], 'time': str(forecast['time']),
            'utilisation': at_t_star, 'error_pct': 100 * (at_t_star - 1) if at_t_star is not None else None,
            'other_binding': others, 'maxima': {c: {'utilisation': v, 'time': str(t), 'element': str(e)} for c, (v, t, e) in peaks.items()},
            'sample': bool(sample), 'versions': list(versions)}


def failedComparison(forecast, message, versions):
    return {'status': 'failed', 'forecast_kg_s': forecast.get('mdot'), 'criterion': forecast.get('criterion'),
            'time': str(forecast.get('time')), 'message': message, 'versions': list(versions)}
