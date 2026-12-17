#FE solver of the pipe statics of rigid steel pipes (change statics-steel-solver): 3D beam elements on non-linear
#soil springs, twin cross-sections, bends with flexibility and stress intensification (EN 13480-3 formulas),
#load steps with sticking/sliding friction. numpy and scipy only; no QGIS, no DB.
import math
from typing import Any

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import splu

GAMMA_WATER = 10000.0     # N/m3, buoyancy below the groundwater
RHO_WATER = 1000.0
G = 9.81
STEP_NAMES = ('heat_up', 'cooling', 'reheat')


# ---------------------------------------------------------------- cross-section and soil
def carrierProps(c):
    """Area, second moment, inner area and hoop stress factor of one carrier pipe {E, alpha, nu, d_o, wall}."""
    ro, ri = c['d_o'] / 2.0, c['d_o'] / 2.0 - c['wall']
    return {'A': math.pi * (ro ** 2 - ri ** 2), 'I': math.pi / 4.0 * (ro ** 4 - ri ** 4), 'Ai': math.pi * ri ** 2,
            'ro': ro, 'ri': ri}


def hoopStress(p, c):
    """p d_o / (2 t), Pa (EN 13941-1 eq. 78, weld factor 1)."""
    return p * c['d_o'] / (2.0 * c['wall'])


def pressureStrain(p, c):
    """Axial strain of a closed pipe under internal pressure; the wall then carries sigma_hoop / 2 axially."""
    return hoopStress(p, c) / c['E'] * (0.5 - c.get('nu', 0.3))


def section(carriers):
    """Section of a single pipe or a twin about its elastic centroid. carriers: [{E, alpha, nu, d_o, wall, y, z,
    rho}], y/z: offset of the carrier from the casing axis in the local horizontal/vertical direction."""
    props = [carrierProps(c) for c in carriers]
    EA = sum(c['E'] * p['A'] for c, p in zip(carriers, props))
    yc = sum(c['E'] * p['A'] * c.get('y', 0.0) for c, p in zip(carriers, props)) / EA
    zc = sum(c['E'] * p['A'] * c.get('z', 0.0) for c, p in zip(carriers, props)) / EA
    offs = [(c.get('y', 0.0) - yc, c.get('z', 0.0) - zc) for c in carriers]
    EIy = sum(c['E'] * (p['I'] + p['A'] * o[1] ** 2) for c, p, o in zip(carriers, props, offs))
    EIz = sum(c['E'] * (p['I'] + p['A'] * o[0] ** 2) for c, p, o in zip(carriers, props, offs))
    GJ = sum(c['E'] / (2 * (1 + c.get('nu', 0.3))) * 2 * p['I'] for c, p in zip(carriers, props))
    return {'carriers': carriers, 'props': props, 'offsets': offs, 'EA': EA, 'EIy': EIy, 'EIz': EIz, 'GJ': GJ}


def pipeWeight(carriers, casing_d):
    """Weight per metre (N/m) of steel, water, foam and casing; the casing wall is estimated as max(3 mm, 1.1 % Da)
    and the foam at 60 kg/m3 because the model carries no layer masses (reproduces PHB 12/4 with mu 0.40)."""
    e = max(0.003, 0.011 * casing_d)
    w = 0.0
    steel_outer = 0.0
    for c in carriers:
        p = carrierProps(c)
        w += p['A'] * c.get('rho', 7850.0) + p['Ai'] * RHO_WATER
        steel_outer += math.pi * p['ro'] ** 2
    w += math.pi / 4 * (casing_d ** 2 - (casing_d - 2 * e) ** 2) * 950.0
    w += max(0.0, math.pi / 4 * (casing_d - 2 * e) ** 2 - steel_outer) * 60.0
    return w * G


def soil(cover, casing_d, weight, mu, gamma_kn, phi_deg, groundwater=None, axial_slip=0.001, dense=True,
         d_o=None, e_pur=6.5e6):
    """Soil springs per metre after EN 13941-1:2019+A1:2021: axial friction eq. (8), lateral ultimate resistance
    p_u = sigma_v K_q (eq. 16, Figure 10) and v_u (Table 12), PUR spring (6.5.5, eq. 19), upward resistance
    Q = Gw + G + 2 S_F (eq. 40-42)."""
    gamma = gamma_kn * 1000.0
    z = cover + casing_d / 2.0
    phi = math.radians(phi_deg)
    if groundwater is not None and groundwater < z:
        sigma_v = gamma * max(groundwater, 0.0) + (gamma - GAMMA_WATER) * (z - max(groundwater, 0.0))
    else:
        sigma_v = gamma * z
    k0 = 1 - math.sin(phi)
    #eq. (8): the weight of the soil the pipe displaces is subtracted
    f_ax = max(0.0, mu * ((1 + k0) / 2.0 * sigma_v * math.pi * casing_d + weight - gamma * math.pi * (casing_d / 2.0) ** 2))
    from . import statics_catalog as cat
    p_lat = sigma_v * cat.soilPressureCoefficient(phi_deg, z / casing_d) * casing_d
    v_u = cat.ultimateLateralDisplacement(z, casing_d, dense)
    g_w = (z * casing_d - math.pi / 2.0 * (casing_d / 2.0) ** 2) * gamma
    s_f = 0.5 * gamma * z ** 2 * k0 * math.tan(phi)
    t_pur = max(1e-3, (casing_d - (d_o or 0.0)) / 2.0) if d_o else None
    k_pur = e_pur / t_pur * d_o if d_o else None
    return {'f_ax': f_ax, 'k_ax': f_ax / axial_slip, 'p_lat': p_lat, 'v_u': v_u, 'k_pur': k_pur,
            #bilinear stiffness at 70 % of p_u (6.5.4.1) for the vertical spring
            'k_v': 0.7 * p_lat / (0.2593 * v_u), 'p_up': g_w + weight + 2.0 * s_f, 'sigma_v': sigma_v, 'z': z}


def soilDisplacement(f, p_u, v_u):
    """Displacement at which the soil carries f of p_u by eq. (14), inverted."""
    r = min(f / p_u, 0.9999) if p_u > 0 else 0.0
    return v_u * 0.15 * r / (1.0 - 0.85 * r)


