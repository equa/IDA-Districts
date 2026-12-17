"""FE solver of the pipe statics (change statics-steel-solver): hand formulas and the isoplus planning manual
(PHB chapter/page). No DB, no QGIS."""
import math

import numpy as np
import pytest

from districts.utility_functions import statics_catalog as cat
from districts.utility_functions import statics_fe as fe

E, ALPHA = 211800e6, 11.3e-6
RIGID_PLASTIC = 1e-5   # axial slip of the hand formulas and of the isoplus tables (rigid-plastic friction)


def steel(d_o, wall, z=0.0):
    return {'E': E, 'alpha': ALPHA, 'nu': 0.3, 'd_o': d_o, 'wall': wall, 'y': 0.0, 'z': z}


def run(points, members_spec, carriers, casing, cover=0.8, mu=0.4, slip=0.002, states=None, fixed=(), pads=None,
        element_length=1.0):
    sec = fe.section(carriers)
    soil = fe.soil(cover, casing, fe.pipeWeight(carriers, casing), mu, 19.0, 32.5, axial_slip=slip)
    members = [{'id': i, 'from': a, 'to': b, 'section': sec, 'casing_d': casing, 'soil': soil,
                't0': [10.0] * len(carriers), 'pad': (pads or {}).get(i, 0.0)} for i, (a, b) in enumerate(members_spec)]
    model = fe.Model(fe.Mesh(points, members, element_length), fixed_points=fixed, pad_strain=cat.padStrain)
    res = model.solve(states(len(members)) if states else [heat(len(members), 130.0)])
    assert res['converged'], res['message']
    return model, res, sec, soil


def heat(n, T, p=0.0, carriers=1):
    return {'temps': {i: [T] * carriers if not isinstance(T, list) else T for i in range(n)}, 'p': {i: p for i in range(n)}}


def straight(L, n=2):
    return {i: {'xyz': (L * i / n, 0.0, 0.0)} for i in range(n + 1)}, [(i, i + 1) for i in range(n)]


def maxAxial(res, state=0):
    return max(max(abs(c['sigma_ax']) for c in e['carriers']) for e in res['states'][state]['elements']) / 1e6


DN100 = (0.1143, 0.0036, 0.200)


# ---------------------------------------------------------------- hand formulas
def test_free_end_movement():
    pts, mem = straight(148.0)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2])
    half = 74.0
    hand = ALPHA * 120 * half - soil['f_ax'] * half ** 2 / (2 * sec['EA'])
    assert res['states'][0]['u'][:, 0].max() == pytest.approx(hand, rel=0.01)


def test_friction_length_rigid_plastic():
    pts, mem = straight(100.0)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], slip=RIGID_PLASTIC)
    A = sec['props'][0]['A']
    assert maxAxial(res) == pytest.approx(soil['f_ax'] * 50.0 / A / 1e6, rel=0.02)


def test_fully_restrained():
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], states=lambda n: [heat(n, 85.0)])
    assert maxAxial(res) == pytest.approx(E * ALPHA * 75 / 1e6, rel=0.005)


def cycle(T, t_cold=10.0):
    return lambda n: [heat(n, T), heat(n, t_cold), heat(n, T)]


def middle(res, state):
    els = res['states'][state]['elements']
    return els[len(els) // 2]['carriers'][0]


@pytest.mark.parametrize('T, scale', [(120.0, 1.0), (65.0, 2.0)])
def test_fatigue_range_restrained(T, scale):
    """statics-fatigue F3: the cooling -> reheat range of a restrained pipe is E alpha dT; a 55 K cycle scaled to
    110 K gives the same range as a 110 K cycle."""
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], states=cycle(T))
    s = fe.cycleRange(middle(res, 1), middle(res, 2), scale)
    assert s / 1e6 == pytest.approx(E * ALPHA * 110 / 1e6, rel=0.02)


