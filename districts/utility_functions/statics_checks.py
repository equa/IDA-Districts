#loads, laying methods, checks and pads of the statics of rigid steel pipes (change statics-steel-solver); pure
#functions on plain values, no QGIS, no DB
import math

from . import statics_catalog as cat

TO_CONFIRM = 'to be confirmed: '
EN = cat.EN
FLEX = cat.FLEX
#key: (default or None, unit, description, source); None = no default, the check gives utilisation only
SOLVER_PARAMETERS = {
    'design_temperature_c': (120.0, 'degC', 'design temperature of the pipes', 'EN 253 continuous limit'),
    'design_pressure_bar': (16.0, 'bar', 'design pressure of the pipes', 'project choice'),
    'laying_temperature_c': (10.0, 'degC', 'laying temperature, lowest temperature of the cycle', 'isoplus PHB 10/31 example'),
    'soil_unit_weight_kn_m3': (19.0, 'kN/m3', 'unit weight of the soil', 'isoplus PHB 9/12, 12/4; ' + EN + ' Table B.1'),
    'friction_angle_deg': (32.5, 'deg', "effective internal friction angle of the soil phi'", 'isoplus PHB 9/12, 12/4; ' + EN + ' Table B.1'),
    'friction_max': (0.40, '-', 'upper friction coefficient casing/soil (stresses, forces)', EN + ' Table 11 (normal movement)'),
    'friction_min': (0.20, '-', 'lower friction coefficient casing/soil (displacements, legs, pads)', EN + ' Table 11 (expansion facilities)'),
    'axial_slip_m': (0.001, 'm', 'axial displacement at which the friction is fully mobilised (1 to 3 mm)', EN + ' 6.5.3.1'),
    'sand_dense_upper': (1.0, '-', 'upper friction case: 1 = dense sand, 0 = loose sand for v_u', EN + ' Table 12'),
    'sand_dense_lower': (0.0, '-', 'lower friction case: 1 = dense sand, 0 = loose sand for v_u', EN + ' Table 12'),
    'e_pur_mpa': (6.5, 'MPa', 'Young modulus of the PUR foam (long term, 140 degC)', EN + ' 5.3'),
    'traffic_load_kn_m2': (33.3, 'kN/m2', 'traffic area load for the minimum cover', 'isoplus PHB 9/11 (SLW 60)'),
    'gamma_m': (1.1, '-', 'partial factor of the steel (yielding)', EN + ' Table 17'),
    'gamma_s': (1.1, '-', 'safety factor against global (upheaval) buckling', EN + ' 6.5.9.2.2'),
    'gamma_pressure': (1.25, '-', 'load factor of the operating pressure', EN + ' Table 9 (LC2-4)'),
    'gamma_temperature': (1.2, '-', 'load factor of start-up/shut-down temperature cycles', EN + ' Table 9 (LC3)'),
    'fatigue_service_life_a': (30.0, 'a', 'service life of the fatigue check (Table 14: 30 or 50 years)', EN + ' 4.2, Table 14'),
    'tee_type': (0.0, '-', 'type of the T-pieces that have no type at a point override', EN + ' Table C.4'),
    #assumptions of the project (change statics-assumptions); choices stored as numbers like tee_type
    'laying_method': (1.0, '-', 'laying method of the sections that have none at a section override', 'project choice'),
    'fatigue_operation': (0.0, '-', 'operation without simulation results: the end of the range of Table 14',
                          EN + ' 6.7.2, Table 14 Note 1'),
    'building_ends': (1.0, '-', 'line ends at customers and energy plants: held or free', 'project choice'),
    'end_max_movement_mm': (None, 'mm', 'largest movement of a free line end at a building',
                            TO_CONFIRM + "manufacturer's house entry"),
    'steel_rm_n7mm2': (360.0, 'N/mm2', 'tensile strength of steels without elevated values, eq. (1)', 'P235GH minimum, EN 10216-2/10217-2'),
    'tau_pur_max_n7mm2': (0.04, 'N/mm2', 'allowed axial shear stress of the PUR foam at the steel pipe', EN + ' 7.3.2 (EN 253, 140 degC aged, gamma_m 2); isoplus PHB 9/12'),
    'pur_compression_max_n7mm2': (0.15, 'N/mm2', 'allowed compressive stress of the PUR foam at the steel pipe', EN + ' 7.3.1'),
    'cushion_stress_max_kpa': (200.0, 'kPa', 'allowed compressive stress of an expansion cushion', EN + ' 5.6.3'),
    'pressure_max_bar': (25.0, 'bar', 'nominal pressure of the rigid system', 'isoplus PHB 12/4'),
    'cold_laying_max_single_c': (85.0, 'degC', 'highest temperature of cold laying without length limit, single pipe', 'isoplus PHB 12/2'),
    'cold_laying_max_twin_c': (70.0, 'degC', 'highest temperature of cold laying without length limit, twin pipe', 'isoplus PHB 12/2'),
    'movement_prestress_mm': (80.0, 'mm', 'leg movement above which the legs must be prestressed', 'isoplus PHB 12/4'),
    'pad_layer_mm': (40.0, 'mm', 'thickness of one pad layer', 'isoplus PHB 7/8'),
    'pad_piece_m': (1.0, 'm', 'length of one pad piece', 'isoplus PHB 7/8'),
    'pad_max_thickness_mm': (120.0, 'mm', 'largest pad thickness (casing at most 60 degC)', 'isoplus PHB 12/4; ' + EN + ' 5.6.4'),
    'pad_max_compression': (0.5, '-', 'largest pad compression', 'isoplus PHB 7/9 (curve ends at 50 %)'),
    #flexible and plastic pipes (change statics-plastic-flexible)
    'transition_max_movement_mm': (None, 'mm', 'largest movement of a rigid end at a transition to a flexible pipe',
                                   TO_CONFIRM + 'isoplus ' + FLEX + ' 3.7 p. 12 (statically neutral point, no value)'),
    'transition_min_rigid_m': (2.5, 'm', 'shortest rigid piece between a tee and a transition on its branch', 'isoplus ' + FLEX + ' 3.7 p. 12'),
    'flex_free_end_angle_deg': (30.0, 'deg', 'bend deflection that ends a straight run of a flexible metal pipe', 'plugin assumption'),
    'element_length_m': (1.0, 'm', 'largest FE element length', 'solver'),
    'load_increment_k': (10.0, 'K', 'largest temperature increment of a load step', 'solver'),
    'max_iterations': (50.0, '-', 'largest number of iterations per increment', 'solver'),
}