def lateralCurve(p_lat, v_u, casing_d, pad=0.0, pad_strain=None, k_pur=None, samples=16):
    """Force-displacement points (per metre, symmetric): soil by eq. (14), the PUR foam and an expansion pad of
    thickness pad (m) in series (eq. 22); the last point is p_u, constant beyond."""
    if p_lat <= 0 or v_u <= 0:
        return [(0.0, 0.0), (1.0, 0.0)]
    pts = [(0.0, 0.0)]
    for n in range(1, samples + 1):
        r = (n / samples) ** 2                       # denser near zero, where the curve is steep
        f = p_lat * min(r, 0.999)
        v = soilDisplacement(f, p_lat, v_u)
        if k_pur:
            v += f / k_pur
        if pad > 0 and pad_strain is not None:
            v += pad * pad_strain(f / casing_d / 1e6)
        pts.append((v, f))
    v_end = max(pts[-1][0], v_u) + 1e-9
    pts.append((v_end, p_lat))
    return pts


# ---------------------------------------------------------------- stress intensification and flexibility
#stress concentration factors of an element (EN 13941-1 Annex C): axial force a1, bending a2, ovalisation of the
#tangential stress a5 (resulting stresses), pressure ap
STRAIGHT = {'a1': 1.0, 'a2': 1.0, 'a5': 0.0, 'ap': 1.0}


def bendFactors(d_o, wall, radius, angle_rad=math.pi / 2.0):
    """(flexibility k_b, factors) of a bend, EN 13941-1 C.2.1 and Table C.1: k_b = c d_m^2/(4 t R) with c 1.24 at
    R <= 1.5 d_o, 1.65 at R >= 2.5 d_o, reduced linearly below 90 deg; i_a2 = 0.9 (d_m^2/(4 t R))^(2/3),
    i_a5 = 1.8 (...)^(2/3), i_ap = (R - 0.25 d_i)/(R - 0.5 d_m). Pressure stiffening (C.4) not used: safe side."""
    dm, di = d_o - wall, d_o - 2.0 * wall
    lam = dm ** 2 / (4.0 * wall * radius)
    ratio = radius / d_o
    c = 1.24 if ratio <= 1.5 else 1.65 if ratio >= 2.5 else 1.24 + (ratio - 1.5) * 0.41
    kb = max(1.0, c * lam)
    kb = 1.0 + (kb - 1.0) * min(1.0, angle_rad / (math.pi / 2.0))
    i2 = max(1.0, 0.9 * lam ** (2.0 / 3.0))
    iap = (radius - 0.25 * di) / (radius - 0.5 * dm) if radius > 0.5 * dm else 1.0
    return kb, {'a1': 1.0, 'a2': i2, 'a5': 1.8 * lam ** (2.0 / 3.0), 'ap': iap}


def kinkFactors(d_o, wall, angle_deg):
    """Small angular deviation, EN 13941-1 C.3.4 (C.20): i_a1 = i_a2 = 1 + 1.65 sqrt(d_o/t) tan(theta), theta half the
    deviation; never below 1."""
    k = max(1.0, 1.0 + 1.65 * math.sqrt(d_o / wall) * math.tan(math.radians(angle_deg) / 2.0))
    return {'a1': k, 'a2': k, 'a5': 0.0, 'ap': 1.0}


#multipliers of k2 (run, axial force), k1 (run, bending) and k (branch) by T-piece type, EN 13941-1 Table C.4
TEE_TYPE_FACTORS = {'welded': (1.2, 1.0, 1.0), 'forged': (0.7, 0.6, 0.4), 'drawn_collar': (0.8, 0.7, 0.7)}


def teeFactors(run_d_o, run_t, branch_d_o, branch_t, tee_type='welded', tee_wall=None):
    """(run, branch) factors of a T-piece in point B, EN 13941-1 Table C.4 with (C.17); tee_type 'welded' (directly
    welded), 'forged' or 'drawn_collar'. tee_wall (m): wall thickness of the T-piece where it is thicker than the
    pipes (6.8 c); k1, k2 and k are then formed with it, and since the factors multiply the nominal stress of the
    connected pipe, they are reduced by pipe wall / tee wall (stress of the thicker section), never below 1.
    ap_fat = 0: no pressure term in point B, where the fatigue stresses are referred to (C.3.3.1); ap = 1 keeps the
    hoop stress of the pipe for the other limit states."""
    f2, f1, fk = TEE_TYPE_FACTORS.get(tee_type or 'welded', TEE_TYPE_FACTORS['welded'])
    tr = max(run_t, tee_wall or 0.0)
    tb = max(branch_t, tee_wall or 0.0)
    drm, dbm = run_d_o - tr, branch_d_o - tb
    k1 = 0.523 * (1.0 / drm) ** (1.0 / 3.0) * (1.0 / tr) ** (2.0 / 3.0) * dbm + 2.5 * max(0.0, 1.0 - dbm / drm) ** 1.5
    k2 = (0.65 * (1.0 / drm) ** (5.0 / 6.0) * (1.0 / tr) ** (2.0 / 3.0) * dbm ** 1.5
          + 2.5 * max(0.0, 1.0 - dbm * tb / (drm * tr)) ** 1.8)
    k = 0.567 * (drm / tr) ** (2.0 / 3.0)
    rr, rb = run_t / tr, branch_t / tb
    run = {'a1': max(1.0, f2 * k2 * rr), 'a2': max(1.0, f1 * k1 * rr), 'a5': 0.0, 'ap': 1.0, 'ap_fat': 0.0}
    branch = {'a1': max(1.0, fk * k * rb), 'a2': max(1.0, fk * k * rb), 'a5': 0.0, 'ap': 1.0, 'ap_fat': 0.0}
    return run, branch


def alphaAt(carrier, t_c):
    """Thermal expansion of a carrier: EN 13941-1 eq. (3) for steels flagged 'alpha_t', else its constant value."""
    if carrier.get('alpha_t'):
        return (11.4 + t_c / 129.0) * 1e-6
    return carrier['alpha']