def test_fatigue_pressure_in_phase():
    """statics-fatigue F4: 6 bar on DN 100 gives a hoop range of 9.5 N/mm2; on a restrained pipe the Tresca range grows
    by (1 - nu) of it."""
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], states=cycle(120.0))
    c = steel(*DN100[:2])
    d_hoop = fe.hoopStress(0.6e6, c)
    assert d_hoop / 1e6 == pytest.approx(0.6 * 114.3 / (2 * 3.6), rel=1e-6)
    s_t = fe.cycleRange(middle(res, 1), middle(res, 2))
    s = fe.cycleRange(middle(res, 1), middle(res, 2), 1.0, d_hoop, 0.3)
    assert (s - s_t) / 1e6 == pytest.approx(0.7 * d_hoop / 1e6, rel=0.02)


def test_restrained_with_pressure():
    """Closed pipe, restrained: sigma_ax = nu * sigma_hoop - E alpha dT."""
    pts, mem = straight(600.0, 3)
    p = 16e5
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], states=lambda n: [heat(n, 85.0, p)])
    hoop = p * DN100[0] / (2 * DN100[1])           # EN 13941-1 eq. (78)
    centre = res['states'][0]['elements'][300]['carriers'][0]['sigma_ax']
    assert centre / 1e6 == pytest.approx((0.3 * hoop - E * ALPHA * 75) / 1e6, rel=0.01)


def test_equilibrium_with_fixed_point():
    pts = {'a': {'xyz': (0, 0, 0)}, 'b': {'xyz': (40, 0, 0)}, 'c': {'xyz': (40, 15, 0)}}
    model, res, sec, soil = run(pts, [('a', 'b'), ('b', 'c')], [steel(*DN100[:2])], DN100[2], fixed=['a'])
    u = res['states'][0]['u_full']
    st = heat(2, 130.0)
    F = model.loadVector(*model.elementLoads(st['temps'], st['p']))
    beam = (model.K @ u - F).reshape(-1, 6)
    #thermal loads and beam forces are self-equilibrated
    assert np.abs(beam[:, :3].sum(axis=0)).max() < 1e-6 * np.abs(F).max()
    fs, _ = model.springs.evaluate(u.reshape(-1, 6)[:, :3])
    residual = beam[:, :3] + fs
    nd = model.mesh.node_of_point['a']
    free = np.ones(model.n, bool)
    free[nd] = False
    assert np.abs(residual[free]).max() < 1e-3 * np.abs(fs).max()
    #the fixed point's reaction balances the sum of all soil forces
    reaction = -residual[nd]
    assert np.linalg.norm(reaction) > 1000.0
    assert np.abs(reaction + fs.sum(axis=0)).max() < 1e-3 * np.abs(fs).max() * model.n


def test_symmetry_of_a_straight_pipe():
    pts, mem = straight(80.0, 2)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2])
    u = res['states'][0]['u'][:, 0]
    x = model.mesh.xyz[:, 0]
    left = u[np.argmin(x)]
    right = u[np.argmax(x)]
    assert left == pytest.approx(-right, rel=1e-6)


def test_finer_elements_converge():
    pts = {'a': {'xyz': (-40, 0, 0)}, 'b': {'xyz': (0, 0, 0), 'bend': {'class': 'bend', 'radius': 1.5 * DN100[0]}},
           'c': {'xyz': (0, 15, 0)}}

    def bendStress(length):
        model, res, sec, soil = run(pts, [('a', 'b'), ('b', 'c')], [steel(*DN100[:2])], DN100[2], element_length=length)
        return max(res['states'][0]['elements'][e]['carriers'][0]['sigma_b'] for e, k in enumerate(model.mesh.el_kind) if k == 'bend')
    assert bendStress(0.5) == pytest.approx(bendStress(1.0), rel=0.05)