#(value, source) of earlier plugin versions; a row still holding one of them takes the current default
REPLACED_DEFAULTS = {
    'friction_max': [(0.40, 'fit to isoplus PHB 12/4')],
    'friction_min': [(0.20, TO_CONFIRM + 'FW 401')],
    'axial_slip_m': [(0.002, TO_CONFIRM + 'EN 13941'), (0.0005, TO_CONFIRM + 'EN 13941')],
    'soil_unit_weight_kn_m3': [(19.0, 'isoplus PHB 9/12, 12/4')],
    'friction_angle_deg': [(32.5, 'isoplus PHB 9/12, 12/4')],
    'tau_pur_max_n7mm2': [(0.04, 'isoplus PHB 9/12')],
    'pad_max_thickness_mm': [(120.0, 'isoplus PHB 12/4')],
}
#replaced by the formulas of EN 13941-1 (change statics-en13941); deleted from projects at the upgrade
OBSOLETE_PARAMETERS = ('stress_range_allow_n7mm2', 'hoop_stress_allow_n7mm2', 'buckling_safety', 'lateral_slip_m',
                       'sigma_ax_allow_n7mm2')
#T-piece types of EN 13941-1 Table C.4 in the order of the parameter tee_type (stored as 0, 1, 2; shown as a dropdown)
TEE_PIECE_TYPES = ('welded', 'forged', 'drawn_collar')
LAYING_METHODS = ('cold', 'conventional', 'thermal_prestress', 'one_time_compensator', 'self_prestress')
#methods a project can choose, in the order of the parameter laying_method; the others need points or are not calculated
PROJECT_LAYING_METHODS = LAYING_METHODS[:3]
#operation of Table 14 Note 1 in the order of the parameter fatigue_operation; building ends in that of building_ends
OPERATIONS = ('fluctuating', 'continuous')
BUILDING_ENDS = ('free', 'held')
SOURCE_PARAMETER, SOURCE_SECTION, SOURCE_SIMULATION = 'parameter', 'section', 'simulation'


def _choice(params, key, count):
    value = params.get(key)
    default = int(SOLVER_PARAMETERS[key][0] or 0)
    index = default if value is None else int(round(float(value)))
    return index if 0 <= index < count else default