# ---------------------------------------------------------------- mesh
def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def localFrame(direction):
    """Rows x (axis), y (horizontal), z (vertical-ish) of the element frame."""
    x = _unit(np.asarray(direction, float))
    ref = np.array([0.0, 0.0, 1.0]) if abs(x[2]) < 0.99 else np.array([1.0, 0.0, 0.0])
    y = _unit(np.cross(ref, x))
    z = np.cross(x, y)
    return np.vstack([x, y, z])


def localFrames(directions):
    """localFrame of many directions at once: (m, 3, 3)."""
    d = np.asarray(directions, float)
    n = np.linalg.norm(d, axis=1)[:, None]
    x = d / np.where(n > 0, n, 1.0)
    ref = np.where((np.abs(x[:, 2]) < 0.99)[:, None], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0])
    y = np.cross(ref, x)
    ny = np.linalg.norm(y, axis=1)[:, None]
    y = y / np.where(ny > 0, ny, 1.0)
    return np.stack([x, y, np.cross(x, y)], axis=1)


REFINE_DISTANCE = 3.0   # m
REFINE_FACTOR = 4


def gradedStations(length, element_length, fine_start, fine_end):
    """Positions 0..length of the element nodes: element_length / REFINE_FACTOR within REFINE_DISTANCE of a fine
    end, element_length elsewhere."""
    fine = element_length / REFINE_FACTOR
    a = min(REFINE_DISTANCE, length / 2) if fine_start else 0.0
    b = length - (min(REFINE_DISTANCE, length / 2) if fine_end else 0.0)
    out = [0.0]

    def fill(x0, x1, h):
        n = max(1, int(math.ceil((x1 - x0) / h - 1e-9)))
        out.extend(x0 + (x1 - x0) * k / n for k in range(1, n + 1))
    if a > 0:
        fill(0.0, a, fine)
    if b > a + 1e-9:
        fill(a, b, element_length)
    if length > b + 1e-9:
        fill(b, length, fine)
    return out