# ---------------------------------------------------------------- bends, kinks, tees
def test_bend_factors():
    """EN 13941-1 C.2.1 and Table C.1 for a DN 100 bend with R = 1.5 d_o."""
    d_o, t = 0.1143, 0.0036
    R = 1.5 * d_o
    lam = (d_o - t) ** 2 / (4 * t * R)
    k, f = fe.bendFactors(d_o, t, R)
    assert k == pytest.approx(1.24 * lam)
    assert f['a2'] == pytest.approx(0.9 * lam ** (2 / 3)) and f['a5'] == pytest.approx(2 * f['a2'])
    assert f['ap'] == pytest.approx((R - 0.25 * (d_o - 2 * t)) / (R - 0.5 * (d_o - t)))
    #R >= 2.5 d_o: 1.65; a 45 deg bend has half the extra flexibility
    assert fe.bendFactors(d_o, t, 3 * d_o)[0] == pytest.approx(max(1, 1.65 * (d_o - t) ** 2 / (4 * t * 3 * d_o)))
    assert fe.bendFactors(d_o, t, R, math.pi / 4)[0] == pytest.approx(1 + (1.24 * lam - 1) / 2)


def test_kink_and_tee_factors():
    """EN 13941-1 C.20 (small angular deviations) and Table C.4 (directly welded T-piece, point B)."""
    d_o, t = 0.1143, 0.0036
    k = fe.kinkFactors(d_o, t, 3.0)
    assert k['a1'] == k['a2'] == pytest.approx(1 + 1.65 * math.sqrt(d_o / t) * math.tan(math.radians(1.5)))
    run_f, branch_f = fe.teeFactors(d_o, t, 0.0603, 0.0032)
    drm, dbm, tr, tb = d_o - t, 0.0603 - 0.0032, t, 0.0032
    k1 = 0.523 * (1 / drm) ** (1 / 3) * (1 / tr) ** (2 / 3) * dbm + 2.5 * (1 - dbm / drm) ** 1.5
    k2 = 0.65 * (1 / drm) ** (5 / 6) * (1 / tr) ** (2 / 3) * dbm ** 1.5 + 2.5 * (1 - dbm * tb / (drm * tr)) ** 1.8
    assert run_f['a2'] == pytest.approx(k1) and run_f['a1'] == pytest.approx(1.2 * k2)
    assert branch_f['a1'] == branch_f['a2'] == pytest.approx(0.567 * (drm / tr) ** (2 / 3))


def test_tee_types_and_wall():
    """EN 13941-1 Table C.4: forged and drawn-collar T-pieces; a thicker T-piece wall (6.8 c)."""
    d_o, t = DN100[:2]
    welded = fe.teeFactors(d_o, t, d_o, t)
    assert welded == fe.teeFactors(d_o, t, d_o, t, None) == fe.teeFactors(d_o, t, d_o, t, 'welded', t / 2)
    #the equal DN100 T-piece of the traced project (statics element sif 7.656 run, 5.565 branch)
    assert welded[0]['a1'] == pytest.approx(7.6558, abs=1e-3) and welded[1]['a1'] == pytest.approx(5.5652, abs=1e-3)
    k2, k1, k = welded[0]['a1'] / 1.2, welded[0]['a2'], welded[1]['a1']
    for tee_type, (f2, f1, fk) in (('forged', (0.7, 0.6, 0.4)), ('drawn_collar', (0.8, 0.7, 0.7))):
        run_f, branch_f = fe.teeFactors(d_o, t, d_o, t, tee_type)
        assert run_f['a1'] == pytest.approx(f2 * k2) and run_f['a2'] == pytest.approx(f1 * k1)
        assert branch_f['a1'] == branch_f['a2'] == pytest.approx(fk * k)
    #no pressure term in point B for fatigue, the pipe's hoop stress for the other limit states
    assert all(f['ap_fat'] == 0.0 and f['ap'] == 1.0 for f in welded)
    #twice the wall: the factors of the thicker T-piece on half the nominal stress
    thick_run, thick_branch = fe.teeFactors(d_o, t, d_o, t, 'welded', 2 * t)
    ref_run, ref_branch = fe.teeFactors(d_o, 2 * t, d_o, 2 * t)
    assert thick_run['a1'] == pytest.approx(ref_run['a1'] / 2) and thick_run['a2'] == pytest.approx(ref_run['a2'] / 2)
    assert thick_branch['a1'] == pytest.approx(ref_branch['a1'] / 2)
    assert thick_run['a1'] < welded[0]['a1'] and thick_branch['a1'] < welded[1]['a1']
    #never below the straight pipe
    assert fe.teeFactors(d_o, t, d_o, t, 'forged', 20 * t)[1]['a1'] == 1.0