def projectLayingMethod(params):
    """Laying method of the sections without an override (parameter laying_method; conventional when unknown)."""
    return PROJECT_LAYING_METHODS[_choice(params, 'laying_method', len(PROJECT_LAYING_METHODS))]


def continuousOperation(params):
    """True for the operation 'continuous or low temperature' (parameter fatigue_operation)."""
    return _choice(params, 'fatigue_operation', len(OPERATIONS)) == 1


def buildingEndsHeld(params):
    """True when the line ends at buildings are held (parameter building_ends)."""
    return _choice(params, 'building_ends', len(BUILDING_ENDS)) == 1


def endHeld(building_end, override_kind, held_default):
    """Whether a route point is fixed: a fixed_point override holds any point, free_end frees a building end, else a
    building end follows the project."""
    if override_kind == 'fixed_point':
        return True
    if not building_end or override_kind == 'free_end':
        return False
    return bool(held_default)


def teePieceType(params, override=None):
    """T-piece type of a junction: the tee_type of its point override, else the parameter tee_type (0, 1, 2), else
    the directly welded T-piece."""
    if override in TEE_PIECE_TYPES:
        return override
    value = params.get('tee_type')
    index = int(round(value)) if value is not None else 0
    return TEE_PIECE_TYPES[index] if 0 <= index < len(TEE_PIECE_TYPES) else TEE_PIECE_TYPES[0]


def confirmed(params, sources, key):
    """True when the limit has a value and its source is not 'to be confirmed'."""
    return params.get(key) is not None and not (sources.get(key) or '').startswith(TO_CONFIRM)


def sectionValue(override, column, params, key):
    """(value, source) of a section override column, else the parameter."""
    if override and override.get(column) is not None:
        return float(override[column]), SOURCE_SECTION
    return params.get(key), SOURCE_PARAMETER


# ---------------------------------------------------------------- loads (D2)
def pipeLoads(params, override, sequences, sim_temp, sim_pressure, line_id):
    """Temperature per carrier and pressure of a pipe row with their sources: the higher of the design value and
    the simulated maximum. sim_temp / sim_pressure: {(line id, sequence): max} (degC, Pa)."""
    t_design, t_src = sectionValue(override, 'design_temperature_c', params, 'design_temperature_c')
    p_design, p_src = sectionValue(override, 'design_pressure_bar', params, 'design_pressure_bar')
    temps, t_sources = [], []
    for seq in sequences:
        sim = sim_temp.get((line_id, seq))
        if sim is not None and sim > t_design:
            temps.append(sim)
            t_sources.append(SOURCE_SIMULATION)
        else:
            temps.append(t_design)
            t_sources.append(t_src)
    p = p_design * 1e5
    p_source = p_src
    sims = [sim_pressure.get((line_id, s)) for s in sequences]
    sims = [s for s in sims if s is not None]
    if sims and max(sims) > p:
        p, p_source = max(sims), SOURCE_SIMULATION
    return {'temps': temps, 'temp_sources': t_sources, 'pressure': p, 'pressure_source': p_source,
            'simulated': any(s == SOURCE_SIMULATION for s in t_sources) or bool(sims)}


# ---------------------------------------------------------------- laying methods (D6)
def stressFreeTemperature(method, t_laying, t_design, t_preheat=None):
    """Temperature at which the section is stress-free; None for a method that is not calculated."""
    if method in (None, '', 'cold', 'conventional'):
        return t_laying
    if method in ('thermal_prestress', 'one_time_compensator'):
        return t_preheat if t_preheat is not None else (t_laying + t_design) / 2.0
    return None


def fictitiousPreheat(t_laying, t_operating):
    """VTf = T_E + (T_B - T_E) / 3 for prestressed legs and pads (isoplus PHB 10/31)."""
    return t_laying + (t_operating - t_laying) / 3.0


def layingFindings(method, t_max, twin, params, leg_movement_mm, prestressed_legs):
    """Findings of the laying method of one section: unknown or unsupported method, cold laying too hot, movement
    that needs prestressed legs."""
    out = []
    if method not in (None, '') and method not in LAYING_METHODS:
        out.append(('laying_method_unknown', 'error', {'method': method}))
    elif method == 'self_prestress':
        out.append(('laying_method_unsupported', 'error', {'method': method}))
    if method == 'cold':
        key = 'cold_laying_max_twin_c' if twin else 'cold_laying_max_single_c'
        if params.get(key) is not None and t_max > params[key]:
            out.append(('cold_laying_too_hot', 'error', {'value': t_max, 'limit': params[key], 'key': key}))
    if (leg_movement_mm is not None and not prestressed_legs and params.get('movement_prestress_mm') is not None
            and leg_movement_mm > params['movement_prestress_mm']):
        out.append(('legs_need_prestress', 'warning', {'value': leg_movement_mm, 'limit': params['movement_prestress_mm']}))
    return out