class Mesh:
    """Nodes and elements built from route points and straight members.
    points: {pid: {'xyz', 'fixed', 'bend': {'class', 'radius', 'angle'} | None, 'tee', 'tee_type', 'tee_wall' (m),
             'link': {'k_axial'} | None}}
    members: [{'id', 'from', 'to', 'section' (from section()), 'casing_d', 'soil' (from soil()), 'pad',
               'temps': [[T per carrier] per state], 'pressure': [p per state], 't0': [T per carrier]}]"""

    def __init__(self, points, members, element_length=1.0, arc_segments_per_90=8):
        self.points, self.members = points, members
        #lists while building, numpy arrays afterwards
        self.xyz: Any = []
        self.el_nodes: Any = []
        self.node_of_point, self.node_point = {}, []
        self.el_member, self.el_k, self.el_i, self.el_kind = [], [], [], []
        self.el_fac = []          # Annex C factors per element (a1, a2, a5, ap)
        self.links = []
        self.notes = []
        self._build(element_length, arc_segments_per_90)

    def _node(self, xyz, point=None):
        if point is not None and point in self.node_of_point:
            return self.node_of_point[point]
        self.xyz.append(np.asarray(xyz, float))
        self.node_point.append(point)
        n = len(self.xyz) - 1
        if point is not None:
            self.node_of_point[point] = n
        return n

    def _build(self, element_length, arc_n90):
        incident = {}
        for mi, m in enumerate(self.members):
            incident.setdefault(m['from'], []).append(mi)
            incident.setdefault(m['to'], []).append(mi)
        #trim the members at prefabricated bends and remember the arcs
        trim = {}   # (member index, point) -> trimmed end coordinate
        arcs = []
        for pid, p in self.points.items():
            bend = p.get('bend') or {}
            mems = incident.get(pid, [])
            if bend.get('class') != 'bend' or len(mems) != 2:
                continue
            c = np.asarray(p['xyz'], float)
            ends = []
            for mi in mems:
                m = self.members[mi]
                other = m['to'] if m['from'] == pid else m['from']
                ends.append(np.asarray(self.points[other]['xyz'], float))
            d1, d2 = _unit(c - ends[0]), _unit(ends[1] - c)
            theta = math.acos(max(-1.0, min(1.0, float(np.dot(d1, d2)))))
            if theta < 1e-4:
                continue
            radius = float(bend.get('radius') or 0)
            if radius <= 0:
                continue
            l1, l2 = np.linalg.norm(c - ends[0]), np.linalg.norm(ends[1] - c)
            t = radius * math.tan(theta / 2)
            t_max = 0.45 * float(min(l1, l2))
            if t > t_max:
                self.notes.append(('bend_radius_reduced', pid, radius, t_max / math.tan(theta / 2)))
                radius, t = t_max / math.tan(theta / 2), t_max
            a, b = c - d1 * t, c + d2 * t
            trim[(mems[0], pid)], trim[(mems[1], pid)] = a, b
            n_seg = max(2, int(math.ceil(theta / (math.pi / 2) * arc_n90)))
            arcs.append((pid, mems, a, b, d1, d2, theta, radius, n_seg))
        #straight members, finer within REFINE_DISTANCE of bends, tees and points (the bending length of the soil
        #reaction near a bend is about one metre)
        def special(pid, mi):
            p = self.points[pid]
            bend = (p.get('bend') or {}).get('class')
            return ((mi, pid) in trim or bend in ('bend', 'kink') or p.get('tee') or p.get('fixed') or p.get('link')
                    or len(incident.get(pid, [])) != 2)
        for mi, m in enumerate(self.members):
            pa = np.asarray(self.points[m['from']]['xyz'], float)
            pb = np.asarray(self.points[m['to']]['xyz'], float)
            na = self._node(pa, m['from']) if (mi, m['from']) not in trim else self._node(trim[(mi, m['from'])], ('t', mi, m['from']))
            nb = self._node(pb, m['to']) if (mi, m['to']) not in trim else self._node(trim[(mi, m['to'])], ('t', mi, m['to']))
            a, b = self.xyz[na], self.xyz[nb]
            length = float(np.linalg.norm(b - a))
            stations = gradedStations(length, element_length, special(m['from'], mi), special(m['to'], mi))
            prev = na
            for k, s in enumerate(stations[1:], 1):
                nxt = nb if k == len(stations) - 1 else self._node(a + (b - a) * s / length)
                self._element(prev, nxt, mi, 1.0, STRAIGHT, 'pipe')
                prev = nxt
        #arcs: node at the bend point is not used; arc nodes between the two trimmed ends
        for pid, mems, a, b, d1, d2, theta, radius, n_seg in arcs:
            m = self.members[mems[0]]
            c0 = m['section']['carriers'][0]
            k, fac = bendFactors(c0['d_o'], c0['wall'], radius, theta)
            normal = _unit(d2 - d1)                     # towards the centre of the arc
            centre = a + normal * radius
            na, nb = self.node_of_point[('t', mems[0], pid)], self.node_of_point[('t', mems[1], pid)]
            u = _unit(a - centre)
            w = d1                                     # tangent at a
            prev = na
            for s in range(1, n_seg + 1):
                phi = theta * s / n_seg
                nxt = nb if s == n_seg else self._node(centre + radius * (math.cos(phi) * u + math.sin(phi) * w))
                self._element(prev, nxt, mems[0], k, fac, 'bend')
                prev = nxt
            self.node_of_point[pid] = self.node_of_point[('t', mems[0], pid)]
        #kinks and tees: stress concentration on the elements at the point (EN 13941-1 C.3.3, C.3.4)
        for pid, p in self.points.items():
            bend = p.get('bend') or {}
            n = self.node_of_point.get(pid)
            mems = incident.get(pid, [])
            if n is None or not mems:
                continue
            per_member = {}
            kind = None
            if bend.get('class') == 'kink':
                c0 = self.members[mems[0]]['section']['carriers'][0]
                fac = kinkFactors(c0['d_o'], c0['wall'], bend.get('angle') or 0.0)
                per_member = {mi: fac for mi in mems}
                kind = 'kink'
            elif p.get('tee') or len(mems) >= 3:
                run, branch = self._teeRun(pid, mems)
                if run:
                    r0 = self.members[run[0]]['section']['carriers'][0]
                    others = [mi for mi in mems if mi not in run]
                    b0 = max((self.members[mi]['section']['carriers'][0] for mi in others), key=lambda c: c['d_o'], default=r0)
                    f_run, f_branch = teeFactors(r0['d_o'], r0['wall'], b0['d_o'], b0['wall'], p.get('tee_type'),
                                                 p.get('tee_wall'))
                    per_member = {mi: (f_run if mi in run else f_branch) for mi in mems}
                    kind = 'tee'
            if not per_member:
                continue
            for e, (n1, n2) in enumerate(self.el_nodes):
                if n in (n1, n2) and self.el_member[e] in per_member:
                    fac = per_member[self.el_member[e]]
                    old = self.el_fac[e]
                    #ap_fat exists at T-pieces only: taken as it is, the others are the larger of both
                    self.el_fac[e] = dict(old, **{k: (max(old[k], fac[k]) if k in old else fac[k]) for k in fac})
                    self.el_i[e] = max(self.el_fac[e]['a1'], self.el_fac[e]['a2'])
                    self.el_kind[e] = kind
        #links (compensators): the point's node is split; the second node takes the members of one side
        for pid, p in self.points.items():
            if p.get('link') and pid in self.node_of_point:
                mems = incident.get(pid, [])
                if len(mems) != 2:
                    self.notes.append(('link_not_between_two_members', pid))
                    continue
                n0 = self.node_of_point[pid]
                n1 = self._node(self.xyz[n0])
                second = mems[1]
                for e in range(len(self.el_nodes)):
                    if self.el_member[e] == second and n0 in self.el_nodes[e]:
                        a, b = self.el_nodes[e]
                        self.el_nodes[e] = (n1 if a == n0 else a, n1 if b == n0 else b)
                axis = _unit(np.asarray(self.points[self.members[mems[0]]['to' if self.members[mems[0]]['from'] == pid else 'from']]['xyz'], float) - self.xyz[n0])
                self.links.append((n0, n1, axis, float(p['link']['k_axial'])))
        self.xyz = np.array(self.xyz)
        self.el_nodes = np.array(self.el_nodes, dtype=int).reshape(-1, 2)

    def _element(self, n1, n2, member, k, fac, kind):
        if n1 == n2:
            return
        self.el_nodes.append((n1, n2))
        self.el_member.append(member)
        self.el_k.append(k)
        self.el_fac.append(dict(fac))
        self.el_i.append(max(fac['a1'], fac['a2']))
        self.el_kind.append(kind)

    def _teeRun(self, pid, mems):
        """(run members, branch members) at a junction: the pair with the largest steel diameter, among equal ones
        the most opposite pair."""
        c = np.asarray(self.points[pid]['xyz'], float)
        info = []
        for mi in mems:
            m = self.members[mi]
            other = m['to'] if m['from'] == pid else m['from']
            info.append((mi, m['section']['carriers'][0]['d_o'], _unit(np.asarray(self.points[other]['xyz'], float) - c)))
        if len(info) < 2:
            return [], []
        best: Any = None
        for i in range(len(info)):
            for j in range(i + 1, len(info)):
                score = (round(info[i][1] + info[j][1], 6), -float(np.dot(info[i][2], info[j][2])))
                if best is None or score > best[0]:
                    best = (score, [info[i][0], info[j][0]])
        run = best[1]
        return run, [mi for mi in mems if mi not in run]


# ---------------------------------------------------------------- element matrices
def beamStiffness(L, EA, EIy, EIz, GJ):
    k = np.zeros((12, 12))
    k[0, 0] = k[6, 6] = EA / L
    k[0, 6] = k[6, 0] = -EA / L
    k[3, 3] = k[9, 9] = GJ / L
    k[3, 9] = k[9, 3] = -GJ / L
    a, b, c, d = 12 * EIz / L ** 3, 6 * EIz / L ** 2, 4 * EIz / L, 2 * EIz / L
    for (r, s, v) in ((1, 1, a), (1, 5, b), (1, 7, -a), (1, 11, b), (5, 5, c), (5, 7, -b), (5, 11, d),
                      (7, 7, a), (7, 11, -b), (11, 11, c)):
        k[r, s] = k[s, r] = v
    a, b, c, d = 12 * EIy / L ** 3, 6 * EIy / L ** 2, 4 * EIy / L, 2 * EIy / L
    for (r, s, v) in ((2, 2, a), (2, 4, -b), (2, 8, -a), (2, 10, -b), (4, 4, c), (4, 8, b), (4, 10, d),
                      (8, 8, a), (8, 10, b), (10, 10, c)):
        k[r, s] = k[s, r] = v
    return k