def test_default_tee_type_and_override():
    """the parameter tee_type (0, 1, 2) is the T-piece type of the project, the tee_type of a point override wins"""
    from districts.utility_functions import statics_checks as sc
    assert sc.SOLVER_PARAMETERS['tee_type'][0] == 0.0 and sc.teePieceType({}) == sc.teePieceType({'tee_type': None}) == 'welded'
    assert [sc.teePieceType({'tee_type': v}) for v in (0.0, 1.0, 2.0)] == ['welded', 'forged', 'drawn_collar']
    assert set(sc.TEE_PIECE_TYPES) == set(fe.TEE_TYPE_FACTORS)
    assert sc.teePieceType({'tee_type': 2.0}, 'forged') == 'forged' and sc.teePieceType({'tee_type': 1.0}, 'welded') == 'welded'
    #an empty or unknown override keeps the project type, an unknown number the directly welded T-piece
    assert sc.teePieceType({'tee_type': 2.0}, None) == sc.teePieceType({'tee_type': 2.0}, '') == 'drawn_collar'
    assert sc.teePieceType({'tee_type': 7.0}) == sc.teePieceType({'tee_type': -1.0}) == 'welded'


def test_tee_point_reaches_the_elements():
    """tee_type and tee_wall of the point set the factors of the elements at the T-piece; the fatigue range of a
    pressure cycle carries no hoop term there."""
    def tee(**kw):
        pts = {'a': {'xyz': (-30, 0, 0)}, 'b': dict({'xyz': (0, 0, 0), 'tee': True}, **kw), 'c': {'xyz': (30, 0, 0)},
               'd': {'xyz': (0, 20, 0)}}
        return run(pts, [('a', 'b'), ('b', 'c'), ('b', 'd')], [steel(*DN100[:2])], DN100[2])[0].mesh

    def factors(mesh):
        return sorted({round(mesh.el_fac[e]['a1'], 6) for e, k in enumerate(mesh.el_kind) if k == 'tee'})
    d_o, t = DN100[:2]
    for kw, args in (({}, ()), ({'tee_type': 'forged'}, ('forged',)), ({'tee_type': 'drawn_collar', 'tee_wall': 0.0063},
                                                                     ('drawn_collar', 0.0063))):
        mesh = tee(**kw)
        run_f, branch_f = fe.teeFactors(d_o, t, d_o, t, *args)
        assert factors(mesh) == sorted({round(branch_f['a1'], 6), round(run_f['a1'], 6)})
        assert all(mesh.el_fac[e]['ap_fat'] == 0.0 for e, k in enumerate(mesh.el_kind) if k == 'tee')
        assert all('ap_fat' not in mesh.el_fac[e] for e, k in enumerate(mesh.el_kind) if k == 'pipe')
    #a pure pressure cycle: axial part nu d_hoop times a1 at the T-piece, the hoop range itself in a straight pipe
    state = {'ends': [(0.0, 0.0, 0.0)], 'bend_scale': 1.0}
    assert fe.cycleRange(state, dict(state, fac=fe.STRAIGHT), 1.0, 100.0, 0.3) == pytest.approx(100.0)
    assert fe.cycleRange(state, dict(state, fac=fe.teeFactors(d_o, t, d_o, t, 'forged', 5 * t)[0]), 1.0, 100.0, 0.3) \
        == pytest.approx(30.0)