def endMovement(axial_mm, lateral_mm, limit, source):
    """Check end_movement of a free line end at a building: the larger of its axial and lateral movement; no verdict
    while the limit is not set or its source is 'to be confirmed'."""
    value = max(abs(axial_mm or 0.0), abs(lateral_mm or 0.0))
    if limit is None or not source or source.startswith(TO_CONFIRM):
        return {'rule': 'end_movement', 'value': value, 'limit': limit, 'source': source, 'utilisation': None,
                'verdict': 'not confirmed'}
    return limitCheck('end_movement', value, limit, source)


def compensatorTravel(alpha, t_preheat, t_laying, length_left, length_right):
    """Travel a one-time compensator takes until the preheating temperature: the free expansion of half of the
    restrained pipe on each side."""
    return alpha * (t_preheat - t_laying) * (length_left + length_right) / 2.0


def compensatorFindings(travel_m, max_travel_m, in_restrained_zone, straight_left, straight_right, in_bend, ends_ok):
    out = []
    if max_travel_m is not None and travel_m > max_travel_m:
        out.append(('compensator_travel', 'error', {'value': travel_m * 1000, 'limit': max_travel_m * 1000}))
    if not in_restrained_zone:
        out.append(('compensator_not_restrained', 'error', {}))
    if min(straight_left, straight_right) < 6.0:
        out.append(('compensator_straight_length', 'error', {'value': min(straight_left, straight_right), 'limit': 6.0}))
    if in_bend:
        out.append(('compensator_in_bend', 'error', {}))
    if not ends_ok:
        out.append(('compensator_stretch_ends', 'error', {}))
    return out


# ---------------------------------------------------------------- checks (D9)
def utilisation(value, limit):
    return abs(value) / limit if limit else None


def check(rule, value, params, sources, key, yield_strength=None, limit=None, limit_source=None):
    """A check result: verdict when the limit has a confirmed source, otherwise utilisation against Re.
    limit/limit_source override the parameter (e.g. the series' allowed axial stress)."""
    if limit is None:
        limit = params.get(key)
        limit_source = sources.get(key)
        ok_source = confirmed(params, sources, key)
    else:
        ok_source = bool(limit_source) and not limit_source.startswith(TO_CONFIRM)
    if limit is not None and ok_source:
        u = utilisation(value, limit)
        return {'rule': rule, 'value': value, 'limit': limit, 'source': limit_source, 'utilisation': u,
                'verdict': 'pass' if u <= 1.0 + 1e-9 else 'fail'}
    u = utilisation(value, yield_strength) if yield_strength else None
    return {'rule': rule, 'value': value, 'limit': limit, 'source': limit_source or sources.get(key), 'utilisation': u,
            'verdict': 'not confirmed'}


def purShear(friction_n_m, steel_outer_diameters):
    """Shear stress of the PUR foam at the steel pipe(s) from the axial friction, N/mm2. The inner interface governs:
    with it the maximum cover of isoplus PHB 9/12 is reproduced, with the casing it is not."""
    return friction_n_m / (math.pi * sum(steel_outer_diameters)) / 1e6


def minimumCoverCheck(cover, d_outer_m, twin, traffic_load):
    """Check of the minimum cover of PHB 9/11; None when the DN is outside the table."""
    limit = cat.minimumCover(cat.nominalDiameter(d_outer_m), twin, traffic_load)
    if limit is None:
        return None
    return {'rule': 'cover_minimum', 'value': cover, 'limit': limit, 'source': cat.SOURCE_MIN_COVER,
            'utilisation': limit / cover if cover > 0 else None, 'verdict': 'pass' if cover >= limit - 1e-9 else 'fail'}


# ---------------------------------------------------------------- pads (D8)
def padThickness(movement_m, params):
    """Pad thickness (m) for a lateral movement: layers until the compression stays within the maximum."""
    layer = params['pad_layer_mm'] / 1000.0
    need = abs(movement_m) / params['pad_max_compression']
    return layer * max(1, math.ceil(need / layer - 1e-9))


