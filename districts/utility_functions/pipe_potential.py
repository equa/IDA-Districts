# coding=utf-8
"""Pipe potential (OpenSpec change pipe-potential, D1-D5): the unused capacity of the pipes and the load that can be
connected at the end of a line, from the simulated mass flows, temperatures and pressures of every time step.
numpy only, no Qt and no DB (inputs from pipe_potential_db).

Inputs of `calculate` (all arrays over the n time steps):
    graph    {lid: (start node, end node)}, nodes ('j', id), ('c', cid), ('ep', epid), ('v', x, y) as getNetworkGraph
    pipes    {(lid, seq): {'d' [m], 'k' [m], 'length' [m], 'p_max' [Pa] or None}}
    mdot     {(lid, seq): signed mass flow [kg/s], + from the start to the end node}
    temp     {(lid, seq): mean temperature [degC]}
    pressure {(lid, seq): (p at the start, p at the end) [Pa]} or None without p_lines
    plants   {epid: largest pressure difference [Pa] or None}
    limits   {'r_max' [Pa/m], 'v_max' [m/s], 'dp_min' [Pa]}
Levels per line: a margin of its own pipes, b1 path minimum, b2 customers' differential pressure with the plant
pressure as simulated, b3 the plant raising its pressure difference up to its limit and the pipes' ratings."""
import heapq
import math
from collections import defaultdict

import numpy as np

CP = 4190.0  # J/(kg K)
LEVELS = ('a', 'b1', 'b2', 'b3')
NO_FLOW_SHARE = 0.01  # share of a line's peak flow below which it has no direction at a step
BISECTION_STEPS = 24
# why a level stays empty although the outputs exist: b2/b3 lack the pressures of the line, b3 also a plant limit
EMPTY_REASONS = {'b1': 'no path to a plant', 'b2': 'outputs missing: p_lines', 'b3': 'no plant limit'}
DEFAULT_DT = {'heating': 15.0, 'cooling': 4.0}  # K, model_checks.DEFAULTS


# ---------------------------------------------------------------- hydraulics (D1)
def waterProperties(temp):
    """density [kg/m3] and dynamic viscosity [Pa s] of water, as hydraulic_balancing.waterProperties (arrays)"""
    temp = np.asarray(temp, dtype=float)
    rho = 1000.0 * (1 - (temp + 288.9414) / (508929.2 * (temp + 68.12963)) * (temp - 3.9863) ** 2)
    mu = 2.414e-5 * 10 ** (247.8 / (temp + 273.15 - 140.0))
    return rho, mu


def specificLoss(mdot, d, k, rho, mu):
    """friction pressure loss [Pa/m] (Darcy, Swamee-Jain, laminar 64/Re) for arrays of |mdot|"""
    mdot = np.abs(np.asarray(mdot, dtype=float))
    area = math.pi * d ** 2 / 4
    v = mdot / (rho * area)
    re = np.maximum(rho * v * d / mu, 1e-9)
    turbulent = 0.25 / np.log10(k / d / 3.7 + 5.74 / re ** 0.9) ** 2
    f = np.where(re < 2300, 64 / re, turbulent)
    return f / d * rho * v ** 2 / 2


def allowedFlow(d, k, temp, r_max, v_max):
    """(allowed mass flow [kg/s], True where the velocity limit is the smaller one) per step"""
    rho, mu = waterProperties(temp)
    area = math.pi * d ** 2 / 4
    m_v = rho * v_max * area
    lo, hi = np.zeros_like(m_v), np.array(m_v, dtype=float)
    for _ in range(60):
        short = specificLoss(hi, d, k, rho, mu) < r_max
        if not short.any():
            break
        hi = np.where(short, hi * 2, hi)
    for _ in range(50):
        mid = (lo + hi) / 2
        over = specificLoss(mid, d, k, rho, mu) > r_max
        hi, lo = np.where(over, mid, hi), np.where(over, lo, mid)
    m_r = (lo + hi) / 2
    return np.minimum(m_r, m_v), m_v <= m_r


# ---------------------------------------------------------------- units (D5)
def toKw(mdot, dt):
    return mdot * CP * dt / 1000.0