def test_l_bend_arc_and_stress_intensification():
    pts = {'a': {'xyz': (-60, 0, 0)}, 'b': {'xyz': (0, 0, 0), 'bend': {'class': 'bend', 'radius': 1.5 * DN100[0]}},
           'c': {'xyz': (0, 20, 0)}}
    model, res, sec, soil = run(pts, [('a', 'b'), ('b', 'c')], [steel(*DN100[:2])], DN100[2])
    bends = [e for e, k in enumerate(model.mesh.el_kind) if k == 'bend']
    assert len(bends) >= 8
    assert all(model.mesh.el_i[e] > 2 for e in bends)
    corner = res['states'][0]['u'][model.mesh.node_of_point['b']]
    assert corner[0] > 0.02 and corner[1] < 0     # the long run pushes into the leg, the leg into the run


def test_pad_lowers_the_bend_stress():
    pts = {'a': {'xyz': (-60, 0, 0)}, 'b': {'xyz': (0, 0, 0), 'bend': {'class': 'bend', 'radius': 1.5 * DN100[0]}},
           'c': {'xyz': (0, 20, 0)}}

    def bendStress(pad):
        model, res, sec, soil = run(pts, [('a', 'b'), ('b', 'c')], [steel(*DN100[:2])], DN100[2], pads={1: pad})
        return max(res['states'][0]['elements'][e]['carriers'][0]['sigma_b'] for e, k in enumerate(model.mesh.el_kind) if k == 'bend')
    assert bendStress(0.08) < bendStress(0.04) < bendStress(0.0)


def test_stress_range_from_reversal():
    pts = {'a': {'xyz': (-60, 0, 0)}, 'b': {'xyz': (0, 0, 0), 'bend': {'class': 'bend', 'radius': 1.5 * DN100[0]}},
           'c': {'xyz': (0, 20, 0)}}
    model, res, sec, soil = run(pts, [('a', 'b'), ('b', 'c')], [steel(*DN100[:2])], DN100[2],
                                states=lambda n: [heat(n, 130.0), heat(n, 10.0), heat(n, 130.0)])
    heat_u = res['states'][0]['u'][model.mesh.node_of_point['b']][0]
    cool_u = res['states'][1]['u'][model.mesh.node_of_point['b']][0]
    reheat_u = res['states'][2]['u'][model.mesh.node_of_point['b']][0]
    #friction reverses on cooling: the bend does not return to zero, the reheat repeats the heat-up
    assert cool_u < heat_u and cool_u != pytest.approx(0.0, abs=1e-4)
    #the friction history and the soil curve of eq. (14) make the reheat differ by a few percent
    assert reheat_u == pytest.approx(heat_u, rel=0.05)


# ---------------------------------------------------------------- isoplus planning manual
SINGLE_LMAX = {  # DN: (da mm, s mm, Da mm, Lmax at cover 0.8 / 1.2 / 1.6 m), PHB 12/4, standard insulation
    20: (26.9, 2.6, 90, (56, 38, 29)), 50: (60.3, 3.2, 125, (114, 78, 59)), 100: (114.3, 3.6, 200, (148, 103, 79)),
    200: (219.1, 4.5, 315, (210, 150, 116)), 500: (508.0, 6.3, 710, (244, 185, 149))}