def padRuns(positions, movements, threshold, params):
    """Pads along one leg: positions (m along the leg, ascending) with lateral movements; the stretch where the
    movement exceeds the threshold, in whole pieces, with the thickness for its largest movement. Returns
    (start m, length m, thickness m) or None."""
    over = [(s, abs(m)) for s, m in zip(positions, movements) if abs(m) > threshold]
    if not over:
        return None
    piece = params['pad_piece_m']
    start, end = min(s for s, _ in over), max(s for s, _ in over)
    length = piece * max(1, math.ceil((end - start) / piece - 1e-9))
    return start, length, padThickness(max(m for _, m in over), params)


# ---------------------------------------------------------------- EN 13941-1 steel and limit states
def steelYoungsModulus(t_c):
    """E(T) in N/mm2, EN 13941-1 eq. (2), non-alloy and low-alloy steel up to 140 degC."""
    return (21.4 - t_c / 175.0) * 1e4


def steelThermalExpansion(t_c):
    """alpha(T) in 1/K, EN 13941-1 eq. (3)."""
    return (11.4 + t_c / 129.0) * 1e-6


def proofStrength(material_name, t_c, yield_20, rm):
    """(R_p0.2(T) in N/mm2, source): the P235GH table for a material named P235GH (5.2.3.1), else eq. (1)
    R_m (720 - T)/1400 (5.2.3.2), never above the yield strength at 20 degC."""
    if material_name and 'P235GH' in material_name.upper():
        return cat.proofStrengthP235GH(t_c), cat.SOURCE_RP02
    value = rm * (720.0 - t_c) / 1400.0
    if t_c <= 50.0 and yield_20:
        value = yield_20
    if yield_20:
        value = min(value, yield_20)
    return value, EN + ' 5.2.3.2 eq. (1)'


def resultingLimit(sigma_d, sigma_jm):
    """A1 limit of the resulting equivalent stress (Table 17, eq. 76, 77)."""
    if sigma_jm <= 0.67 * sigma_d:
        return 1.5 * sigma_d
    return 2.5 * sigma_d - 1.5 * sigma_jm


def ratchetingStrain(rp_t, e_t, sigma_p):
    """A2 largest axial strain alpha dT of a restrained section (eq. 79, gamma 0.7)."""
    r = (sigma_p / rp_t) ** 2 if rp_t else 0.0
    return rp_t / e_t * (math.sqrt(max(0.0, 1 - 0.75 * r)) + math.sqrt(max(0.0, 0.49 - 0.75 * r)))


def localBucklingStrains(wall, r_m):
    """C1: (largest uniform strain, largest strain range) of Table 17."""
    uniform = 0.5 * (0.25 * wall / r_m - 0.0025)
    rng = 0.0016 if r_m / wall <= 28.7 else (4.58 * wall / r_m + 0.003) / 100.0
    return uniform, rng


def criticalForce(ei, q, gamma_s):
    """C2 N_cr (N) of a buried pipe with upward resistance q (N/m), eq. (37), (38)."""
    if q <= 0:
        return 0.0
    l_cr = (math.pi ** 4 * ei / (100.0 * q)) ** (1.0 / 3.0)
    return (math.pi ** 2 * ei / l_cr ** 2 + q * l_cr * 200.0 / math.pi ** 2) / gamma_s


def projectClass(delta_sigma, re_t, r_over_t):
    """Project class of Figure 1 (4.4.2)."""
    if r_over_t > 28.7:
        return 'C'
    if delta_sigma <= re_t:
        return 'A'
    return 'B' if delta_sigma <= 330.0 else 'C'


def kinkAngleCheck(angle_deg, delta_sigma):
    """Small angular deviation against Table 7."""
    allowed = cat.maxAngularDeviation(delta_sigma)
    ok = angle_deg <= allowed + 1e-9
    return {'rule': 'kink_angle', 'value': angle_deg, 'limit': allowed, 'source': cat.SOURCE_TABLE7,
            #no utilisation where Table 7 allows no deviation at all (JSON has no infinity)
            'utilisation': angle_deg / allowed if allowed > 0 else None, 'verdict': 'pass' if ok else 'fail'}


def limitCheck(rule, value, limit, source):
    """A check whose limit follows from the standard's formulas."""
    u = abs(value) / limit if limit else None
    return {'rule': rule, 'value': value, 'limit': limit, 'source': source, 'utilisation': u,
            'verdict': 'pass' if u is not None and u <= 1.0 + 1e-9 else 'fail'}