def freeThermal(L, eps0, kz0, ky0):
    """Nodal displacements (local) of an element with node 1 held under initial strain and curvatures:
    v'' = kz0 (theta_z = v'), w'' = ky0 (theta_y = -w')."""
    d = np.zeros(12)
    d[6] = eps0 * L
    d[7], d[11] = kz0 * L ** 2 / 2, kz0 * L
    d[8], d[10] = ky0 * L ** 2 / 2, -ky0 * L
    return d


def transform(frame):
    t = np.zeros((12, 12))
    for b in range(4):
        t[3 * b:3 * b + 3, 3 * b:3 * b + 3] = frame
    return t


# ---------------------------------------------------------------- springs
class Springs:
    """Lumped soil springs per node in its frame (axial, lateral, vertical). The axial spring is elastoplastic with
    history (friction), lateral and vertical are non-linear elastic."""

    def __init__(self, frames, trib, f_ax, k_ax, lat_curves, k_v, p_up):
        self.frames = frames                 # (n, 3, 3)
        self.f_ax = f_ax * trib
        self.k_ax = k_ax * trib
        #lateral curves as arrays of equal length (padded with the last point) so they evaluate vectorised
        width = max(len(c) for c in lat_curves) if lat_curves else 2
        self.lat_u = np.array([[p[0] for p in c] + [c[-1][0] + 1.0 + k for k in range(width - len(c))] for c in lat_curves])
        self.lat_f = np.array([[p[1] * t for p in c] + [c[-1][1] * t] * (width - len(c)) for c, t in zip(lat_curves, trib)])
        self.k_v = k_v * trib
        self.p_up = p_up * trib
        self.slip = np.zeros(len(trib))      # committed plastic axial slip
        self.trial_slip = self.slip.copy()

    def _lateral(self, u):
        """Force and tangent of the symmetric piecewise-linear lateral curves; constant beyond the last point."""
        s = np.abs(u)
        U, F = self.lat_u, self.lat_f
        rows = np.arange(len(s))
        seg = np.clip((U[:, 1:] < s[:, None]).sum(axis=1), 0, U.shape[1] - 2)
        u0, u1, f0, f1 = U[rows, seg], U[rows, seg + 1], F[rows, seg], F[rows, seg + 1]
        slope = np.where(u1 > u0, (f1 - f0) / np.where(u1 > u0, u1 - u0, 1.0), 0.0)
        beyond = s > U[:, -1]
        first = np.where(U[:, 1] > 0, F[:, 1] / np.where(U[:, 1] > 0, U[:, 1], 1.0), 0.0)
        f = np.where(beyond, F[:, -1], f0 + slope * (s - u0))
        kt = np.where(beyond | (slope <= 0), first * 1e-6, slope)
        return np.sign(u) * f, kt

    def evaluate(self, u_trans):
        """(forces (n,3) global, tangents (n,3,3) global) for nodal translations (n,3)."""
        loc = np.einsum('nij,nj->ni', self.frames, u_trans)
        f = np.zeros_like(loc)
        kt = np.zeros_like(loc)
        trial = self.k_ax * (loc[:, 0] - self.slip)
        #a node that slid stays exactly on the limit; without the margin rounding gives it the sliding tangent and
        #Newton diverges when the load reverses (it unloads elastically)
        over = np.abs(trial) > self.f_ax * (1 + 1e-6)
        f[:, 0] = np.where(over, np.sign(trial) * self.f_ax, trial)
        kt[:, 0] = np.where(over, self.k_ax * 1e-6, self.k_ax)
        self.trial_slip = np.where(over, loc[:, 0] - f[:, 0] / np.where(self.k_ax > 0, self.k_ax, 1.0), self.slip)
        f[:, 1], kt[:, 1] = self._lateral(loc[:, 1])
        up = loc[:, 2] > 0
        f_v = self.k_v * loc[:, 2]
        capped = up & (f_v > self.p_up)
        f[:, 2] = np.where(capped, self.p_up, f_v)
        kt[:, 2] = np.where(capped, self.k_v * 1e-6, self.k_v)
        fg = np.einsum('nji,nj->ni', self.frames, f)
        kg = np.einsum('nki,nk,nkj->nij', self.frames, kt, self.frames)
        return fg, kg

    def commit(self):
        self.slip = self.trial_slip.copy()


def elementPosition(mesh, e, member):
    """Distance of the element's midpoint from the member's start point."""
    a, b = mesh.el_nodes[e]
    start = np.asarray(mesh.points[member['from']]['xyz'], float)
    return float(np.linalg.norm((mesh.xyz[a] + mesh.xyz[b]) / 2.0 - start))


def elementPad(mesh, e, member):
    """Pad thickness of an element: the member's pad, or the pad run (start, length, thickness) it lies in."""
    pad = member.get('pad') or 0.0
    runs = member.get('pad_runs') or ()
    if runs:
        s = elementPosition(mesh, e, member)
        for start, length, thickness in runs:
            if start - 1e-6 <= s <= start + length + 1e-6:
                pad = max(pad, thickness)
    return pad


