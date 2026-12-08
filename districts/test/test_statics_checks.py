"""Loads, laying methods, checks, pads and the isoplus tables of the pipe statics (change statics-steel-solver).
No DB, no QGIS."""
import math
import pytest

from districts.utility_functions import statics_catalog as cat
from districts.utility_functions import statics_checks as sc
from districts.utility_functions import statics_fe as fe


def params():
    return {k: v[0] for k, v in sc.SOLVER_PARAMETERS.items()}


def sources():
    return {k: v[3] for k, v in sc.SOLVER_PARAMETERS.items()}


# ---------------------------------------------------------------- loads
def test_simulation_above_design():
    loads = sc.pipeLoads(params(), {}, [1, 2], {(7, 1): 125.0, (7, 2): 60.0}, {}, 7)
    assert loads['temps'] == [125.0, 120.0]
    assert loads['temp_sources'] == ['simulation', 'parameter']
    assert loads['pressure'] == 16e5 and loads['pressure_source'] == 'parameter'


def test_no_results_and_section_override():
    loads = sc.pipeLoads(params(), {'design_temperature_c': 90, 'design_pressure_bar': None}, [1], {}, {}, 7)
    assert loads['temps'] == [90.0] and loads['temp_sources'] == ['section'] and not loads['simulated']


def test_simulated_pressure():
    loads = sc.pipeLoads(params(), {}, [1, 2], {}, {(3, 1): 18e5, (3, 2): 9e5}, 3)
    assert loads['pressure'] == 18e5 and loads['pressure_source'] == 'simulation'


# ---------------------------------------------------------------- laying methods
def test_stress_free_temperature():
    assert sc.stressFreeTemperature('conventional', 10, 130) == 10
    assert sc.stressFreeTemperature('cold', 10, 130) == 10
    assert sc.stressFreeTemperature('thermal_prestress', 10, 130) == 70           # PHB 12/2: mean temperature
    assert sc.stressFreeTemperature('one_time_compensator', 10, 130, 80) == 80
    assert sc.stressFreeTemperature('self_prestress', 10, 130) is None


def test_fictitious_preheat():
    assert sc.fictitiousPreheat(10, 130) == pytest.approx(50.0)                   # PHB 10/31


def test_laying_findings():
    p = params()
    rules = [r for r, _, _ in sc.layingFindings('cold', 90, False, p, None, False)]
    assert rules == ['cold_laying_too_hot']
    assert not sc.layingFindings('cold', 80, False, p, None, False)
    assert [r for r, _, _ in sc.layingFindings('cold', 75, True, p, None, False)] == ['cold_laying_too_hot']
    assert [r for r, _, _ in sc.layingFindings(None, 130, False, p, 95, False)] == ['legs_need_prestress']
    assert not sc.layingFindings(None, 130, False, p, 95, True)
    assert [r for r, _, _ in sc.layingFindings('self_prestress', 130, False, p, None, False)] == ['laying_method_unsupported']
    assert [r for r, _, _ in sc.layingFindings('warm', 130, False, p, None, False)] == ['laying_method_unknown']


def test_one_time_compensator():
    #DN 100 of PHB 7/2: 80 mm travel, 212 N/mm, 109.9 cm2
    travel, rate, area = cat.oneTimeCompensator(100)
    assert (travel, rate, area) == pytest.approx((0.080, 212000.0, 0.01099))
    #95 mm needed: half of 2 x 70 m restrained pipe from 10 to 106 degC
    needed = sc.compensatorTravel(11.3e-6, 98.0, 10.0, 95.5, 95.5)
    assert needed == pytest.approx(0.095, rel=0.01)
    rules = [r for r, _, _ in sc.compensatorFindings(needed, travel, True, 20, 20, False, True)]
    assert rules == ['compensator_travel']
    rules = [r for r, _, _ in sc.compensatorFindings(0.05, travel, False, 4, 20, True, False)]
    assert rules == ['compensator_not_restrained', 'compensator_straight_length', 'compensator_in_bend', 'compensator_stretch_ends']