def defaultDeltaT(t_supply, t_return, cooling=False):
    """ΔT of a pair from its design temperatures, else 15 K heating / 4 K cooling"""
    if t_supply is not None and t_return is not None and abs(float(t_supply) - float(t_return)) > 0:
        return abs(float(t_supply) - float(t_return))
    return DEFAULT_DT['cooling' if cooling else 'heating']


# ---------------------------------------------------------------- paths (D2)
def directions(mdot, lids, seq, n):
    """{lid: sign array}: +1 start->end, -1, 0 below NO_FLOW_SHARE of the line's peak"""
    out = {}
    for lid in lids:
        m = mdot.get((lid, seq))
        if m is None:
            out[lid] = np.zeros(n, dtype=int)
            continue
        peak = float(np.max(np.abs(m))) if len(m) else 0.0
        out[lid] = np.where(np.abs(m) > NO_FLOW_SHARE * peak, np.sign(m), 0).astype(int) if peak > 0 else np.zeros(n, dtype=int)
    return out


def patterns(signs, lids, n):
    """{pattern: step indices} of the flow directions of all lines"""
    groups = defaultdict(list)
    matrix = np.array([signs[lid] for lid in lids]) if lids else np.zeros((0, n), dtype=int)
    for t in range(n):
        groups[tuple(matrix[:, t])].append(t)
    return {key: np.array(idx) for key, idx in groups.items()}


def plantPaths(graph, lengths):
    """{node: (distance, line to the next node toward the nearest plant, next node)} over the undirected graph"""
    adjacent = defaultdict(list)
    for lid, (a, b) in graph.items():
        adjacent[a].append((lid, b))
        adjacent[b].append((lid, a))
    best, heap = {}, []
    for node in adjacent:
        if node[0] == 'ep':
            best[node] = (0.0, None, None)
            heap.append((0.0, repr(node), node))
    heapq.heapify(heap)
    while heap:
        dist, _, node = heapq.heappop(heap)
        if dist > best[node][0]:
            continue
        for lid, other in adjacent[node]:
            nd = dist + lengths.get(lid, 0.0)
            if other not in best or nd < best[other][0]:
                best[other] = (nd, lid, node)
                heapq.heappush(heap, (nd, repr(other), other))
    return best


class Pattern:
    """the directed network of one flow pattern: inflow and outflow per node"""

    def __init__(self, graph, key, lids):
        self.down, self.up = {}, {}
        self.inflow, self.outflow = defaultdict(list), defaultdict(list)
        for lid, s in zip(lids, key):
            a, b = graph[lid]
            if s == 0:
                continue
            up, down = (a, b) if s > 0 else (b, a)
            self.up[lid], self.down[lid] = up, down
            self.inflow[down].append(lid)
            self.outflow[up].append(lid)

    def upstream(self, node):
        """(lines upstream of node, chain from node to the plant or None, plants reached)"""
        lines, chain, plants, seen, todo, single = [], [], set(), {node}, [node], True
        while todo:
            current = todo.pop()
            if current[0] == 'ep':
                plants.add(current[1])
                continue
            incoming = self.inflow.get(current, [])
            if len(incoming) > 1:
                single = False
            for lid in incoming:
                lines.append(lid)
                if single:
                    chain.append(lid)
                up = self.up[lid]
                if up not in seen:
                    seen.add(up)
                    todo.append(up)
        return lines, (chain if single and len(plants) == 1 else None), plants


def subtreeMinimum(pattern, slack, n):
    """{lid: (min slack, cid) over the customer nodes downstream of the line}, slack {node: (array, cid)}"""
    memo = {}

    def nodeMin(node):
        own = slack.get(node)
        best = (own[0].copy(), np.full(n, own[1] if own[1] is not None else -1)) if own else (np.full(n, np.inf), np.full(n, -1))
        return best

    order, stack, state = [], list(pattern.down), {}
    while stack:
        lid = stack.pop()
        if state.get(lid) == 2:
            continue
        if state.get(lid) == 1:
            state[lid] = 2
            order.append(lid)
            continue
        state[lid] = 1
        stack.append(lid)
        for child in pattern.outflow.get(pattern.down[lid], []):
            if state.get(child) is None:
                stack.append(child)
    for lid in order:
        value, cid = nodeMin(pattern.down[lid])
        for child in pattern.outflow.get(pattern.down[lid], []):
            if child in memo:
                cv, cc = memo[child]
                better = cv < value
                value, cid = np.where(better, cv, value), np.where(better, cc, cid)
        memo[lid] = (value, cid)
    return memo