@pytest.mark.parametrize('dn', sorted(SINGLE_LMAX))
def test_lmax_single_pipe(dn):
    """At the Lmax of PHB 12/4 (130 degC, gamma 19 kN/m3, phi 32.5 deg, mu 0.40) a straight run with free ends
    reaches F L / (2 A) at its centre with F of EN 13941-1 eq. (8), within 2 %. PHB 12/4 (FW 401) does not subtract
    the displaced soil: its 190 N/mm2 is reached with that friction, so the solver's stress is 190 times the ratio
    of the two frictions (2 % plus the rounding of Lmax). Elements of 0.25 m: lumped springs leave the centre element
    short of half its own friction (error h / L)."""
    da, s, Da, lengths = SINGLE_LMAX[dn]
    for L, cover in zip(lengths, (0.8, 1.2, 1.6)):
        pts, mem = straight(float(L))
        model, res, sec, soil = run(pts, mem, [steel(da / 1000, s / 1000)], Da / 1000, cover=cover, slip=RIGID_PLASTIC,
                                    element_length=0.25)
        A = sec['props'][0]['A']
        assert maxAxial(res) == pytest.approx(soil['f_ax'] * L / 2 / A / 1e6, rel=0.02), (dn, cover)
        fw401 = soil['f_ax'] + 0.40 * 19000 * math.pi * (Da / 2000) ** 2
        assert maxAxial(res) == pytest.approx(190.0 * soil['f_ax'] / fw401, rel=0.02 + 0.5 / L), (dn, cover)


@pytest.mark.parametrize('T, below', [(85.0, True), (95.0, False)])
def test_cold_laying_limit(T, below):
    """PHB 12/2: cold laying of single pipes without length limit up to 85 degC (190 N/mm2 restrained)."""
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, [steel(*DN100[:2])], DN100[2], states=lambda n: [heat(n, T)])
    assert (maxAxial(res) < 190.0) == below


# ---------------------------------------------------------------- twin pipe
def twinCarriers(da=0.1143, s=0.0036, Da=0.315):
    off = ((Da - 2 * da) / 3.0 + da) / 2.0      # clearance rule of the twin geometry (pipe-series-catalog D7)
    return [steel(da, s, off), steel(da, s, -off)]


def test_twin_equal_temperatures():
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, twinCarriers(), 0.315, states=lambda n: [heat(n, [80.0, 80.0])])
    c = res['states'][0]['elements'][300]['carriers']
    assert c[0]['sigma_ax'] == pytest.approx(c[1]['sigma_ax'], rel=1e-6)
    assert c[0]['sigma_b'] == pytest.approx(0.0, abs=1e3)


def test_twin_temperature_difference():
    """The mean strain is that of the mean temperature; the hotter carrier is more compressed."""
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, twinCarriers(), 0.315, states=lambda n: [heat(n, [80.0, 50.0])])
    hot, cold = res['states'][0]['elements'][300]['carriers']
    assert hot['sigma_ax'] < cold['sigma_ax'] < 0
    mean = (hot['sigma_ax'] + cold['sigma_ax']) / 2
    assert mean / 1e6 == pytest.approx(-E * ALPHA * 55 / 1e6, rel=0.01)


TWIN_LMAX = {  # DN: (da mm, s mm, Da mm, Lmax at cover 0.8 m for a spread K of 20 / 40 / 60 K), PHB 12/5
    20: (26.9, 2.6, 125, (63, 53, 43)), 100: (114.3, 3.6, 315, (119, 100, 81)), 200: (219.1, 4.5, 560, (134, 113, 92))}


@pytest.mark.parametrize('dn', sorted(TWIN_LMAX))
def test_twin_lmax_trend(dn):
    """PHB 12/5, trend only: the hotter carrier carries E alpha K / 2 more than the mean, so Lmax falls with the
    spread K as (190 - d(K)); the ratios Lmax(40 K) / Lmax(20 K) and Lmax(60 K) / Lmax(20 K) match the table within
    5 %. The level does not: the table needs 7-35 % more friction than the single-pipe formula (open until FW 401)."""
    da, s, Da, lengths = TWIN_LMAX[dn]
    sigma = {}
    for K in (0, 20, 40, 60):
        pts, mem = straight(float(lengths[0]))
        model, res, sec, soil = run(pts, mem, twinCarriers(da / 1000, s / 1000, Da / 1000), Da / 1000, slip=RIGID_PLASTIC,
                                    element_length=0.25, states=lambda n: [heat(n, [130.0 - K, 130.0])])
        sigma[K] = maxAxial(res)
    d = {K: sigma[K] - sigma[0] for K in sigma}
    assert d[20] == pytest.approx(E * ALPHA * 10 / 1e6, rel=0.02)
    for K, L in zip((40, 60), lengths[1:]):
        assert (190 - d[K]) / (190 - d[20]) == pytest.approx(L / lengths[0], rel=0.05), (dn, K)