# ---------------------------------------------------------------- checks
def test_verdict_only_with_a_confirmed_limit():
    p, s = params(), sources()
    ok = sc.check('pur_shear', 0.03, p, s, 'tau_pur_max_n7mm2')
    assert ok['verdict'] == 'pass' and ok['source'].startswith('EN 13941-1:2019+A1:2021 7.3.2')
    assert sc.check('pur_shear', 0.05, p, s, 'tau_pur_max_n7mm2')['verdict'] == 'fail'
    #a limit whose source is marked 'to be confirmed' gives no verdict, only the utilisation against Re
    s['tau_pur_max_n7mm2'] = sc.TO_CONFIRM + 'manufacturer'
    open_ = sc.check('pur_shear', 0.05, p, s, 'tau_pur_max_n7mm2', 0.1)
    assert open_['verdict'] == 'not confirmed' and open_['utilisation'] == pytest.approx(0.5)


def test_sources_name_the_edition():
    for key in ('friction_max', 'friction_min', 'axial_slip_m', 'gamma_m', 'gamma_pressure', 'gamma_temperature',
                'pur_compression_max_n7mm2', 'cushion_stress_max_kpa', 'e_pur_mpa'):
        assert sc.SOLVER_PARAMETERS[key][3].startswith('EN 13941-1:2019+A1:2021'), key
    assert not set(sc.OBSOLETE_PARAMETERS) & set(sc.SOLVER_PARAMETERS)


MAX_COVER = {  # DN: (da mm, s mm, Da standard mm, maximum cover m), PHB 9/12
    20: (26.9, 2.6, 90, 2.10), 50: (60.3, 3.2, 125, 3.40), 100: (114.3, 3.6, 200, 4.00), 200: (219.1, 4.5, 315, 4.80),
    300: (323.9, 5.6, 450, 4.90), 500: (508.0, 6.3, 710, 5.05)}


def _shearAtCover(da, s, Da, cover):
    carriers = [{'E': 211800e6, 'alpha': 11.3e-6, 'd_o': da / 1000, 'wall': s / 1000}]
    soil = fe.soil(cover, Da / 1000, fe.pipeWeight(carriers, Da / 1000), 0.40, 19.0, 32.5)
    return sc.purShear(soil['f_ax'], [da / 1000])


@pytest.mark.parametrize('dn', sorted(MAX_COVER))
def test_maximum_cover_by_pur_shear(dn):
    """PHB 9/12: the PUR shear at the steel pipe reaches 0.04 N/mm2 at the maximum cover (mu 0.40, 19 kN/m3,
    32.5 deg) within 3 %, with the friction of EN 13941-1 eq. (8)."""
    assert _shearAtCover(*MAX_COVER[dn]) == pytest.approx(0.04, rel=0.03)


def test_maximum_cover_dn1000_deviation():
    """DN 1000 is the row of PHB 9/12 that eq. (8) reproduces least: the displaced soil it subtracts grows with the
    casing (-6.5 %). Kept so a change of the formula shows up here."""
    assert _shearAtCover(1016.0, 11.0, 1200, 5.30) == pytest.approx(0.0374, rel=0.01)


def test_minimum_cover():
    #PHB 9/11: DN 200 single pipe under SLW 60: 0.50 m; DN 100 under SLW 12: 0.40 m; twin Dr-150 SLW 60: 0.60 m
    assert cat.minimumCover(200, False, 33.3) == 0.50
    assert cat.minimumCover(100, False, 6.7) == 0.40
    assert cat.minimumCover(150, True, 33.3) == 0.60
    assert cat.minimumCover(250, True, 33.3) is None
    r = sc.minimumCoverCheck(0.45, 0.2191, False, 33.3)
    assert r['verdict'] == 'fail' and r['limit'] == 0.50 and r['source'] == cat.SOURCE_MIN_COVER


def test_nominal_diameter():
    assert cat.nominalDiameter(0.1143) == 100
    assert cat.nominalDiameter(0.1150) == 100
    assert cat.nominalDiameter(0.120) is None


# ---------------------------------------------------------------- pads
def test_pad_curve():
    assert cat.padStrain(0.045) == pytest.approx(0.25)
    assert cat.padStrain(0.110) == pytest.approx(0.50)
    assert cat.padStrain(0.0775) == pytest.approx(0.375)


def test_pad_thickness_and_pieces():
    p = params()
    assert sc.padThickness(0.019, p) == pytest.approx(0.040)       # 50 % of 40 mm
    assert sc.padThickness(0.050, p) == pytest.approx(0.120)       # 100 mm needed -> three layers
    run = sc.padRuns([0.0, 0.5, 1.0, 1.5, 2.0, 2.5], [0.05, 0.04, 0.03, 0.025, 0.01, 0.0], 0.02, p)
    assert run == pytest.approx((0.0, 2.0, 0.120))
    assert sc.padRuns([0.0, 1.0], [0.01, 0.0], 0.02, p) is None