# ---------------------------------------------------------------- model and solution
class Model:
    """Assembled FE model of one mesh. states: list of load states; each member has 'temps' (per state, per
    carrier), 'pressure' (per state) and 't0' (stress-free temperature per carrier)."""

    def __init__(self, mesh, fixed_points=(), pad_strain=None):
        self.mesh = mesh
        n = len(mesh.xyz)
        self.n = n
        self.ndof = 6 * n
        members = mesh.members
        ne = len(mesh.el_nodes)
        self.frames = np.zeros((ne, 3, 3))
        self.L = np.zeros(ne)
        rows, cols, vals = [], [], []
        ends = np.asarray(mesh.el_nodes, int).reshape(-1, 2)
        if ne:
            d = mesh.xyz[ends[:, 1]] - mesh.xyz[ends[:, 0]]
            self.L = np.linalg.norm(d, axis=1)
            self.frames = localFrames(d)
        self.k_local = np.zeros((ne, 12, 12))
        for e in range(ne):
            s = members[mesh.el_member[e]]['section']
            kf = mesh.el_k[e]
            self.k_local[e] = beamStiffness(float(self.L[e]), s['EA'], s['EIy'] / kf, s['EIz'] / kf, s['GJ'])
        self.T = np.zeros((ne, 12, 12))
        for b in range(4):
            self.T[:, 3 * b:3 * b + 3, 3 * b:3 * b + 3] = self.frames
        self.el_dofs = (6 * ends[:, :, None] + np.arange(6)).reshape(ne, 12)
        kg = np.einsum('eji,ejk,ekl->eil', self.T, self.k_local, self.T)
        rows.append(np.repeat(self.el_dofs, 12, axis=1).ravel())
        cols.append(np.tile(self.el_dofs, (1, 12)).ravel())
        vals.append(kg.ravel())
        k_big = 1e3 * max((members[mesh.el_member[e]]['section']['EA'] / self.L[e] for e in range(ne)), default=1.0)
        for (a, b, axis, k_axial) in mesh.links:
            P = np.outer(axis, axis)
            kt = k_axial * P + k_big * (np.eye(3) - P)
            blk = np.zeros((12, 12))
            blk[0:3, 0:3], blk[0:3, 6:9], blk[6:9, 0:3], blk[6:9, 6:9] = kt, -kt, -kt, kt
            r = k_big * np.eye(3)
            blk[3:6, 3:6], blk[3:6, 9:12], blk[9:12, 3:6], blk[9:12, 9:12] = r, -r, -r, r
            dofs = np.r_[6 * a:6 * a + 6, 6 * b:6 * b + 6]
            rows.append(np.repeat(dofs, 12))
            cols.append(np.tile(dofs, 12))
            vals.append(blk.ravel())
        #tiny rotational springs at every node keep twist and free rotations of straight parts non-singular
        ei = max((members[m]['section']['EIy'] for m in set(mesh.el_member)), default=1.0)
        rot = np.arange(n)[:, None] * 6 + np.array([3, 4, 5])
        rows.append(rot.ravel())
        cols.append(rot.ravel())
        vals.append(np.full(rot.size, 1e-6 * ei))
        self.K = sparse.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                                   shape=(self.ndof, self.ndof))
        #scipy 1.13 keeps the duplicate entries of the triplets; _tangent needs one entry per position
        self.K.sum_duplicates()
        self.fixed = np.zeros(self.ndof, bool)
        for pid in fixed_points:
            nd = mesh.node_of_point.get(pid)
            if nd is not None:
                self.fixed[6 * nd:6 * nd + 6] = True
        self._springs(pad_strain)

    def _springs(self, pad_strain):
        mesh, members = self.mesh, self.mesh.members
        n = self.n
        trib = np.zeros(n)
        direction = np.zeros((n, 3))
        acc = {k: np.zeros(n) for k in ('f_ax', 'k_ax', 'k_v', 'p_up', 'p_lat', 'v_u', 'k_pur', 'casing', 'pad')}
        for e, (a, b) in enumerate(mesh.el_nodes):
            m = members[mesh.el_member[e]]
            sl, half = m['soil'], self.L[e] / 2
            pad = elementPad(mesh, e, m)
            for nd in (a, b):
                trib[nd] += half
                #members meeting head to head must not cancel each other's direction
                d = self.frames[e][0]
                direction[nd] += d if np.dot(direction[nd], d) >= 0 else -d
                for k in ('f_ax', 'k_ax', 'k_v', 'p_up', 'p_lat', 'v_u', 'k_pur'):
                    acc[k][nd] += (sl.get(k) or 0.0) * half
                acc['casing'][nd] += m['casing_d'] * half
                acc['pad'][nd] = max(acc['pad'][nd], pad)
        safe = np.where(trib > 0, trib, 1.0)
        for k in ('f_ax', 'k_ax', 'k_v', 'p_up', 'p_lat', 'v_u', 'k_pur', 'casing'):
            acc[k] = acc[k] / safe
        frames = localFrames(np.where((np.linalg.norm(direction, axis=1) > 0)[:, None], direction, [1.0, 0.0, 0.0]))
        curves = [lateralCurve(acc['p_lat'][i], acc['v_u'][i], acc['casing'][i], acc['pad'][i], pad_strain,
                               acc['k_pur'][i] or None) for i in range(n)]
        self.node_frames = frames
        self.trib = trib
        self.springs = Springs(frames, trib, acc['f_ax'], acc['k_ax'], curves, acc['k_v'], acc['p_up'])

    # ---------------------------------------------------------------- loads
    def elementLoads(self, state_temps, state_p):
        """Initial strain and curvatures per element for member temperatures (per carrier, relative to t0) and
        pressures. state_temps: {member index: [T per carrier]}, state_p: {member index: p}."""
        mesh, members = self.mesh, self.mesh.members
        ne = len(mesh.el_nodes)
        eps, kz, ky = np.zeros(ne), np.zeros(ne), np.zeros(ne)
        cache = {}
        for e in range(ne):
            mi = mesh.el_member[e]
            if mi not in cache:
                m = members[mi]
                s = m['section']
                n_t = my_t = mz_t = 0.0
                for c, p, (oy, oz), T, T0 in zip(s['carriers'], s['props'], s['offsets'], state_temps[mi], m['t0']):
                    strain = alphaAt(c, T) * (T - T0) + pressureStrain(state_p[mi], c)
                    ea = c['E'] * p['A'] * strain
                    n_t += ea
                    mz_t += -oy * ea
                    my_t += -oz * ea
                #fibre strain -y*kz - z*ky: the hotter carrier makes the free twin curve away from it
                cache[mi] = (n_t / s['EA'], mz_t / s['EIz'], my_t / s['EIy'])
            k = mesh.el_k[e]
            e0, z0, y0 = cache[mi]
            eps[e], kz[e], ky[e] = e0, z0, y0
        return eps, kz, ky

    def loadVector(self, eps, kz, ky):
        """Nodal forces of the free thermal deformation (freeThermal) of every element."""
        L = self.L
        d = np.zeros((len(L), 12))
        d[:, 6] = eps * L
        d[:, 7], d[:, 11] = kz * L ** 2 / 2, kz * L
        d[:, 8], d[:, 10] = ky * L ** 2 / 2, -ky * L
        fg = np.einsum('eji,ejk,ek->ei', self.T, self.k_local, d)
        return np.bincount(self.el_dofs.ravel(), weights=fg.ravel(), minlength=self.ndof)

    def _tangent(self):
        """Assembly of the free part of K plus the spring blocks: (pattern, data of K, positions of the spring
        entries, which spring entries are free). The pattern stays, only the spring values change per iteration."""
        free = ~self.fixed
        index = np.full(self.ndof, -1)
        index[free] = np.arange(free.sum())
        nodes = np.arange(self.n)
        r = (nodes[:, None, None] * 6 + np.arange(3)[None, :, None]).repeat(3, axis=2).ravel()
        c = (nodes[:, None, None] * 6 + np.arange(3)[None, None, :]).repeat(3, axis=1).ravel()
        keep = free[r] & free[c]
        rf, cf = index[r[keep]], index[c[keep]]
        m = int(free.sum())
        k_free = self.K[free][:, free].tocoo()
        pattern = sparse.csc_matrix((np.ones(k_free.nnz + rf.size),
                                     (np.r_[k_free.row, rf], np.r_[k_free.col, cf])), shape=(m, m))
        pattern.sum_duplicates()
        pattern.sort_indices()
        cols = np.repeat(np.arange(m), np.diff(pattern.indptr))
        keys = cols.astype(np.int64) * m + pattern.indices

        def position(row, col):
            return np.searchsorted(keys, col.astype(np.int64) * m + row)
        base = np.zeros(pattern.nnz)
        #add, not assign: entries that share a position must not replace each other
        np.add.at(base, position(k_free.row, k_free.col), k_free.data)
        return pattern, base, position(rf, cf), keep

    # ---------------------------------------------------------------- solution
    def solve(self, states, increment=10.0, max_iterations=50, tol=1e-6, progress=None, cancelled=None):
        """Runs the load states in sequence from the stress-free state (all members at t0, no pressure). states:
        [{'temps': {member: [T per carrier]}, 'p': {member: p}}]. Returns {'converged', 'states': [results per
        state], 'message'}."""
        members = self.mesh.members
        prev_t = {mi: list(m['t0']) for mi, m in enumerate(members)}
        prev_p = {mi: 0.0 for mi in range(len(members))}
        u = np.zeros(self.ndof)
        free = ~self.fixed
        pattern, base, spring_at, spring_free = self._tangent()
        out = []
        for si, st in enumerate(states):
            dT = max((abs(a - b) for mi in st['temps'] for a, b in zip(st['temps'][mi], prev_t[mi])), default=0.0)
            n_inc = max(1, int(math.ceil(dT / increment - 1e-9)))
            for inc in range(1, n_inc + 1):
                f = inc / n_inc
                temps = {mi: [a + (b - a) * f for a, b in zip(prev_t[mi], st['temps'][mi])] for mi in st['temps']}
                pres = {mi: prev_p[mi] + (st['p'][mi] - prev_p[mi]) * f for mi in st['p']}
                eps, kz, ky = self.elementLoads(temps, pres)
                F = self.loadVector(eps, kz, ky)
                ref = max(np.abs(F).max(), 1.0)
                ok = False
                R, ks = self._residual(u, F)
                for it in range(max_iterations):
                    norm = np.abs(R).max()
                    if norm <= tol * ref + 1e-3:
                        ok = True
                        break
                    data = base.copy()
                    data[spring_at] += ks.ravel()[spring_free]
                    Kt = sparse.csc_matrix((data, pattern.indices, pattern.indptr), shape=pattern.shape)
                    du = np.zeros(self.ndof)
                    #the tangent is symmetric: symmetric ordering and diagonal pivots factor it about a third faster
                    du[free] = splu(Kt, permc_spec='MMD_AT_PLUS_A', diag_pivot_thresh=0.01,
                                    options={'SymmetricMode': True}).solve(-R[free])
                    #line search: halve the step while the residual grows (sticking/sliding switches overshoot)
                    step = 1.0
                    for _ in range(8):
                        R_new, ks_new = self._residual(u + step * du, F)
                        if np.abs(R_new).max() < norm:
                            break
                        step /= 2.0
                    u += step * du
                    R, ks = R_new, ks_new
                if not ok:
                    return {'converged': False, 'states': out,
                            'message': 'no convergence in state {} increment {}'.format(si + 1, inc)}
                self.springs.commit()
                if cancelled is not None and cancelled():
                    return {'converged': False, 'states': out, 'message': 'cancelled'}
            prev_t, prev_p = {mi: list(v) for mi, v in st['temps'].items()}, dict(st['p'])
            out.append(self.results(u.copy(), st))
            if progress is not None:
                progress((si + 1) / len(states))
        return {'converged': True, 'states': out, 'message': ''}

    def _residual(self, u, F):
        """Residual and spring tangents at u (the springs' trial slip follows u; commit() takes it over)."""
        fs, ks = self.springs.evaluate(u.reshape(-1, 6)[:, :3])
        R = self.K @ u - F
        R.reshape(-1, 6)[:, :3] += fs
        R[self.fixed] = 0.0
        return R, ks

    def results(self, u, state):
        """Per element and carrier: axial force share, stresses; per node: displacement and axial spring force."""
        mesh, members = self.mesh, self.mesh.members
        eps, kz, ky = self.elementLoads(state['temps'], state['p'])
        ne = len(mesh.el_nodes)
        elements = []
        for e, (a, b) in enumerate(mesh.el_nodes):
            m = members[mesh.el_member[e]]
            s = m['section']
            T = self.T[e]
            d = T @ np.r_[u[6 * a:6 * a + 6], u[6 * b:6 * b + 6]]
            L = self.L[e]
            ex = (d[6] - d[0]) / L
            #curvatures at both ends (cubic Hermite); theta_y = -w'
            v1, t1, v2, t2 = d[1], d[5], d[7], d[11]
            w1, s1, w2, s2 = d[2], -d[4], d[8], -d[10]
            kz_ends = ((-6 * v1 - 4 * L * t1 + 6 * v2 - 2 * L * t2) / L ** 2, (6 * v1 + 2 * L * t1 - 6 * v2 + 4 * L * t2) / L ** 2)
            ky_ends = ((-6 * w1 - 4 * L * s1 + 6 * w2 - 2 * L * s2) / L ** 2, (6 * w1 + 2 * L * s1 - 6 * w2 + 4 * L * s2) / L ** 2)
            kf, fac = mesh.el_k[e], mesh.el_fac[e]
            N = s['EA'] * (ex - eps[e])
            carriers = []
            for c, p, (oy, oz), Tc, T0 in zip(s['carriers'], s['props'], s['offsets'],
                                               state['temps'][mesh.el_member[e]], m['t0']):
                pr = state['p'][mesh.el_member[e]]
                hoop = hoopStress(pr, c)
                strain_free = alphaAt(c, Tc) * (Tc - T0) + pressureStrain(pr, c)
                best: Any = None
                ends = []
                for kze, kye in zip(kz_ends, ky_ends):
                    mech = ex - oy * kze - oz * kye - strain_free
                    sigma_m = c['E'] * mech + hoop / 2.0
                    #the carrier bends with the section; on a bend with flexibility k_b the moment is EI/k_b
                    kap = math.hypot(kze - kz[e], kye - ky[e])
                    sigma_bend = c['E'] / kf * kap * p['ro']
                    #signed values: a stress range between two states needs the curvature vector, not its size
                    ends.append((sigma_m, kze - kz[e], kye - ky[e]))
                    cand = (abs(sigma_m) + sigma_bend, sigma_m, sigma_bend, mech)
                    if best is None or cand[0] > best[0]:
                        best = cand
                _, sigma_m, sigma_bend, mech = best
                #EN 13941-1 eq. (58), (59): axial and tangential stresses with the Annex C factors, Tresca
                sa = (fac['a1'] * sigma_m + fac['a2'] * sigma_bend, fac['a1'] * sigma_m - fac['a2'] * sigma_bend)
                st = (fac['ap'] * hoop + fac['a5'] * sigma_bend, fac['ap'] * hoop - fac['a5'] * sigma_bend)
                sigma_eq = max(max(abs(x - y), abs(x), abs(y)) for x in sa for y in st)
                carriers.append({'sigma_ax': fac['a1'] * sigma_m, 'sigma_m': sigma_m, 'sigma_b': fac['a2'] * sigma_bend,
                                 'sigma_t': max(abs(y) for y in st), 'sigma_hoop': hoop, 'sigma_eq': sigma_eq,
                                 'sigma_jm': fac['ap'] * abs(hoop), 'strain': mech, 'fibres': sa,
                                 'strain_fibres': ((sigma_m + sigma_bend) / c['E'], (sigma_m - sigma_bend) / c['E']),
                                 'ends': ends, 'bend_scale': c['E'] / kf * p['ro'], 'fac': fac})
            elements.append({'N': N, 'carriers': carriers})
        fs, _ = self.springs.evaluate(u.reshape(-1, 6)[:, :3])
        loc = np.einsum('nij,nj->ni', self.node_frames, u.reshape(-1, 6)[:, :3])
        floc = np.einsum('nij,nj->ni', self.node_frames, fs)
        return {'u': u.reshape(-1, 6)[:, :3].copy(), 'u_full': u.copy(), 'u_local': loc, 'spring_local': floc,
                'elements': elements}

    def reactions(self, u):
        """Forces at the fixed degrees of freedom (global)."""
        return (self.K @ u)[self.fixed]