def test_twin_free_curvature_sign():
    """A free twin heated on one carrier curves away from it."""
    s = fe.section(twinCarriers())
    pts, mem = straight(10.0, 1)
    members = [{'id': 0, 'from': 0, 'to': 1, 'section': s, 'casing_d': 0.315, 't0': [10.0, 10.0],
                'soil': {'f_ax': 0.0, 'k_ax': 0.0, 'p_lat': 0.0, 'v_u': 0.0, 'p_up': 0.0, 'k_v': 0.0}}]
    model = fe.Model(fe.Mesh(pts, members, 1.0), fixed_points=[0])
    eps, kz, ky = model.elementLoads({0: [60.0, 10.0]}, {0: 0.0})
    #the hotter carrier is at +z: free curvature w'' < 0 (the ends bend down, away from it)
    assert ky[0] < 0


# ---------------------------------------------------------------- EN 13941-1 soil (change statics-en13941)
def test_friction_eq8_and_upward_resistance():
    """F = mu ((1+K0)/2 sigma_v pi Dc + G - gamma pi (Dc/2)^2) (eq. 8); Q = Gw + G + 2 S_F (eq. 40-42)."""
    G, Dc, cover = 300.0, 0.2, 0.8
    sl = fe.soil(cover, Dc, G, 0.4, 19.0, 32.5)
    z, k0, gamma = cover + Dc / 2, 1 - math.sin(math.radians(32.5)), 19000.0
    assert sl['f_ax'] == pytest.approx(0.4 * ((1 + k0) / 2 * gamma * z * math.pi * Dc + G - gamma * math.pi * (Dc / 2) ** 2))
    gw = (z * Dc - math.pi / 2 * (Dc / 2) ** 2) * gamma
    sf = 0.5 * gamma * z ** 2 * k0 * math.tan(math.radians(32.5))
    assert sl['p_up'] == pytest.approx(gw + G + 2 * sf)


def test_lateral_curve_eq14():
    """p/p_u = (v/v_u)/(0.15 + 0.85 v/v_u): 70 % of p_u at 0.259 v_u, p_u at v_u; PUR in series adds f/k1."""
    p_u, v_u = 10000.0, 0.02
    pts = fe.lateralCurve(p_u, v_u, 0.2)
    for v, f in pts[1:-1]:
        x = v / v_u
        assert f / p_u == pytest.approx(x / (0.15 + 0.85 * x), rel=1e-6)
    assert fe.soilDisplacement(0.7 * p_u, p_u, v_u) == pytest.approx(0.2593 * v_u, rel=1e-3)
    with_pur = fe.lateralCurve(p_u, v_u, 0.2, k_pur=1e6)
    assert with_pur[5][0] == pytest.approx(pts[5][0] + pts[5][1] / 1e6)


def test_twin_stress_split_annex_e():
    """EN 13941-1 E.6-E.8: restrained twin, flow and return differ by E alpha (Tf - Tr)/2 from the mean."""
    pts, mem = straight(600.0, 3)
    model, res, sec, soil = run(pts, mem, twinCarriers(), 0.315, states=lambda n: [heat(n, [120.0, 60.0])])
    hot, cold = res['states'][0]['elements'][300]['carriers']
    mean = -E * ALPHA * ((120 + 60) / 2 - 10)
    assert hot['sigma_ax'] / 1e6 == pytest.approx((mean - E * ALPHA * 30) / 1e6, rel=0.01)
    assert cold['sigma_ax'] / 1e6 == pytest.approx((mean + E * ALPHA * 30) / 1e6, rel=0.01)