# ---------------------------------------------------------------- EN 13941-1 (change statics-en13941)
def test_soil_pressure_coefficient():
    """Figure 10 read at the grid; between curves and points linear."""
    assert cat.soilPressureCoefficient(30, 5) == pytest.approx(9.7)
    assert cat.soilPressureCoefficient(32.5, 5) == pytest.approx((9.7 + 15.0) / 2)
    assert cat.soilPressureCoefficient(35, 25) == pytest.approx(24.0)        # beyond the chart: last value


def test_ultimate_lateral_displacement():
    """Table 12: v_u in % of Z by casing diameter."""
    assert cat.ultimateLateralDisplacement(1.0, 0.075, False) == pytest.approx(0.045)
    assert cat.ultimateLateralDisplacement(1.0, 0.120, True) == pytest.approx(0.020)
    assert cat.ultimateLateralDisplacement(2.0, 0.500, True) == pytest.approx(0.030)
    assert cat.ultimateLateralDisplacement(1.0, 0.210, False) == pytest.approx(0.025)


def test_steel_properties():
    """EN 13941-1 eq. (1)-(3); R_p0.2 of P235GH with R_e(20) up to 50 degC."""
    assert sc.steelYoungsModulus(130) == pytest.approx((21.4 - 130 / 175) * 1e4)
    assert sc.steelThermalExpansion(130) == pytest.approx((11.4 + 130 / 129) * 1e-6)
    assert sc.proofStrength('P235GH', 40, 235, 360)[0] == pytest.approx(235)
    assert sc.proofStrength('P235GH', 130, 235, 360)[0] == pytest.approx(198 + (187 - 198) * 0.6)
    assert sc.proofStrength('P235TR1', 130, 235, 360)[0] == pytest.approx(360 * 590 / 1400)
    assert sc.proofStrength('S355', 100, 235, 600)[0] == pytest.approx(235)           # never above R_e(20)


def test_a1_resulting_limit():
    """Table 17 A1: 1.5 sigma_d up to sigma_m = 0.67 sigma_d, then 2.5 sigma_d - 1.5 sigma_m."""
    sd = 191.4 / 1.1
    assert sc.resultingLimit(sd, 50) == pytest.approx(1.5 * sd)
    assert sc.resultingLimit(sd, 0.8 * sd) == pytest.approx(2.5 * sd - 1.2 * sd)
    chk = sc.limitCheck('a1_resulting', 280.0, sc.resultingLimit(sd, 30), 'EN')
    assert chk['verdict'] == 'fail'


def test_ratcheting_and_local_buckling():
    """Table 17 A2 (eq. 79) and C1."""
    e = sc.steelYoungsModulus(130)
    assert sc.ratchetingStrain(191.4, e, 0.0) == pytest.approx(191.4 / e * 1.7)
    uniform, rng = sc.localBucklingStrains(0.0036, (0.1143 - 0.0036) / 2)
    assert rng == 0.0016 and uniform == pytest.approx(0.5 * (0.25 * 0.0036 / 0.05535 - 0.0025))
    assert sc.localBucklingStrains(0.0063, 0.25)[1] == pytest.approx((4.58 * 0.0063 / 0.25 + 0.003) / 100)


def test_global_buckling_critical_force():
    """EN 13941-1 eq. (37), (38)."""
    ei, q = 4.0e5, 8000.0
    l_cr = (math.pi ** 4 * ei / (100 * q)) ** (1 / 3)
    assert sc.criticalForce(ei, q, 1.1) == pytest.approx((math.pi ** 2 * ei / l_cr ** 2 + q * l_cr * 200 / math.pi ** 2) / 1.1)


def test_project_class_and_kink_angle():
    """Figure 1 and Table 7."""
    assert sc.projectClass(180, 191, 15) == 'A'
    assert sc.projectClass(250, 191, 15) == 'B'
    assert sc.projectClass(340, 191, 15) == 'C'
    assert sc.projectClass(100, 191, 30) == 'C'
    assert cat.maxAngularDeviation(150) == 4.0 and cat.maxAngularDeviation(230) == 1.0
    assert cat.maxAngularDeviation(300) == 0.0
    assert sc.kinkAngleCheck(3.0, 230)['verdict'] == 'fail' and sc.kinkAngleCheck(0.8, 230)['verdict'] == 'pass'