def cycleRange(cold, hot, scale=1.0, d_hoop=0.0, nu=0.3):
    """Hot-spot Tresca range (Pa) of one carrier of one element between two states (EN 13941-1 6.7.1, eq. 58, 59):
    the thermal part times `scale`, then a hoop range d_hoop with its axial part nu d_hoop (restrained pipe) added in
    phase with the sign that gives the larger range. The bending and ovalisation signs are combined like sigma_eq."""
    fac = hot['fac']
    ap = fac.get('ap_fat', fac['ap'])
    best = 0.0
    for (m0, z0, y0), (m1, z1, y1) in zip(cold['ends'], hot['ends']):
        dm = (m1 - m0) * scale
        db = hot['bend_scale'] * math.hypot(z1 - z0, y1 - y0) * scale
        for sp in (1.0, -1.0):
            for sa in (1.0, -1.0):
                for st in (1.0, -1.0):
                    da = fac['a1'] * (dm + sp * nu * d_hoop) + sa * fac['a2'] * db
                    dt = ap * sp * d_hoop + st * fac['a5'] * db
                    best = max(best, abs(da), abs(dt), abs(da - dt))
    return best


def parts(mesh):
    """Connected parts: list of (point ids, member indexes)."""
    n = len(mesh.xyz)
    if n == 0:
        return []
    a, b = mesh.el_nodes[:, 0], mesh.el_nodes[:, 1]
    la = [l[0] for l in mesh.links]
    lb = [l[1] for l in mesh.links]
    adj = sparse.coo_matrix((np.ones(len(a) + len(la)), (np.r_[a, la].astype(int), np.r_[b, lb].astype(int))), shape=(n, n))
    count, labels = csgraph.connected_components(adj, directed=False)
    groups = []
    for g in range(count):
        members = sorted({mesh.el_member[e] for e in range(len(a)) if labels[a[e]] == g})
        pts = sorted({p for nd, p in enumerate(mesh.node_point) if labels[nd] == g and p is not None and not isinstance(p, tuple)}, key=str)
        if members:
            groups.append((pts, members))
    return groups