# ---------------------------------------------------------------- calculation (D1-D4)
def calculate(graph, pipes, mdot, temp, pressure, plants, limits, pair, progress=None, cancelled=None):
    """{lid: {level: row}} with row = {'mdot', 'step', 'criterion', 'binding_lid', 'binding_seq', 'binding_cid',
    'binding_epid', 'utilisation', 'approximate', 'reason'} and {lid: mean simulated ΔT}; None when cancelled"""
    s, r = pair
    lids = sorted(lid for lid in graph if (lid, s) in pipes and (lid, s) in mdot)
    if not lids:
        return {}, {}
    n = len(mdot[(lids[0], s)])
    r_max, v_max, dp_min = limits['r_max'], limits['v_max'], limits['dp_min']
    lengths = {lid: pipes[(lid, s)]['length'] for lid in lids}

    # level a: margin of every pipe of the pair
    margin, crit_v, allowed, props, base = {}, {}, {}, {}, {}
    for key, pipe in pipes.items():
        if key[1] not in pair or key not in mdot or key[0] not in graph or not pipe.get('d'):
            continue
        t = temp.get(key, np.full(n, 60.0))
        allowed[key], crit_v[key] = allowedFlow(pipe['d'], pipe['k'] or 0.0, t, r_max, v_max)
        margin[key] = allowed[key] - np.abs(mdot[key])
        props[key] = waterProperties(t)
        base[key] = specificLoss(mdot[key], pipe['d'], pipe['k'] or 0.0, *props[key])

    signs = directions(mdot, lids, s, n)
    groups = patterns(signs, lids, n)
    fallback = plantPaths({lid: graph[lid] for lid in lids}, lengths)

    have_p = pressure is not None and any((lid, s) in pressure and (lid, r) in pressure for lid in lids)
    limit_plants = bool(plants) and all(v is not None for v in plants.values())

    def nodePressureDiff(lid, node):
        """p_s - p_r at the end of the line that is the node (geodetic part cancels)"""
        end = 0 if graph[lid][0] == node else 1
        return pressure[(lid, s)][end] - pressure[(lid, r)][end]

    # customers' and plants' differential pressure from the line ends at their node, active customers only
    cust_dp, plant_ends = {}, defaultdict(list)
    if have_p:
        for lid in lids:
            if (lid, s) not in pressure or (lid, r) not in pressure:
                continue
            for node in graph[lid]:
                if node[0] == 'c':
                    m = np.abs(mdot[(lid, s)])
                    active = m > NO_FLOW_SHARE * max(float(np.max(m)), 1e-12)
                    cust_dp[node] = np.where(active, nodePressureDiff(lid, node) - dp_min, np.inf)
                elif node[0] == 'ep':
                    plant_ends[node[1]].append(nodePressureDiff(lid, node))
    plant_dp = {epid: np.max(np.array(v), axis=0) for epid, v in plant_ends.items()}
    # b3: every supply pressure rises with the plant's raise, the smallest rating margin per step
    rating, rating_lid = np.full(n, np.inf), np.full(n, -1)
    if have_p:
        for lid in lids:
            p_max = pipes[(lid, s)].get('p_max')
            if p_max and (lid, s) in pressure:
                m = p_max - np.maximum(*pressure[(lid, s)])
                better = m < rating
                rating, rating_lid = np.where(better, m, rating), np.where(better, lid, rating_lid)

    per_step = {lid: {lv: {'value': np.full(n, np.nan), 'crit': np.full(n, '', dtype=object), 'b_lid': np.full(n, -1),
                           'b_seq': np.full(n, -1), 'b_cid': np.full(n, -1), 'b_epid': np.full(n, -1)} for lv in ('b1', 'b2', 'b3')}
                for lid in lids}
    approx = {lid: np.zeros(n, dtype=bool) for lid in lids}
    total_work = max(1, len(groups) * len(lids))
    done = 0

    for key, idx in groups.items():
        pattern = Pattern(graph, key, lids)
        slack = {node: (arr[idx], node[1]) for node, arr in cust_dp.items()}
        sub = subtreeMinimum(pattern, slack, len(idx)) if have_p else {}
        for lid in lids:
            done += 1
            if cancelled and done % 50 == 0 and cancelled():
                return None
            if progress and done % 50 == 0:
                progress(done / total_work)
            if lid in pattern.down:
                node = pattern.down[lid]
                lines, chain, reached = pattern.upstream(node)
                approximate = chain is None
            else:
                # no direction at these steps: the path over the graph to the nearest plant (D2)
                a, b = graph[lid]
                up = a if fallback.get(a, (math.inf,))[0] <= fallback.get(b, (math.inf,))[0] else b
                node = b if up == a else a
                chain, current, reached = [lid], up, set()
                while current in fallback and fallback[current][1] is not None:
                    chain.append(fallback[current][1])
                    current = fallback[current][2]
                if current[0] == 'ep':
                    reached.add(current[1])
                lines, approximate = list(chain), True
            if not reached:
                approximate = True
            approx[lid][idx] = approximate
            seqs = [(j, q) for j in lines for q in pair if (j, q) in margin]
            if not seqs:
                continue
            # b1: smallest margin on the path
            stack = np.array([margin[jq][idx] for jq in seqs])
            k = np.argmin(stack, axis=0)
            cols = np.arange(len(idx))
            rec = per_step[lid]['b1']
            rec['value'][idx] = stack[k, cols]
            rec['b_lid'][idx] = np.array([seqs[i][0] for i in k])
            rec['b_seq'][idx] = np.array([seqs[i][1] for i in k])
            rec['crit'][idx] = np.where(np.array([crit_v[jq][idx] for jq in seqs])[k, cols], 'v_max', 'R_max')
            if not have_p or (lid, s) not in pressure or (lid, r) not in pressure:
                continue
            ordered = chain[::-1] if chain is not None else None  # from the plant to the node

            def added(delta, members):
                """added friction loss [Pa] per line of members (supply + return) for Δṁ per step"""
                out = {}
                for j in members:
                    total = np.zeros(len(idx))
                    for q in pair:
                        if (j, q) not in props:
                            continue
                        pipe = pipes[(j, q)]
                        rho, mu = props[(j, q)][0][idx], props[(j, q)][1][idx]
                        m = np.abs(mdot[(j, q)][idx])
                        total += (specificLoss(m + delta, pipe['d'], pipe['k'] or 0.0, rho, mu) - base[(j, q)][idx]) * pipe['length']
                    out[j] = total
                return out

            own = nodePressureDiff(lid, node)[idx] - dp_min
            upper = 4 * np.max(np.array([allowed[jq][idx] for jq in seqs]), axis=0)

            def b2Slack(delta):
                """(smallest remaining slack, binding cid or -1 for the node itself) per step"""
                loss = added(delta, lines)
                total = sum(loss.values(), np.zeros(len(idx)))
                worst, who = own - total, np.full(len(idx), -1)
                if ordered is not None:
                    cum = np.zeros(len(idx))
                    for j in ordered:
                        cum = cum + loss[j]
                        if j in sub:
                            value = sub[j][0] - cum
                            better = value < worst
                            worst, who = np.where(better, value, worst), np.where(better, sub[j][1], who)
                else:
                    for j in lines:
                        if j in sub:
                            value = sub[j][0] - total
                            better = value < worst
                            worst, who = np.where(better, value, worst), np.where(better, sub[j][1], who)
                return worst, who, total

            value, who = bisect(lambda dl: b2Slack(dl)[:2], upper)
            rec = per_step[lid]['b2']
            rec['value'][idx], rec['b_cid'][idx], rec['crit'][idx] = value, who, 'dp_min'
            rec['b_lid'][idx] = np.where(who < 0, lid, -1)
            if not limit_plants or not reached or any(plants.get(e) is None for e in reached):
                continue

            def b3Slack(delta):
                total = sum(added(delta, lines).values(), np.zeros(len(idx)))
                raise_ = total + np.maximum(0.0, -own)
                worst, who, kind = rating[idx] - raise_, rating_lid[idx], np.full(len(idx), 1)
                for epid in reached:
                    if epid in plant_dp:
                        value = plants[epid] - plant_dp[epid][idx] - raise_
                        better = value < worst
                        worst, who, kind = np.where(better, value, worst), np.where(better, epid, who), np.where(better, 2, kind)
                return worst, who * 10 + kind

            value, code = bisect(b3Slack, upper)
            rec = per_step[lid]['b3']
            rec['value'][idx] = value
            plant = code % 10 == 2
            rec['crit'][idx] = np.where(plant, 'dp_plant', 'p_max')
            rec['b_epid'][idx] = np.where(plant, code // 10, -1)
            rec['b_lid'][idx] = np.where(plant, -1, code // 10)
            rec['b_seq'][idx] = np.where(plant, -1, s)

    result, dt_sim = {}, {}
    for lid in lids:
        levels = {}
        keys = [key for key in ((lid, s), (lid, r)) if key in margin]
        if keys:
            stack = np.array([margin[key] for key in keys])
            k = np.argmin(stack, axis=0)
            values = stack[k, np.arange(n)]
            t = int(np.nanargmin(values))
            key = keys[k[t]]
            peak = int(np.argmax(np.abs(mdot[key])))
            levels['a'] = row(values[t], t, 'v_max' if crit_v[key][t] else 'R_max', binding_lid=lid, binding_seq=key[1],
                              utilisation=float(abs(mdot[key][peak]) / allowed[key][peak]) if allowed[key][peak] > 0 else None)
        for level in ('b1', 'b2', 'b3'):
            data = per_step[lid][level]
            if level in ('b2', 'b3') and not have_p:
                levels[level] = row(None, None, None, reason='outputs missing: p_lines')
                continue
            if level == 'b3' and not limit_plants:
                levels[level] = row(None, None, None, reason='no plant limit')
                continue
            if np.all(np.isnan(data['value'])):
                levels[level] = row(None, None, None, reason=EMPTY_REASONS[level])
                continue
            t = int(np.nanargmin(data['value']))
            levels[level] = row(float(data['value'][t]), t, data['crit'][t] or None, binding_lid=optional(data['b_lid'][t]),
                                binding_seq=optional(data['b_seq'][t]), binding_cid=optional(data['b_cid'][t]),
                                binding_epid=optional(data['b_epid'][t]), approximate=bool(approx[lid][t]))
        result[lid] = levels
        if (lid, r) in temp and (lid, s) in temp:
            m = np.abs(mdot[(lid, s)])
            flowing = m > NO_FLOW_SHARE * max(float(np.max(m)), 1e-12)
            dt_sim[lid] = float(np.mean(np.abs(temp[(lid, s)][flowing] - temp[(lid, r)][flowing]))) if flowing.any() else None
    return result, dt_sim


def bisect(slack, upper):
    """largest Δṁ in [0, upper] per step with slack(Δṁ)[0] >= 0, and the binding id at the limit; 0 when already
    violated, upper when never violated (slack monotone decreasing in Δṁ)"""
    zero, who0 = slack(np.zeros_like(upper))
    lo, hi = np.zeros_like(upper), np.array(upper, dtype=float)
    top, who_top = slack(hi)
    who = np.where(zero < 0, who0, who_top)
    for _ in range(BISECTION_STEPS):
        mid = (lo + hi) / 2
        value, who_mid = slack(mid)
        ok = value >= 0
        lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
        who = np.where(ok, who, who_mid)
    result = np.where(zero < 0, 0.0, np.where(top >= 0, upper, lo))
    return result, np.where(zero < 0, who0, np.where(top >= 0, who_top, who))


def optional(value):
    value = int(value)
    return None if value < 0 else value


def row(mdot, step, criterion, binding_lid=None, binding_seq=None, binding_cid=None, binding_epid=None, utilisation=None,
        approximate=False, reason=None):
    return {'mdot': mdot, 'step': step, 'criterion': criterion, 'binding_lid': binding_lid, 'binding_seq': binding_seq,
            'binding_cid': binding_cid, 'binding_epid': binding_epid, 'utilisation': utilisation, 'approximate': approximate,
            'reason': reason}
