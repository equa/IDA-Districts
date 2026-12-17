#calculation of the rigid steel pipes of a version's statics model (change statics-steel-solver): read the model and
#the results of the simulation, build the FE problem, solve each part, check, write the result tables
import json
import math
import re
import time
from collections import OrderedDict
from typing import Any, Optional

import numpy as np

from . import statics_catalog as cat
from . import statics_checks as sc
from . import statics_db as sdb
from . import statics_fatigue as sf
from . import statics_fe as fe
from . import statics_flexible as sx
from . import statics_model as sm

TEE_TYPES = ('tee', 'cross', 'y_connector')


class Refused(Exception):
    """The calculation cannot start (model missing or out of date); the text says why."""


# ---------------------------------------------------------------- inputs
def simulatedMaxima(cur, schema, var, minimum=False):
    """{(line id, sequence): maximum (or minimum)} over all times and segments of line_s_<var>$<seq>, including the
    tables of a period run (<table>_period<k>); temperature as is, pressure as absolute value."""
    cur.execute("""SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name LIKE %s;""",
                (schema, 'line\\_s\\_{}$%'.format(var)))
    out = {}
    pick = min if minimum else max
    for row in cur.fetchall():
        m = re.match(r'line_s_{}\$(\d+)(_period\d+)?$'.format(var), row['table_name'])
        if not m:
            continue
        seq = int(m.group(1))
        value = '"${}"'.format(var) if var == 'temp' else 'abs("${}")'.format(var)
        agg = '{}({})'.format('min' if minimum else 'max', value)
        cur.execute('SELECT fid, {} AS v FROM "{}"."{}" GROUP BY fid;'.format(agg, schema, row['table_name']))  # nosec B608
        for r in cur.fetchall():
            if r['v'] is not None:
                key = (r['fid'], seq)
                out[key] = pick(out[key], float(r['v'])) if key in out else float(r['v'])
    return out


def _seriesCycles(cur, schema, table):
    """{(line id, segment): (equivalent full cycles at 110 K, simulated hours)} of one temperature table."""
    cur.execute("""SELECT fid, segment, array_agg("$temp" ORDER BY time) AS v,
        extract(epoch FROM max(time) - min(time)) / 3600.0 AS span, count(*) AS n
        FROM "{}"."{}" GROUP BY fid, segment;""".format(schema, table))  # nosec B608
    out = {}
    for r in cur.fetchall():
        n = int(r['n'])
        if n < 2 or not r['span']:
            continue
        #n samples cover n steps of span/(n-1) hours
        out[(r['fid'], r['segment'])] = (sf.equivalentCycles([float(x) for x in r['v'] if x is not None]),
                                         float(r['span']) * n / (n - 1))
    return out


def simulatedCycles(cur, schema, periods=None):
    """{(line id, sequence): equivalent full cycles per year} from line_s_temp$<seq> (EN 13941-1 eq. 70): the annual
    tables when they exist, else the period weeks (<table>_period<k>) weighted by periods.json (equal weights
    without it); the segment with the most cycles governs."""
    cur.execute("""SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name LIKE %s;""",
                (schema, 'line\\_s\\_temp$%'))
    annual, weekly = {}, {}
    for row in cur.fetchall():
        m = re.match(r'line_s_temp\$(\d+)(?:_period(\d+))?$', row['table_name'])
        if not m:
            continue
        if m.group(2) is None:
            annual[int(m.group(1))] = row['table_name']
        else:
            weekly.setdefault(int(m.group(1)), {})[int(m.group(2))] = row['table_name']
    week_weight = {}
    for k, _h, w in (periods or {}).get('hours') or []:
        week_weight[int(k)] = week_weight.get(int(k), 0.0) + float(w)
    out = {}
    for seq in set(annual) | set(weekly):
        per_segment: dict = {}
        if seq in annual:
            for key, (n0, hours) in _seriesCycles(cur, schema, annual[seq]).items():
                per_segment.setdefault(key, []).append((n0, hours, 8760.0))
        else:
            weeks = weekly[seq]
            for k, table in weeks.items():
                for key, (n0, hours) in _seriesCycles(cur, schema, table).items():
                    weight = week_weight.get(k, 8760.0 / len(weeks))
                    per_segment.setdefault(key, []).append((n0, hours, weight))
        for (fid, _seg), counts in per_segment.items():
            key = (fid, seq)
            out[key] = max(out.get(key, 0.0), sf.cyclesPerYear(counts))
    return out


def temperatureSamples(cur, schema, line_ids, periods=None):
    """{(line id, sequence): {segment: [(values, hours, weight)]}} of the given lines from line_s_temp$<seq>: the annual
    tables when they exist, else the period weeks weighted like simulatedCycles (change statics-plastic-flexible)."""
    out: dict = {}
    if not line_ids:
        return out
    cur.execute("""SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name LIKE %s;""",
                (schema, 'line\\_s\\_temp$%'))
    annual, weekly = {}, {}
    for row in cur.fetchall():
        m = re.match(r'line_s_temp\$(\d+)(?:_period(\d+))?$', row['table_name'])
        if m and m.group(2) is None:
            annual[int(m.group(1))] = row['table_name']
        elif m:
            weekly.setdefault(int(m.group(1)), {})[int(m.group(2))] = row['table_name']
    week_weight: dict = {}
    for k, _h, w in (periods or {}).get('hours') or []:
        week_weight[int(k)] = week_weight.get(int(k), 0.0) + float(w)
    tables = []
    for seq in set(annual) | set(weekly):
        if seq in annual:
            tables.append((seq, annual[seq], None))
        else:
            weeks = weekly[seq]
            tables.extend((seq, t, week_weight.get(k, 8760.0 / len(weeks))) for k, t in weeks.items())
    for seq, table, weight in tables:
        cur.execute("""SELECT fid, segment, array_agg("$temp" ORDER BY time) AS v,
            extract(epoch FROM max(time) - min(time)) / 3600.0 AS span, count(*) AS n
            FROM "{}"."{}" WHERE fid = ANY(%s) GROUP BY fid, segment;""".format(schema, table), (list(line_ids),))  # nosec B608
        for r in cur.fetchall():
            n = int(r['n'])
            if n < 2 or not r['span']:
                continue
            hours = float(r['span']) * n / (n - 1)
            out.setdefault((r['fid'], seq), {}).setdefault(r['segment'], []).append(
                (r['v'], hours, 8760.0 if weight is None else weight))
    return out


def readInputs(cur, schema, periods=None):
    """Everything the calculation needs, as plain dicts. Raises Refused when the model is not current. periods: the
    content of periods.json (week weights of a period run) or None."""
    state = sdb.modelState(cur, schema)
    if state != sdb.STATE_CURRENT:
        raise Refused(state)
    params, sources = sdb.readParameters(cur, with_sources=True)
    cur.execute("""SELECT id, ST_X(geom) AS x, ST_Y(geom) AS y, ST_Z(geom) AS z, kind, junction_type, angle_deg, bend_class,
        radius_m, override_kind, line_ids, {} FROM "{}".statics_model_nodes;""".format(', '.join(sdb.POINT_OVERRIDE_COLUMNS), schema))  # nosec B608
    nodes = {r['id']: r for r in cur.fetchall()}
    building_lines = buildingLines(cur, schema)
    for n in nodes.values():
        n['building_end'] = n['kind'] == 'end' and bool(building_lines.intersection(n['line_ids'] or ()))
    cur.execute("""SELECT id, line_id, node_from, node_to, length_m, line_type, {} FROM "{}".statics_model_sections;""".format(
        ', '.join(sdb.SECTION_OVERRIDE_COLUMNS), schema))  # nosec B608
    sections = {r['id']: r for r in cur.fetchall()}
    cur.execute("""SELECT id, section_id, line_id, sequences, pipe_ids, twin, system_type, series_id, d_inner_m, d_outer_m,
        wall_m, casing_d_m, cover_m, x_m, y_m FROM "{}".statics_model_pipes ORDER BY id;""".format(schema))  # nosec B608
    pipes = cur.fetchall()
    cur.execute("""SELECT p.id, m.youngs_modulus_n7mm2 AS e, m.thermal_expansion_17kelvin AS alpha, m.yield_strength_n7mm2 AS re,
        m.poissons_ratio AS nu, m.density_kg7m3 AS rho, m.name AS material
        FROM public.pipes p
        JOIN public.pipe_layers pl ON pl.pipe_construction_id = p.pipe_construction_id
        JOIN public.materials m ON m.id = pl.materialid
        WHERE pl.sequence = (SELECT min(sequence) FROM public.pipe_layers WHERE pipe_construction_id = p.pipe_construction_id);""")
    materials = {r['id']: r for r in cur.fetchall()}
    cur.execute("""SELECT id, sigma_ax_max_n7mm2 FROM public.pipe_series;""")
    series = {r['id']: r['sigma_ax_max_n7mm2'] for r in cur.fetchall()}
    cur.execute("""SELECT l.id AS lid, bp.sequence, bp.x, bp.y FROM "{}".lines l
        JOIN public.bundle_pipes bp ON bp.pipe_bundle_type_id = l.pipe_bundle_type_id;""".format(schema))  # nosec B608
    positions = {(r['lid'], r['sequence']): (float(r['x'] or 0), float(r['y'] or 0)) for r in cur.fetchall()}
    cur.execute("""SELECT id, type FROM public.line_types;""")
    line_types = {r['id']: r['type'] for r in cur.fetchall()}
    start = time.perf_counter()
    cycles = simulatedCycles(cur, schema, periods)
    return {'params': params, 'sources': sources, 'nodes': nodes, 'sections': sections, 'pipes': pipes,
            'materials': materials, 'series': series, 'positions': positions,
            'sim_temp': simulatedMaxima(cur, schema, 'temp'), 'sim_p': simulatedMaxima(cur, schema, 'p'),
            'sim_p_min': simulatedMaxima(cur, schema, 'p', minimum=True), 'sim_cycles': cycles,
            'line_types': line_types, 'cycles_s': time.perf_counter() - start, **flexibleInputs(cur, schema, pipes, periods)}


def buildingLines(cur, schema):
    """Ids of the lines that end at a customer or an energy plant (their free end is a line end at a building)."""
    out = set()
    for table in ('customer_connections', 'energy_plant_connections'):
        cur.execute("""SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s;""", (schema, table))
        if cur.fetchone():
            cur.execute('SELECT lid FROM "{}".{} WHERE lid IS NOT NULL;'.format(schema, table))  # nosec B608
            out.update(r['lid'] for r in cur.fetchall())
    return out


def flexibleInputs(cur, schema, pipes, periods):
    """Series limits, pressure ratings, pipe limits, geometry and temperature series of the flexible and plastic pipes."""
    cur.execute("""SELECT id, name, system_type, t_max_continuous_c, t_max_peak_c, t_min_c, sigma_ax_max_n7mm2
        FROM public.pipe_series;""")
    series = {r['id']: r for r in cur.fetchall()}
    cur.execute("""SELECT series_id, years, temperature_c, pressure_bar FROM public.pipe_series_pressure_ratings;""")
    ratings: dict = {}
    for r in cur.fetchall():
        ratings.setdefault(r['series_id'], []).append((_f(r['years']), _f(r['temperature_c']), _f(r['pressure_bar'])))
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'pipes'
        AND column_name = 'p_max_bar';""")
    p_max: dict = {}
    if cur.fetchone():
        cur.execute("""SELECT id, p_max_bar FROM public.pipes;""")
        p_max = {r['id']: _f(r['p_max_bar']) for r in cur.fetchall()}
    flexible = [p for p in pipes if sx.isChecked(p['system_type'])]
    geoms: dict = {}
    if flexible:
        cur.execute("""SELECT id, ST_AsEWKT(geom) AS g FROM "{}".statics_model_pipes WHERE id = ANY(%s);""".format(schema),  # nosec B608
                    ([p['id'] for p in flexible],))
        geoms = {r['id']: r['g'] for r in cur.fetchall()}
    return {'flex_series': series, 'flex_ratings': ratings, 'flex_p_max': p_max, 'flex_geoms': geoms,
            'sim_temp_min': simulatedMaxima(cur, schema, 'temp', minimum=True),
            'flex_samples': temperatureSamples(cur, schema, {p['line_id'] for p in flexible}, periods)}


# ---------------------------------------------------------------- assumptions (change statics-assumptions)
ASSUMPTION_KEYS = ('design_temperature_c', 'design_pressure_bar', 'laying_temperature_c', 'laying_method',
                   'fatigue_operation', 'building_ends', 'tee_type')
UNIT_TEXTS = {'degC': '°C', '-': ''}


def overrideCounts(cur, schema):
    """(section overrides, point overrides) of the version; 0 where the table does not exist yet."""
    counts = []
    for table in ('statics_sections', 'statics_points'):
        cur.execute("""SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s;""", (schema, table))
        if cur.fetchone():
            cur.execute('SELECT count(*) AS n FROM "{}".{};'.format(schema, table))  # nosec B608
            counts.append(int(cur.fetchone()['n']))
        else:
            counts.append(0)
    return tuple(counts)


def hasSimulatedTemperatures(cur, schema):
    cur.execute("""SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name LIKE %s LIMIT 1;""",
                (schema, 'line\\_s\\_temp$%'))
    return cur.fetchone() is not None


def assumptionRows(params, sources, simulated):
    """[(name, value as text, source)] of the assumptions of a run. simulated: whether simulated temperatures exist;
    with them the design temperature is only the lower bound of the load."""
    from .translations import tr_msg
    defaults = sdb.parameterDefaults()
    rows = []
    for key in ASSUMPTION_KEYS:
        value = params.get(key)
        text = sdb.parameterValueText(key, value)
        unit = defaults[key][1]
        unit = UNIT_TEXTS.get(unit, unit)
        if text and unit:
            text += ' ' + unit
        if key == 'design_temperature_c':
            text += ' (' + (tr_msg('the higher of this value and the simulated maximum applies') if simulated
                            else tr_msg('no simulation results')) + ')'
        rows.append((sdb.parameterLabel(key), text, sources.get(key) or ''))
    return rows


def runAssumptions(cur, schema):
    """What a calculation of the version would assume: {'rows': assumptionRows, 'simulated', 'section_overrides',
    'point_overrides'}; read before the start, so the user sees it where the calculation starts."""
    params, sources = sdb.readParameters(cur, with_sources=True)
    simulated = hasSimulatedTemperatures(cur, schema)
    sections, points = overrideCounts(cur, schema)
    return {'rows': assumptionRows(params, sources, simulated), 'simulated': simulated,
            'section_overrides': sections, 'point_overrides': points}


def overridesText(sections, points):
    from .translations import tr_msg
    return tr_msg('Overrides by location: {} sections, {} points.').format(sections, points)


# ---------------------------------------------------------------- problem
def _f(v, default=None):
    return float(v) if v is not None else default


def groupPoints(pipes, nodes_of):
    """FE point key per (pipe row, route node): pipes meeting at a node are joined when their sequences intersect
    (the network model connects the bundles by sequence). nodes_of: {pipe id: (node_from, node_to)}."""
    at = {}
    for p in pipes:
        for n in nodes_of[p['id']]:
            at.setdefault(n, []).append(p)
    key = {}
    for n, rows in at.items():
        groups = []
        for p in rows:
            seqs = set(p['sequences'])
            hit = [g for g in groups if g[0] & seqs]
            merged = (set(seqs), [p['id']])
            for g in hit:
                merged[0].update(g[0])
                merged[1].extend(g[1])
                groups.remove(g)
            groups.append(merged)
        for seqs, ids in groups:
            rep = min(ids)
            for pid in ids:
                key[(pid, n)] = (n, rep)
    return key


def fatigueInputs(params, data, pipe, loads, line_type):
    """N0 for the service life with its source (EN 13941-1 6.7.2, Table 14; a twin pipe takes the larger count of its
    carriers) and the pressure range in Pa (simulated maximum minus minimum, else the design pressure from 0)."""
    life = params.get('fatigue_service_life_a') or 30.0
    keys = [(pipe['line_id'], s) for s in pipe['sequences']]
    counted = [data['sim_cycles'][k] for k in keys if k in data['sim_cycles']]
    cycles, source = sf.serviceCycles(max(counted) if counted else None, life, line_type, sc.continuousOperation(params))
    ranges = [data['sim_p'][k] - data['sim_p_min'][k] for k in keys if k in data['sim_p'] and k in data['sim_p_min']]
    return {'cycles': cycles, 'source': source, 'line_type': line_type,
            'dp': max(ranges) if ranges else loads['pressure'], 'dp_simulated': bool(ranges)}


def buildProblem(data):
    """Members and points of the FE problem with their meta data, and the findings found before solving."""
    params, sources = data['params'], data['sources']
    nodes, sections = data['nodes'], data['sections']
    findings, skipped = [], OrderedDict()
    nodes_of = {p['id']: (sections[p['section_id']]['node_from'], sections[p['section_id']]['node_to']) for p in data['pipes']}
    keys = groupPoints(data['pipes'], nodes_of)
    rigid_keys, other_keys = set(), set()
    members, flexible = [], []
    for p in data['pipes']:
        sec = sections[p['section_id']]
        if not sm.isRigid(p['system_type']):
            #flexible and plastic pipes are checked without FE (statics-flexible); other types stay skipped
            if sx.isChecked(p['system_type']):
                flexible.append(p)
            else:
                skipped.setdefault(p['line_id'], 'not a rigid steel pipe ({})'.format(p['system_type']))
            other_keys.update(keys[(p['id'], n)] for n in nodes_of[p['id']])
            continue
        mats = [data['materials'].get(pid) for pid in p['pipe_ids']]
        if any(m is None or m['e'] is None or m['alpha'] is None for m in mats):
            skipped.setdefault(p['line_id'], 'no mechanical values of the steel')
            continue
        method = sec.get('laying_method') or sc.projectLayingMethod(params)
        t_lay, _ = sc.sectionValue(sec, 'laying_temperature_c', params, 'laying_temperature_c')
        t_design, _ = sc.sectionValue(sec, 'design_temperature_c', params, 'design_temperature_c')
        loads = sc.pipeLoads(params, sec, p['sequences'], data['sim_temp'], data['sim_p'], p['line_id'])
        t0 = sc.stressFreeTemperature(method, t_lay, t_design, _f(sec.get('preheat_temperature_c')))
        for rule, severity, values in sc.layingFindings(method, max(loads['temps']), p['twin'], params, None, True):
            findings.append({'rule': rule, 'severity': severity, 'model_pipe_id': p['id'], 'line_id': p['line_id'], 'values': values})
        if t0 is None:
            skipped.setdefault(p['line_id'], 'laying method {} not calculated'.format(method))
            continue
        positions = [data['positions'].get((p['line_id'], s), (0.0, 0.0)) for s in p['sequences']]
        mx = sum(x for x, _ in positions) / len(positions)
        my = sum(y for _, y in positions) / len(positions)
        carriers = []
        t_max = max(loads['temps'])
        for k, m in enumerate(mats):
            steel = float(m['e']) > 150000.0
            carriers.append({'E': (sc.steelYoungsModulus(t_max) if steel else float(m['e'])) * 1e6, 'alpha': float(m['alpha']),
                             'alpha_t': steel, 'material': m['material'], 'yield_20': _f(m['re']),
                             'nu': _f(m['nu'], 0.3),
                             'rho': _f(m['rho'], 7850.0), 're': _f(m['re']) and float(m['re']) * 1e6,
                             'd_o': float(p['d_outer_m'][k]), 'wall': float(p['wall_m'][k]),
                             # depth y grows downwards; the local z points up
                             'y': positions[k][0] - mx if p['twin'] else 0.0, 'z': -(positions[k][1] - my) if p['twin'] else 0.0})
        sigma_allow = data['series'].get(p['series_id'])
        members.append({
            'id': p['id'], 'from': keys[(p['id'], sec['node_from'])], 'to': keys[(p['id'], sec['node_to'])],
            'model_pipe_id': p['id'], 'line_id': p['line_id'], 'section_id': sec['id'], 'twin': bool(p['twin']),
            'carriers': carriers, 'casing_d': float(p['casing_d_m']), 'cover': float(p['cover_m']),
            'gamma': sc.sectionValue(sec, 'soil_unit_weight_kn_m3', params, 'soil_unit_weight_kn_m3')[0],
            'phi': sc.sectionValue(sec, 'friction_angle_deg', params, 'friction_angle_deg')[0],
            'groundwater': _f(sec.get('groundwater_depth_m')),
            'mu_max': sc.sectionValue(sec, 'friction_coefficient', params, 'friction_max')[0],
            'mu_min': sc.sectionValue(sec, 'friction_coefficient_min', params, 'friction_min')[0],
            'traffic': sc.sectionValue(sec, 'traffic_load_kn_m2', params, 'traffic_load_kn_m2')[0],
            'loads': loads, 't_lay': t_lay, 't0': t0, 'method': method, 'prestressed_legs': bool(sec.get('prestressed_legs')),
            't_preheat': t0 if method in ('thermal_prestress', 'one_time_compensator') else None,
            'sigma_allow': (float(sigma_allow) * 1e6, 'pipe series (manufacturer, e.g. isoplus PHB 12/4)') if sigma_allow is not None else None,
            'class_override': sec.get('project_class'),
            'fatigue': fatigueInputs(params, data, p, loads, data['line_types'].get(sec.get('line_type'))),
        })
        rigid_keys.update([members[-1]['from'], members[-1]['to']])
    points = {}
    held_default = sc.buildingEndsHeld(params)
    for key in rigid_keys:
        n = nodes[key[0]]
        bend = None
        if n['bend_class'] in (sm.BEND_PREFAB, sm.BEND_KINK, sm.BEND_ELASTIC):
            bend = {'class': n['bend_class'], 'radius': _f(n['radius_m']), 'angle': _f(n['angle_deg'], 0.0)}
        pt = {'xyz': (float(n['x']), float(n['y']), float(n['z'] or 0.0)), 'bend': bend,
              'tee': n['junction_type'] in TEE_TYPES, 'building_end': bool(n.get('building_end')),
              'fixed': sc.endHeld(n.get('building_end'), n['override_kind'], held_default),
              'tee_type': sc.teePieceType(params, n.get('tee_type')), 'tee_wall': (_f(n.get('tee_wall_mm')) or 0.0) / 1000.0 or None,
              'node_id': key[0], 'override_kind': n['override_kind'], 'node': n}
        points[key] = pt
    #transitions: checked after the steel run by flexibleChecks (movement of the free rigid end, rigid stub to a tee)
    transitions = list(rigid_keys & other_keys)
    #compensators: the axial spring of the point, or of the isoplus one-time compensator table by DN
    incident = {}
    for mi, m in enumerate(members):
        incident.setdefault(m['from'], []).append(mi)
        incident.setdefault(m['to'], []).append(mi)
    for key, pt in points.items():
        if pt['override_kind'] != 'compensator':
            continue
        n = pt['node']
        rate = _f(n.get('spring_rate_n_mm'))
        if rate is None and incident.get(key):
            row = cat.oneTimeCompensator(cat.nominalDiameter(members[incident[key][0]]['carriers'][0]['d_o']))
            rate = row[1] / 1000.0 if row else None
        if rate is None:
            findings.append({'rule': 'compensator_without_spring_rate', 'severity': 'warning', 'model_node_id': key[0], 'values': {}})
        else:
            pt['link'] = {'k_axial': rate * 1000.0}
    return {'members': members, 'points': points, 'incident': incident, 'findings': findings, 'skipped': skipped,
            'flexible': flexible, 'transitions': transitions, 'keys': keys}


def partsOf(problem):
    """Connected parts as lists of member indexes."""
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for m in problem['members']:
        ra, rb = find(m['from']), find(m['to'])
        if ra != rb:
            parent[ra] = rb
    groups = OrderedDict()
    for mi, m in enumerate(problem['members']):
        groups.setdefault(find(m['from']), []).append(mi)
    return list(groups.values())


# ---------------------------------------------------------------- solving one part
CASE_MIN, CASE_DESIGN, CASE_MAX = 'mu_min', 'mu_max_design', 'mu_max'
EN = cat.EN


def memberSoil(problem, m, mu_key):
    """Soil springs of a member for the friction case (EN 13941-1 6.5.3-6.5.5): dense or loose sand by case."""
    params = problem['params']
    weight = fe.pipeWeight(m['carriers'], m['casing_d'])
    dense = bool(params['sand_dense_upper'] if mu_key == 'mu_max' else params['sand_dense_lower'])
    d_eff = sum(c['d_o'] for c in m['carriers'])
    return fe.soil(m['cover'], m['casing_d'], weight, m[mu_key], m['gamma'], m['phi'], m['groundwater'],
                   params['axial_slip_m'] or 0.001, dense, d_eff, (params['e_pur_mpa'] or 6.5) * 1e6)


def feMembers(problem, part, mu_key, pads=None, prestress_legs=False):
    """Member dicts for statics_fe with soil of the friction case; prestress_legs: stress-free at VTf where the
    section has prestressed legs (design of legs and pads, isoplus PHB 10/31)."""
    out = []
    for mi in part:
        m = problem['members'][mi]
        t0 = m['t0']
        if prestress_legs and m['prestressed_legs']:
            t0 = sc.fictitiousPreheat(m['t_lay'], max(m['loads']['temps']))
        out.append({'id': m['id'], 'from': m['from'], 'to': m['to'], 'section': fe.section(m['carriers']),
                    'casing_d': m['casing_d'], 'soil': memberSoil(problem, m, mu_key), 't0': [t0] * len(m['carriers']),
                    'pad_runs': (pads or {}).get(mi, ()), 'index': mi})
    return out


def states(problem, part, factored=False):
    """Heat-up, cooling, reheat; factored: the temperature difference from the stress-free temperature times
    gamma_temperature and the pressure times gamma_pressure (EN 13941-1 Table 9)."""
    params = problem['params']
    g_t = (params['gamma_temperature'] or 1.0) if factored else 1.0
    g_p = (params['gamma_pressure'] or 1.0) if factored else 1.0
    heat = {'temps': {}, 'p': {}}
    cool = {'temps': {}, 'p': {}}
    for k, mi in enumerate(part):
        m = problem['members'][mi]
        heat['temps'][k] = [m['t0'] + g_t * (t - m['t0']) for t in m['loads']['temps']]
        cool['temps'][k] = [m['t0'] + g_t * (m['t_lay'] - m['t0'])] * len(m['carriers'])
        heat['p'][k] = cool['p'][k] = g_p * m['loads']['pressure']
    return [heat, cool, heat]


def solvePart(problem, part, mu_key, pads=None, prestress_legs=False, cancelled=None, factored=False):
    params = problem['params']
    fem = feMembers(problem, part, mu_key, pads, prestress_legs)
    pts = {}
    for m in fem:
        for key in (m['from'], m['to']):
            pts[key] = problem['points'][key]
    mesh = fe.Mesh(pts, fem, params['element_length_m'] or 1.0)
    fixed = [k for k, p in pts.items() if p.get('fixed')]
    model = fe.Model(mesh, fixed_points=fixed, pad_strain=cat.padStrain)
    res = model.solve(states(problem, part, factored), increment=params['load_increment_k'] or 10.0,
                      max_iterations=int(params['max_iterations'] or 50), cancelled=cancelled)
    return model, res


def _alongMembers(model, values):
    """{member (mesh index): [(position along the member, largest nodal value of the element)]}."""
    mesh = model.mesh
    out = {}
    for e, (a, b) in enumerate(mesh.el_nodes):
        k = mesh.el_member[e]
        out.setdefault(k, []).append((fe.elementPosition(mesh, e, mesh.members[k]), max(values[a], values[b])))
    return out


def placePads(problem, part, model, res, previous):
    """Pads where the lateral soil reaction per metre exceeds the PUR compressive limit times the steel diameter
    (EN 13941-1 7.3.1): the stretch in whole pieces, one more layer per round while the limit is exceeded, never
    removed once placed (the loop cannot oscillate), growth stops one layer above the largest thickness.
    {member index: [(start, length, thickness)]}."""
    params = problem['params']
    trib = np.where(model.trib > 0, model.trib, 1.0)
    reaction: Any = None
    for st in res['states']:
        r = np.abs(st['spring_local'][:, 1]) / trib
        reaction = r if reaction is None else np.maximum(reaction, r)
    layer, piece = params['pad_layer_mm'] / 1000.0, params['pad_piece_m']
    cap = (params['pad_max_thickness_mm'] or 120.0) / 1000.0 + layer
    out = dict(previous)
    for k, rows in _alongMembers(model, reaction).items():
        mi = part[k]
        m = problem['members'][mi]
        limit = (params['pur_compression_max_n7mm2'] or 0.15) * 1e6 * sum(c['d_o'] for c in m['carriers'])
        over = [s for s, p in rows if p > limit * (1 + 1e-6)]
        prev = previous.get(mi)
        if not over:
            continue
        start, end = min(over), max(over)
        if prev:
            start, end = min(start, prev[0][0]), max(end, prev[0][0] + prev[0][1])
        length = piece * max(1, math.ceil((end - start) / piece - 1e-9))
        thickness = min(cap, (prev[0][2] + layer) if prev else layer)
        out[mi] = [(start, length, thickness)]
    return out


def padsForMovement(problem, part, model, res, pads):
    """At least the thickness that keeps the pad compression of the largest lateral movement (lower friction) within
    the pad's largest compression (isoplus PHB 7/9)."""
    params = problem['params']
    lateral: Any = None
    for st in res['states']:
        lat = np.abs(st['u_local'][:, 1])
        lateral = lat if lateral is None else np.maximum(lateral, lat)
    out = dict(pads)
    for k, rows in _alongMembers(model, lateral).items():
        mi = part[k]
        if mi not in pads:
            continue
        start, length, thickness = pads[mi][0]
        moves = [v for s, v in rows if start - 1e-6 <= s <= start + length + 1e-6]
        need = sc.padThickness(max(moves), params) if moves else thickness
        if need > thickness + 1e-9:
            out[mi] = [(start, length, need)]
    return out


# ---------------------------------------------------------------- checks
def steelState(problem, m, carrier):
    """(R_p0.2(T), sigma_d, E(T), source of R_p0.2) at the characteristic maximum temperature of the member."""
    params = problem['params']
    t = max(m['loads']['temps'])
    rp, src = sc.proofStrength(carrier.get('material'), t, carrier.get('yield_20'), params['steel_rm_n7mm2'] or 360.0)
    return rp, rp / (params['gamma_m'] or 1.1), sc.steelYoungsModulus(t), src


def elementChecks(problem, m, kind, carrier, c_res, strain_range):
    """EN 13941-1 Table 17 checks of one element and carrier in the factored run (stresses in Pa)."""
    rp, sd, e_t, src = steelState(problem, m, carrier)
    sjm = c_res['sigma_jm'] / 1e6
    #A1 takes force-controlled actions only; temperature differences are normally not included (7.2.2.2). The model
    #has no bending from force-controlled actions (no top load, no free spans), so the resulting stress of A1 is the
    #membrane stress and needs no check of its own; thermal stresses of bends and tees belong to fatigue (B1)
    out = [sc.limitCheck('a1_membrane', sjm, sd, EN + ' Table 17 A1, 7.2.2.2, sigma_d = R_p0.2(T)/gamma_m (' + src + ')')]
    if kind == 'pipe':
        r_m = (carrier['d_o'] - carrier['wall']) / 2.0
        uniform, rng = sc.localBucklingStrains(carrier['wall'], r_m)
        strain = abs(c_res['strain'])
        out.append(sc.limitCheck('a2_ratcheting', strain, sc.ratchetingStrain(rp, e_t, c_res['sigma_hoop'] / 1e6),
                                 EN + ' Table 17 A2 (eq. 79)'))
        out.append(sc.limitCheck('c1_uniform_strain', strain, uniform, EN + ' Table 17 C1'))
        out.append(sc.limitCheck('c1_strain_range', strain_range, rng, EN + ' Table 17 C1'))
    return out


def productCheck(m, c_res):
    """The manufacturer's allowed axial stress of the series (e.g. isoplus 190 N/mm2), characteristic run."""
    if not m['sigma_allow']:
        return None
    return sc.limitCheck('product_axial_stress', abs(c_res['sigma_m']) / 1e6, m['sigma_allow'][0] / 1e6, m['sigma_allow'][1])


def governing(checks):
    pool = [c for c in checks if c['utilisation'] is not None]
    if not pool:
        return None, None, None
    g = max(pool, key=lambda c: c['utilisation'])
    return g['utilisation'], g['rule'], g['verdict']


def memberChecks(problem, m):
    """Checks per member that do not need the FE results: PUR axial shear, minimum cover, pressure."""
    params, sources = problem['params'], problem['sources']
    soil = memberSoil(problem, m, 'mu_max')
    out = [sc.check('pur_shear', sc.purShear(soil['f_ax'], [c['d_o'] for c in m['carriers']]), params, sources, 'tau_pur_max_n7mm2')]
    cover = sc.minimumCoverCheck(m['cover'], m['carriers'][0]['d_o'], m['twin'], m['traffic'])
    if cover:
        out.append(cover)
    out.append(sc.check('pressure', m['loads']['pressure'] / 1e5, params, sources, 'pressure_max_bar'))
    return out


def stressRange(problem, m):
    """(Delta sigma = E alpha dT in N/mm2 from the stress-free to the maximum temperature, R_p0.2(T), r_m/t)."""
    c = m['carriers'][0]
    t = max(m['loads']['temps'])
    delta = sc.steelYoungsModulus(t) * sc.steelThermalExpansion(t) * (t - m['t0'])
    rp = steelState(problem, m, c)[0]
    return delta, rp, (c['d_o'] - c['wall']) / 2.0 / c['wall']


def memberClass(problem, m):
    """(class of Figure 1, applied class, override ignored), cached on the member (EN 13941-1 4.4, Table 15)."""
    if 'class' not in m:
        delta, rp, r_t = stressRange(problem, m)
        computed = sc.projectClass(delta, rp, r_t)
        applied, ignored = sf.appliedClass(computed, m.get('class_override'))
        m['class'] = (computed, applied, ignored)
    return m['class']


def elementFatigue(problem, m, mesh, e, ci, carrier, cold, hot):
    """B1 of one element and carrier (EN 13941-1 6.7, 7.2.3): the Tresca range of the cooling -> reheat cycle scaled
    to 110 K, the pressure range added in phase, the S-N curve (curve 2 next to a one-time compensator, closed by a
    fillet weld), Miner's sum with gamma_fat of the applied class."""
    start = time.perf_counter()
    dt = max(m['loads']['temps'][ci] - m['t_lay'], 0.0)
    scale = sf.DT_REF / dt if dt > 1e-6 else 0.0
    d_hoop = fe.hoopStress(m['fatigue']['dp'], carrier)
    s_t = fe.cycleRange(cold, hot, scale)
    s = fe.cycleRange(cold, hot, scale, d_hoop, carrier.get('nu') or 0.3)
    points = problem['points']
    fillet = any((points.get(mesh.node_point[nd]) or {}).get('override_kind') == 'one_time_compensator'
                 for nd in mesh.el_nodes[e])
    curve = 'fillet_weld' if fillet else 'butt_weld'
    _computed, applied, _ignored = memberClass(problem, m)
    chk = sf.fatigueCheck(s / 1e6, m['fatigue']['cycles'], curve, applied)
    problem['fatigue_s'] = problem.get('fatigue_s', 0.0) + time.perf_counter() - start
    return {'s_t': s_t / 1e6, 's_p': (s - s_t) / 1e6, 'dt': dt, 'curve': curve, 'class': applied, 'chk': chk}


def walk(problem, start_key, first_member):
    """Length along the route from a point through straight points until a bend, tee, fixed point, compensator or
    free end; returns (length, stop kind)."""
    members, points, incident = problem['members'], problem['points'], problem['incident']
    length, key, mi = 0.0, start_key, first_member
    for _ in range(100000):
        m = members[mi]
        other = m['to'] if m['from'] == key else m['from']
        a, b = points[key]['xyz'], points[other]['xyz']
        length += math.dist(a, b)
        pt = points[other]
        nxt = [i for i in incident.get(other, []) if i != mi]
        if pt.get('fixed'):
            return length, 'fixed'
        if pt['override_kind'] in ('compensator', 'one_time_compensator'):
            return length, 'compensator'
        if not nxt:
            return length, 'end'
        if len(nxt) > 1 or pt['tee']:
            return length, 'bend'
        if pt['bend'] and pt['bend']['class'] in (sm.BEND_PREFAB, sm.BEND_KINK):
            return length, 'bend'
        key, mi = other, nxt[0]
    return length, 'end'


def compensatorChecks(problem, key, restrained):
    params = problem['params']
    pt = problem['points'][key]
    mems = problem['incident'].get(key, [])
    if len(mems) != 2:
        return [('compensator_stretch_ends', 'error', {})]
    (l1, s1), (l2, s2) = walk(problem, key, mems[0]), walk(problem, key, mems[1])
    m = problem['members'][mems[0]]
    c = m['carriers'][0]
    t_pre = m['t_preheat'] if m['t_preheat'] is not None else (m['t_lay'] + max(m['loads']['temps'])) / 2.0
    travel = sc.compensatorTravel(c['alpha'], t_pre, m['t_lay'], l1, l2)
    n = pt['node']
    max_travel: Optional[float] = None
    if n.get('max_travel_mm') is not None:
        max_travel = float(n['max_travel_mm']) / 1000.0
    else:
        row = cat.oneTimeCompensator(cat.nominalDiameter(c['d_o']))
        max_travel = row[0] if row else None
    in_bend = bool(pt['bend'] and pt['bend']['class'] in (sm.BEND_PREFAB, sm.BEND_KINK))
    return sc.compensatorFindings(travel, max_travel, restrained, l1, l2, in_bend, s1 != 'end' and s2 != 'end')


# ---------------------------------------------------------------- calculation
#share of the progress bar: the parts carry the time, the steps after them are short
PROGRESS_PARTS = (5.0, 90.0)
PROGRESS_CHECKS, PROGRESS_FLEXIBLE, PROGRESS_WRITE = 91.0, 94.0, 96.0


def calculate(cur, schema, progress=None, cancelled=None, periods=None, stage=None):
    """Calculates the version and writes the results; returns the summary. Raises Refused when the model is not
    current. A cancelled or failed calculation writes nothing. Three runs per part (EN 13941-1 Table 9): lower
    friction characteristic (displacements, pads), upper friction factored (EN checks), upper friction
    characteristic (manufacturer check). stage(step, detail) names what is calculated now (runs in the task's thread)."""
    from .translations import tr_msg

    def report(pct, step, detail=''):
        if stage is not None:
            stage(step, detail)
        if progress is not None and pct is not None:
            progress(pct)

    started = time.perf_counter()
    report(0.0, tr_msg('Reading the model, the loads and the parameters'))
    data = readInputs(cur, schema, periods)
    problem = buildProblem(data)
    problem['params'], problem['sources'] = data['params'], data['sources']
    params = data['params']
    parts = partsOf(problem)
    findings = list(problem['findings'])
    element_rows, node_rows, pad_list, not_converged = [], [], [], []
    total = max(1, len(parts))
    low, high = PROGRESS_PARTS
    for pi, part in enumerate(parts):
        if cancelled is not None and cancelled():
            return None
        step = tr_msg('Part {} of {}: {} pipes').format(pi + 1, len(parts), len(part))

        def runs_done(n):
            return low + (high - low) * (pi + n / 3.0) / total
        #pads sized on the factored run, where the PUR compressive stress is checked (7.3.1); then the lower friction
        #(largest movements) for the pad compression
        pads = {}
        report(runs_done(0), step, tr_msg('upper friction, factored: checks and expansion pads'))
        model_d, res_d = solvePart(problem, part, 'mu_max', pads, False, cancelled, factored=True)
        for it in range(8):
            if not res_d['converged']:
                break
            new = placePads(problem, part, model_d, res_d, pads)
            if new == pads:
                break
            pads = new
            report(None, step, tr_msg('upper friction, factored: expansion pads, iteration {}').format(it + 2))
            model_d, res_d = solvePart(problem, part, 'mu_max', pads, False, cancelled, factored=True)
        report(runs_done(1), step, tr_msg('lower friction, characteristic: movements'))
        model_min, res_min = solvePart(problem, part, 'mu_min', pads, True, cancelled)
        if res_min['converged'] and res_d['converged']:
            thicker = padsForMovement(problem, part, model_min, res_min, pads)
            if thicker != pads:
                pads = thicker
                report(None, step, tr_msg('thicker expansion pads: factored and lower friction again'))
                model_d, res_d = solvePart(problem, part, 'mu_max', pads, False, cancelled, factored=True)
                model_min, res_min = solvePart(problem, part, 'mu_min', pads, True, cancelled)
        report(runs_done(2), step, tr_msg('upper friction, characteristic: manufacturer check'))
        model_c, res_c = solvePart(problem, part, 'mu_max', pads, False, cancelled, factored=False)
        runs = (res_min, res_d, res_c)
        if any(r.get('message') == 'cancelled' for r in runs):
            return None
        if not all(r['converged'] for r in runs):
            message = next(r['message'] for r in runs if not r['converged'])
            not_converged.append({'members': [problem['members'][i]['model_pipe_id'] for i in part], 'message': message})
            findings.append({'rule': 'not_converged', 'severity': 'error',
                             'model_pipe_id': problem['members'][part[0]]['model_pipe_id'], 'values': {'message': message}})
            continue
        for mi, pruns in pads.items():
            for start, length, thickness in pruns:
                m = problem['members'][mi]
                pad_list.append({'model_pipe_id': m['model_pipe_id'], 'line_id': m['line_id'], 'start_m': start,
                                 'length_m': length, 'thickness_mm': thickness * 1000})
                if params['pad_max_thickness_mm'] is not None and thickness * 1000 > params['pad_max_thickness_mm']:
                    findings.append({'rule': 'pad_too_thick', 'severity': 'error', 'model_pipe_id': m['model_pipe_id'],
                                     'line_id': m['line_id'], 'values': {'value': thickness * 1000,
                                     'limit': params['pad_max_thickness_mm'], 'source': data['sources'].get('pad_max_thickness_mm')}})
        _collect(problem, part, model_d, res_d, CASE_DESIGN, pads, element_rows, node_rows, findings)
        _collect(problem, part, model_c, res_c, CASE_MAX, pads, element_rows, node_rows, findings)
        _collect(problem, part, model_min, res_min, CASE_MIN, pads, element_rows, node_rows, findings)
        if progress is not None:
            progress(runs_done(3))
    report(PROGRESS_CHECKS, tr_msg('Checks of EN 13941-1, small angular deviations and fatigue (B1)'))
    classes = OrderedDict((c, []) for c in ('A', 'B', 'C'))
    raised: list = []
    ignored_overrides: list = []
    lines_fatigue: dict = {}
    for m in problem['members']:
        for chk in memberChecks(problem, m):
            if chk['verdict'] == 'fail':
                findings.append({'rule': chk['rule'], 'severity': 'error', 'model_pipe_id': m['model_pipe_id'],
                                 'line_id': m['line_id'], 'values': _values(chk)})
        cls, applied, ignored = memberClass(problem, m)
        if m['line_id'] not in classes[cls]:
            classes[cls].append(m['line_id'])
        if applied != cls or ignored:
            entry = {'line_id': m['line_id'], 'computed': cls, 'override': m['class_override'], 'applied': applied}
            if entry not in raised + ignored_overrides:
                (ignored_overrides if ignored else raised).append(entry)
        lines_fatigue.setdefault(m['line_id'], {'cycles': m['fatigue']['cycles'], 'source': m['fatigue']['source'],
                                               'line_type': m['fatigue']['line_type']})
    #small angular deviations against Table 7 with the axial stress of the adjacent pipe
    for key, pt in problem['points'].items():
        bend = pt.get('bend') or {}
        if bend.get('class') != sm.BEND_KINK or not problem['incident'].get(key):
            continue
        delta = max(stressRange(problem, problem['members'][mi])[0] for mi in problem['incident'][key])
        chk = sc.kinkAngleCheck(bend.get('angle') or 0.0, delta)
        if chk['verdict'] == 'fail':
            findings.append({'rule': 'kink_angle', 'severity': 'error', 'model_node_id': key[0], 'values': _values(chk)})
    #B1: the worst element per pipe over both characteristic runs
    fatigue = sorted(problem.get('fatigue', {}).values(), key=lambda f: -f['utilisation'])
    seen_pipes = set()
    for f in fatigue:
        if f['chk']['verdict'] != 'fail' or f['model_pipe_id'] in seen_pipes:
            continue
        seen_pipes.add(f['model_pipe_id'])
        findings.append({'rule': 'b1_fatigue', 'severity': 'error', 'model_pipe_id': f['model_pipe_id'], 'line_id': f['line_id'],
                         'values': dict(_values(f['chk']), s=f['s'], cycles=f['cycles'], cycles_source=f['cycles_source'],
                                        curve=f['curve'], gamma_fat=f['chk']['gamma_fat'], project_class=f['class'])})
    fatigue_worst = [{k: f[k] for k in ('model_pipe_id', 'line_id', 'kind', 's', 's_t', 's_p', 'curve', 'class', 'cycles',
                                        'cycles_source', 'utilisation')} for f in fatigue[:5]]
    end_findings, ends_summary = buildingEnds(problem)
    findings.extend(end_findings)
    report(PROGRESS_FLEXIBLE, tr_msg('Flexible and plastic pipes and the transitions'))
    flex_rows, flex_findings, flex_summary = flexibleChecks(problem, data, node_rows)
    findings.extend(flex_findings)
    #a line in several classes counts in the highest
    seen = set()
    for c in ('C', 'B', 'A'):
        classes[c] = [lid for lid in classes[c] if lid not in seen]
        seen.update(classes[c])
    summary = {'standard': EN, 'parts': len(parts), 'members': len(problem['members']), 'elements': len(element_rows),
               'skipped_lines': [{'line_id': k, 'reason': v} for k, v in problem['skipped'].items()],
               'not_converged': not_converged, 'pads': pad_list, 'project_classes': classes,
               'findings_by_rule': _countRules(findings), 'fatigue_checked': True,
               #seconds; statics-fatigue keeps its part below a tenth of the calculation
               'timing': {'total_s': time.perf_counter() - started, 'fatigue_s': data['cycles_s'] + problem.get('fatigue_s', 0.0)},
               'fatigue': {'service_life_a': params.get('fatigue_service_life_a') or 30.0,
                           'lines': {str(k): v for k, v in lines_fatigue.items()}, 'worst': fatigue_worst,
                           'raised_classes': raised, 'ignored_overrides': ignored_overrides},
               'flexible': flex_summary, 'building_ends': ends_summary,
               'assumptions': dict(zip(('section_overrides', 'point_overrides'), overrideCounts(cur, schema)),
                                   simulated=bool(data['sim_temp'])),
               'twin_without_results': any(m['twin'] and not m['loads']['simulated'] for m in problem['members']),
               'parameters': {k: {'value': v, 'source': data['sources'].get(k)} for k, v in params.items()}}
    return {'summary': summary, 'element_rows': element_rows, 'node_rows': node_rows, 'findings': findings,
            'flexible_rows': flex_rows, 'model_fingerprint': sdb.lastBuild(cur, schema)['fingerprint'], 'solver_fingerprint': sdb.solverFingerprint(cur, schema)}


# ---------------------------------------------------------------- line ends at buildings (change statics-assumptions)
def buildingEnds(problem):
    """(findings, summary) of the line ends at customers and energy plants: the largest force on a held end, the
    movement of every free end against end_max_movement_mm (several pipe rows at a node: the largest of each)."""
    params, sources = problem['params'], problem['sources']
    limit, source = params.get('end_max_movement_mm'), sources.get('end_max_movement_mm')
    nodes = {'held': set(), 'free': set()}
    for key, pt in problem['points'].items():
        if pt.get('building_end'):
            nodes['held' if pt.get('fixed') else 'free'].add(key[0])
    moves: dict = {}
    for mv in problem.get('end_moves', {}).values():
        old = moves.setdefault(mv['model_node_id'], dict(mv))
        old['axial_mm'], old['lateral_mm'] = max(old['axial_mm'], mv['axial_mm']), max(old['lateral_mm'], mv['lateral_mm'])
    findings, free_ends = [], []
    for n in sorted(nodes['free']):
        mv = moves.get(n)
        if mv is None:
            #its part did not converge, or its pipes are not calculated
            free_ends.append({'model_node_id': n, 'line_id': None, 'axial_mm': None, 'lateral_mm': None, 'verdict': 'not calculated'})
            continue
        chk = sc.endMovement(mv['axial_mm'], mv['lateral_mm'], limit, source)
        free_ends.append(dict(mv, verdict=chk['verdict']))
        if chk['verdict'] != 'pass':
            findings.append({'rule': 'end_movement', 'severity': 'error' if chk['verdict'] == 'fail' else 'warning',
                             'model_node_id': n, 'values': dict(_values(chk), axial_mm=mv['axial_mm'],
                                                                lateral_mm=mv['lateral_mm'], verdict=chk['verdict'])})
    forces = sorted(problem.get('end_forces', {}).values(), key=lambda f: -f['n'])
    largest = dict(forces[0], kn=forces[0]['n'] / 1e3) if forces else None
    return findings, {'mode': 'held' if sc.buildingEndsHeld(params) else 'free', 'held': len(nodes['held']),
                      'free': len(nodes['free']), 'largest_force': largest, 'free_ends': free_ends,
                      'movement_limit': {'value': limit, 'source': source}}


# ---------------------------------------------------------------- flexible and plastic pipes (change statics-plastic-flexible)
def _flexFinding(chk, p, extra=None):
    values = dict(_values(chk), **(extra or {}))
    return {'rule': chk['rule'], 'severity': 'error', 'model_pipe_id': p['id'], 'line_id': p['line_id'], 'values': values}


def _metalRuns(problem, data):
    """{section id: run length} of the flexible metal sections; free ends: junctions, line ends, transitions and bends
    of at least flex_free_end_angle_deg."""
    sections, nodes = data['sections'], data['nodes']
    angle = data['params'].get('flex_free_end_angle_deg') or 30.0
    degree: dict = {}
    for sec in sections.values():
        for n in (sec['node_from'], sec['node_to']):
            degree[n] = degree.get(n, 0) + 1
    transition_nodes = {k[0] for k in problem['transitions']}
    free = {n for n, d in degree.items() if d != 2 or nodes[n]['junction_type'] or n in transition_nodes
            or (_f(nodes[n]['angle_deg'], 0.0) or 0.0) >= angle}
    metal = {p['section_id'] for p in problem['flexible'] if p['system_type'] == sx.METAL_SYSTEM}
    return sx.runLengths({s: (sections[s]['node_from'], sections[s]['node_to'], _f(sections[s]['length_m'], 0.0)) for s in metal}, free)


def _pipeChecks(p, k, data, runs):
    """(row values, checks) of one carrier of a flexible or plastic pipe."""
    params, sections = data['params'], data['sections']
    sec = sections[p['section_id']]
    s = data['flex_series'].get(p['series_id']) or {}
    series_source = sx.SOURCE_SERIES.format(s.get('name') or '-') + ', isoplus ' + cat.FLEX
    lid, seq, pipe_id = p['line_id'], p['sequences'][k], p['pipe_ids'][k]
    t_design, _ = sc.sectionValue(sec, 'design_temperature_c', params, 'design_temperature_c')
    p_design, _ = sc.sectionValue(sec, 'design_pressure_bar', params, 'design_pressure_bar')
    t_lay, _ = sc.sectionValue(sec, 'laying_temperature_c', params, 'laying_temperature_c')
    sim_t, sim_p = data['sim_temp'].get((lid, seq)), data['sim_p'].get((lid, seq))
    t_max, t_source = (sim_t, sc.SOURCE_SIMULATION) if sim_t is not None else (t_design, sc.SOURCE_PARAMETER)
    pressure = sim_p / 1e5 if sim_p is not None else p_design
    p_max = data['flex_p_max'].get(pipe_id)
    checks = [sx.limitCheck('flex_temperature_peak', t_max, _f(s.get('t_max_peak_c')), series_source),
              sx.limitCheck('flex_pressure', pressure, p_max, 'pipe p_max_bar')]
    #with simulation results Miner's sum (plastic) and the peak cover the continuous operation; without them the
    #design temperature stands for it (the steel default of 120 degC would fail every isopex pipe otherwise)
    if sim_t is None:
        checks.append(sx.limitCheck('flex_temperature_continuous', t_design, _f(s.get('t_max_continuous_c')), series_source))
    t_min = data['sim_temp_min'].get((lid, seq))
    if s.get('t_min_c') is not None and t_min is not None:
        checks.append(sx.limitCheck('flex_temperature_min', t_min, _f(s.get('t_min_c')), series_source, lower=True))
    row = {'t_max_c': t_max, 't_source': t_source, 'pressure_bar': pressure, 'p_max_bar': p_max, 'lifetime_a': None,
           'damage_per_a': None, 'extrapolated': None, 'run_length_m': None, 'sigma_ax_n7mm2': None,
           'sigma_max_n7mm2': _f(s.get('sigma_ax_max_n7mm2'))}
    if p['system_type'] in sx.PLASTIC_SYSTEMS:
        ratings = data['flex_ratings'].get(p['series_id'])
        if not ratings:
            checks.append({'rule': 'flex_lifetime', 'value': None, 'limit': None, 'source': None, 'utilisation': None,
                           'verdict': 'no data', 'reason': 'no pressure ratings'})
        else:
            life = params.get('fatigue_service_life_a') or 30.0
            segments = data['flex_samples'].get((lid, seq))
            hour_sets = [sx.temperatureHours(v) for v in segments.values()] if segments else [{int(round(t_design)): 8760.0}]
            results = [sx.minerPerYear(h, ratings, pressure, _f(s.get('t_max_peak_c'))) for h in hour_sets]
            damage, extrapolated = max(results, key=lambda r: r[0])
            chk = sx.lifetimeCheck(damage, life, extrapolated)
            checks.append(chk)
            row.update({'lifetime_a': chk['value'], 'damage_per_a': None if math.isinf(damage) else damage,
                        'extrapolated': extrapolated})
    else:
        mat = data['materials'].get(pipe_id)
        if mat is None or mat['e'] is None or mat['alpha'] is None:
            checks.append({'rule': 'flex_axial_stress', 'value': None, 'limit': row['sigma_max_n7mm2'], 'source': series_source,
                           'utilisation': None, 'verdict': 'no data', 'reason': 'no mechanical values of the carrier'})
        else:
            carriers = [{'d_o': float(p['d_outer_m'][i]), 'wall': float(p['wall_m'][i]), 'rho': _f(data['materials'].get(q, {}).get('rho'), 7850.0)}
                        for i, q in enumerate(p['pipe_ids'])]
            gamma = sc.sectionValue(sec, 'soil_unit_weight_kn_m3', params, 'soil_unit_weight_kn_m3')[0]
            phi = sc.sectionValue(sec, 'friction_angle_deg', params, 'friction_angle_deg')[0]
            mu = sc.sectionValue(sec, 'friction_coefficient', params, 'friction_max')[0]
            soil = fe.soil(float(p['cover_m']), float(p['casing_d_m']), fe.pipeWeight(carriers, float(p['casing_d_m'])), mu, gamma, phi,
                           _f(sec.get('groundwater_depth_m')), params['axial_slip_m'] or 0.001, True)
            #the casing's friction is shared by its carriers
            friction = soil['f_ax'] / len(carriers)
            length = runs.get(p['section_id'], _f(sec.get('length_m'), 0.0))
            sigma = sx.frictionStress(float(mat['e']), float(mat['alpha']), t_design - t_lay, friction, length,
                                      fe.carrierProps(carriers[k])['A'])
            checks.append(sx.limitCheck('flex_axial_stress', sigma, row['sigma_max_n7mm2'], series_source))
            row.update({'run_length_m': length, 'sigma_ax_n7mm2': sigma})
    return row, checks


def _transitionChecks(problem, data, node_rows):
    """Findings and summary entries of the transitions: movement of the free rigid end, rigid stub to a tee."""
    params, sources, sections, nodes = data['params'], data['sources'], data['sections'], data['nodes']
    moves: dict = {}
    for r in node_rows:
        if r[1] is None:
            continue
        ax, lat = moves.get(r[1], (0.0, 0.0))
        moves[r[1]] = (max(ax, abs(float(r[8] or 0.0))), max(lat, abs(float(r[9] or 0.0))))
    adjacency: dict = {}
    for m in problem['members']:
        sec = sections[m['section_id']]
        length = _f(sec['length_m'], 0.0)
        adjacency.setdefault(sec['node_from'], []).append((sec['node_to'], length))
        adjacency.setdefault(sec['node_to'], []).append((sec['node_from'], length))
    min_rigid, rigid_source = params.get('transition_min_rigid_m') or 2.5, sources.get('transition_min_rigid_m')
    findings, entries = [], []
    for n in sorted({k[0] for k in problem['transitions']}):
        entry = {'model_node_id': n, 'axial_mm': None, 'lateral_mm': None, 'verdict': 'not calculated', 'rigid_m': None}
        if n in moves:
            chk = sx.transitionMovement(moves[n][0], moves[n][1], params.get('transition_max_movement_mm'),
                                        sources.get('transition_max_movement_mm'))
            entry.update({'axial_mm': moves[n][0], 'lateral_mm': moves[n][1], 'verdict': chk['verdict']})
            if chk['verdict'] != 'pass':
                findings.append({'rule': 'transition_movement', 'severity': 'error' if chk['verdict'] == 'fail' else 'warning',
                                 'model_node_id': n, 'values': dict(_values(chk), axial_mm=moves[n][0], lateral_mm=moves[n][1],
                                                                    verdict=chk['verdict'])})
        else:
            findings.append({'rule': 'transition_movement', 'severity': 'warning', 'model_node_id': n,
                             'values': {'verdict': 'not calculated'}})
        stub = sx.rigidPieceLength(n, adjacency, lambda node: nodes[node]['junction_type'] in TEE_TYPES, min_rigid)
        if stub is not None:
            entry['rigid_m'] = stub
            chk = sx.limitCheck('transition_rigid_piece', stub, min_rigid, rigid_source, lower=True)
            if chk['verdict'] == 'fail':
                findings.append({'rule': 'transition_rigid_piece', 'severity': 'error', 'model_node_id': n, 'values': _values(chk)})
        entries.append(entry)
    return findings, entries


def flexibleChecks(problem, data, node_rows):
    """(rows of statics_result_flexible, findings, summary) of the flexible and plastic pipes and the transitions."""
    runs = _metalRuns(problem, data)
    rows, findings, worst, not_checked = [], [], [], []
    for p in problem['flexible']:
        for k in range(len(p['sequences'])):
            row, checks = _pipeChecks(p, k, data, runs)
            judged = [c for c in checks if c['verdict'] in ('pass', 'fail')]
            governing_chk = max(judged, key=lambda c: (c['verdict'] == 'fail', c['utilisation'] or 0.0), default=None)
            for c in checks:
                if c['verdict'] == 'fail':
                    findings.append(_flexFinding(c, p, {'carrier': k, 'extrapolated': c.get('extrapolated')}))
                elif c['verdict'] == 'no data':
                    not_checked.append({'line_id': p['line_id'], 'model_pipe_id': p['id'], 'check': c['rule'],
                                        'reason': c.get('reason') or 'no limit'})
            utilisation = max((c['utilisation'] for c in judged if c['utilisation'] is not None), default=None)
            governing = governing_chk['rule'] if governing_chk else None
            rows.append((data['flex_geoms'].get(p['id']), p['id'], k, p['line_id'], p['system_type'], p['series_id'],
                         row['t_max_c'], row['t_source'], row['pressure_bar'], row['p_max_bar'], row['lifetime_a'],
                         row['damage_per_a'], row['extrapolated'], row['run_length_m'], row['sigma_ax_n7mm2'],
                         row['sigma_max_n7mm2'], utilisation, governing))
            worst.append({'line_id': p['line_id'], 'model_pipe_id': p['id'], 'carrier': k, 'system_type': p['system_type'],
                          'check': governing, 'utilisation': utilisation, 'lifetime_a': row['lifetime_a']})
    t_findings, transitions = _transitionChecks(problem, data, node_rows)
    findings.extend(t_findings)
    worst.sort(key=lambda w: -(w['utilisation'] or 0.0))
    params, sources = data['params'], data['sources']
    summary = {'pipes': len(rows), 'lines': len({p['line_id'] for p in problem['flexible']}), 'worst': worst[:5],
               'transitions': transitions, 'not_checked': not_checked,
               'free_end_angle_deg': {'value': params.get('flex_free_end_angle_deg'), 'source': sources.get('flex_free_end_angle_deg')},
               'movement_limit': {'value': params.get('transition_max_movement_mm'), 'source': sources.get('transition_max_movement_mm')}}
    return rows, findings, summary


def _values(chk):
    return {'value': chk['value'], 'limit': chk['limit'], 'source': chk['source'], 'utilisation': chk['utilisation']}


def _countRules(findings):
    out = OrderedDict()
    for f in findings:
        out[f['rule']] = out.get(f['rule'], 0) + 1
    return out


def _worst(worst, chk, m):
    if chk['verdict'] == 'fail':
        key = (chk['rule'], m['model_pipe_id'])
        u = chk['utilisation'] if chk['utilisation'] is not None else float('inf')
        old = worst.get(key)
        if old is None or u > (old['utilisation'] if old['utilisation'] is not None else float('inf')):
            worst[key] = dict(chk, line_id=m['line_id'])


def _worstFatigue(problem, m, key, fat, kind):
    """The larger B1 utilisation of an element over the two characteristic runs (same mesh, same element keys)."""
    store = problem.setdefault('fatigue', {})
    old = store.get(key)
    if old is None or fat['chk']['utilisation'] > old['utilisation']:
        store[key] = {'utilisation': fat['chk']['utilisation'], 'model_pipe_id': m['model_pipe_id'], 'line_id': m['line_id'],
                      'kind': kind, 's': fat['s_t'] + fat['s_p'], 's_t': fat['s_t'], 's_p': fat['s_p'], 'curve': fat['curve'],
                      'class': fat['class'], 'cycles': m['fatigue']['cycles'], 'cycles_source': m['fatigue']['source'],
                      'chk': fat['chk']}


def _collect(problem, part, model, res, case, pads, element_rows, node_rows, findings):
    """Result rows of one part and run, and the findings of its checks (worst per member and rule)."""
    mesh = model.mesh
    members = problem['members']
    params, sources = problem['params'], problem['sources']
    worst = {}
    heat, cool = res['states'][0], res['states'][1]
    compression = {}     # member index -> largest effective compressive force (N), factored run
    part_keys = {members[mi][side] for mi in part for side in ('from', 'to')}
    building = {k: mesh.node_of_point[k] for k in part_keys
                if problem['points'][k].get('building_end') and k in mesh.node_of_point}
    held = {nd: k for k, nd in building.items() if problem['points'][k].get('fixed')}
    for e, (a, b) in enumerate(mesh.el_nodes):
        k = mesh.el_member[e]
        m = members[part[k]]
        kind = mesh.el_kind[e]
        n_eff = {step: 0.0 for step in fe.STEP_NAMES}
        n_wall = {step: 0.0 for step in fe.STEP_NAMES}
        for ci, carrier in enumerate(m['carriers']):
            f1, f2 = heat['elements'][e]['carriers'][ci]['fibres'], cool['elements'][e]['carriers'][ci]['fibres']
            stress_range = max(abs(x - y) for x, y in zip(f1, f2))
            e1, e2 = heat['elements'][e]['carriers'][ci]['strain_fibres'], cool['elements'][e]['carriers'][ci]['strain_fibres']
            strain_range = max(abs(x - y) for x, y in zip(e1, e2))
            props = fe.carrierProps(carrier)
            #fatigue B1 on the characteristic runs (gamma_a = gamma_m = 1.0, 7.2.3.1): the repeating cycle cooling -> reheat
            fat = None
            if case in (CASE_MIN, CASE_MAX):
                fat = elementFatigue(problem, m, mesh, e, ci, carrier, cool['elements'][e]['carriers'][ci],
                                     res['states'][2]['elements'][e]['carriers'][ci])
                _worstFatigue(problem, m, (m['model_pipe_id'], e, ci), fat, kind)
            fat_cols = (fat['s_t'], fat['s_p'], fat['dt'], m['fatigue']['cycles'], m['fatigue']['source'], fat['curve'],
                        fat['chk']['gamma_fat'], fat['chk']['damage'], fat['chk']['utilisation']) if fat else (None,) * 9
            for step, st in zip(fe.STEP_NAMES, res['states']):
                c_res = st['elements'][e]['carriers'][ci]
                checks = [fat['chk']] if fat else []
                if case == CASE_DESIGN:
                    checks += elementChecks(problem, m, kind, carrier, c_res, strain_range)
                    #EN 13941-1 eq. (39): wall force minus the pressure on the bore
                    p_d = (params['gamma_pressure'] or 1.0) * m['loads']['pressure']
                    n_eff[step] += props['A'] * c_res['sigma_m'] - p_d * props['Ai']
                    n_wall[step] += props['A'] * c_res['sigma_m']
                elif case == CASE_MAX and kind == 'pipe':
                    chk = productCheck(m, c_res)
                    checks += [chk] if chk else []
                util, rule, verdict = governing(checks)
                element_rows.append((mesh.xyz[a], mesh.xyz[b], m['model_pipe_id'], ci + 1, step, case, kind,
                                     mesh.el_i[e], c_res['sigma_ax'] / 1e6, c_res['sigma_b'] / 1e6,
                                     c_res['sigma_hoop'] / 1e6, c_res['sigma_eq'] / 1e6, stress_range / 1e6, util, rule)
                                    + fat_cols)
                for chk in checks:
                    #B1: one finding per pipe over both characteristic runs, written by calculate
                    if chk['rule'] != 'b1_fatigue':
                        _worst(worst, chk, m)
        if case == CASE_DESIGN and kind == 'pipe':
            compression[part[k]] = max(compression.get(part[k], 0.0), max(-n for n in n_eff.values()))
        if case == CASE_DESIGN:
            #what a held line end at a building has to take: the wall force of the pipe that ends there
            for nd in (a, b):
                if nd in held:
                    force = max(abs(n) for n in n_wall.values())
                    forces = problem.setdefault('end_forces', {})
                    if force > forces.get(held[nd], {'n': -1.0})['n']:
                        forces[held[nd]] = {'n': force, 'model_node_id': held[nd][0], 'model_pipe_id': m['model_pipe_id'],
                                            'line_id': m['line_id']}
    #C2 global (upheaval) buckling per member, EN 13941-1 6.5.9.2.2 eq. (37), (38)
    for mi, comp in compression.items():
        m = members[mi]
        if comp <= 0:
            continue
        q = memberSoil(problem, m, 'mu_max')['p_up']
        ei = sum(c['E'] * fe.carrierProps(c)['I'] for c in m['carriers'])
        n_cr = sc.criticalForce(ei, q, params['gamma_s'] or 1.1)
        _worst(worst, sc.limitCheck('c2_global_buckling', comp / 1e3, n_cr / 1e3, EN + ' 6.5.9.2.2 eq. (37), (38)'), m)
    #nodes: model node where the FE node is a route point
    node_member = {}
    for e, (a, b) in enumerate(mesh.el_nodes):
        node_member.setdefault(a, part[mesh.el_member[e]])
        node_member.setdefault(b, part[mesh.el_member[e]])
    pad_at = {}
    for e, (a, b) in enumerate(mesh.el_nodes):
        mi = part[mesh.el_member[e]]
        for start, length, thickness in pads.get(mi, ()):
            s = fe.elementPosition(mesh, e, mesh.members[mesh.el_member[e]])
            if start - 1e-6 <= s <= start + length + 1e-6:
                for nd in (a, b):
                    pad_at[nd] = (thickness * 1000, length)
    trib = model.trib
    for nd in range(model.n):
        point = mesh.node_point[nd]
        model_node = point[0] if isinstance(point, tuple) and len(point) == 2 and point[0] != 't' else None
        mi = node_member.get(nd)
        pid = members[mi]['model_pipe_id'] if mi is not None else None
        pad = pad_at.get(nd, (None, None))
        for step, st in zip(fe.STEP_NAMES, res['states']):
            u, ul, fl = st['u'][nd], st['u_local'][nd], st['spring_local'][nd]
            node_rows.append((mesh.xyz[nd], model_node, pid, step, case, u[0] * 1000, u[1] * 1000, u[2] * 1000,
                              ul[0] * 1000, ul[1] * 1000, fl[0], pad[0], pad[1]))
            #PUR compressive stress (7.3.1) and cushion stress (5.6.3) from the lateral soil reaction per metre
            if case == CASE_DESIGN and mi is not None and trib[nd] > 0:
                m = members[mi]
                p_line = abs(fl[1]) / trib[nd]
                _worst(worst, sc.check('pur_compression', p_line / sum(c['d_o'] for c in m['carriers']) / 1e6,
                                       params, sources, 'pur_compression_max_n7mm2'), m)
                if pad[0]:
                    _worst(worst, sc.check('cushion_stress', p_line / m['casing_d'] / 1e3, params, sources,
                                           'cushion_stress_max_kpa'), m)
    for (rule, pid), chk in worst.items():
        findings.append({'rule': rule, 'severity': 'error', 'model_pipe_id': pid, 'line_id': chk['line_id'], 'values': _values(chk)})
    #laying: leg movement at the ends of each member (lower friction), compensators (upper friction, sticking)
    if case == CASE_MIN:
        #free line ends at buildings: the largest movement over the load steps (lower friction moves most)
        for key, nd in building.items():
            if nd in held:
                continue
            mi = node_member.get(nd)
            problem.setdefault('end_moves', {})[key] = {
                'axial_mm': max(abs(st['u_local'][nd][0]) for st in res['states']) * 1000,
                'lateral_mm': max(abs(st['u_local'][nd][1]) for st in res['states']) * 1000,
                'model_node_id': key[0], 'line_id': members[mi]['line_id'] if mi is not None else None}
        for k, mi in enumerate(part):
            m = members[mi]
            ends = [mesh.node_of_point.get(m['from']), mesh.node_of_point.get(m['to'])]
            movement = max(abs(heat['u_local'][nd][0]) for nd in ends if nd is not None) * 1000
            for rule, severity, values in sc.layingFindings(None, max(m['loads']['temps']), m['twin'], params,
                                                            movement, m['prestressed_legs']):
                findings.append({'rule': rule, 'severity': severity, 'model_pipe_id': m['model_pipe_id'],
                                 'line_id': m['line_id'], 'values': values})
    elif case == CASE_MAX:
        slip = params['axial_slip_m'] or 0.0
        keys = {mesh.members[k]['from'] for k in range(len(mesh.members))} | {mesh.members[k]['to'] for k in range(len(mesh.members))}
        for key in keys:
            pt = problem['points'][key]
            if pt['override_kind'] != 'one_time_compensator':
                continue
            nd = mesh.node_of_point.get(key)
            restrained = nd is not None and abs(heat['u_local'][nd][0]) <= slip
            for rule, severity, values in compensatorChecks(problem, key, restrained):
                findings.append({'rule': rule, 'severity': severity, 'model_node_id': key[0], 'values': values})


# ---------------------------------------------------------------- write and state
def writeResults(cur, schema, result):
    """Replaces the result tables of the version in one transaction."""
    from psycopg2.extras import execute_values
    srid = sdb.versionSrid(cur, schema)

    def pz(c):
        return 'SRID={};POINT Z ({} {} {})'.format(srid, float(c[0]), float(c[1]), float(c[2]))

    def lz(a, b):
        return 'SRID={};LINESTRING Z ({} {} {}, {} {} {})'.format(srid, *[float(v) for v in (*a, *b)])
    cur.execute('BEGIN;')
    try:
        for table in sdb.RESULT_TABLES:
            cur.execute('TRUNCATE "{}".{} RESTART IDENTITY;'.format(schema, table))  # nosec B608
        execute_values(cur, """INSERT INTO "{}".statics_result_elements (geom, model_pipe_id, carrier, load_step, friction_case,
            kind, sif, sigma_ax_n7mm2, sigma_bend_n7mm2, sigma_hoop_n7mm2, sigma_eq_n7mm2, stress_range_n7mm2, utilisation,
            governing_check, fatigue_s_thermal_n7mm2, fatigue_s_pressure_n7mm2, fatigue_dt_model_k, fatigue_cycles,
            fatigue_cycles_source, fatigue_curve, gamma_fat, fatigue_damage, fatigue_utilisation) VALUES %s;""".format(schema),  # nosec B608
            [(lz(r[0], r[1]),) + tuple(_py(v) for v in r[2:]) for r in result['element_rows']],
            template='(ST_GeomFromEWKT(%s)' + ', %s' * 22 + ')', page_size=2000)
        execute_values(cur, """INSERT INTO "{}".statics_result_nodes (geom, model_node_id, model_pipe_id, load_step, friction_case,
            ux_mm, uy_mm, uz_mm, axial_mm, lateral_mm, axial_friction_n, pad_thickness_mm, pad_length_m) VALUES %s;""".format(schema),  # nosec B608
            [(pz(r[0]),) + tuple(_py(v) for v in r[1:]) for r in result['node_rows']],
            template='(ST_GeomFromEWKT(%s), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)', page_size=2000)
        for f in result['findings']:
            cur.execute("""INSERT INTO "{}".statics_result_findings (rule, severity, model_node_id, model_pipe_id, line_id, "values", text)
                VALUES (%s, %s, %s, %s, %s, %s, %s);""".format(schema),  # nosec B608
                        (f['rule'], f['severity'], f.get('model_node_id'), f.get('model_pipe_id'), f.get('line_id'),
                         json.dumps(f.get('values') or {}, default=_py), findingText(f)))
        #the location of a finding: its model node, else the middle of its model pipe (the findings layer draws it)
        cur.execute("""UPDATE "{0}".statics_result_findings f SET geom = n.geom FROM "{0}".statics_model_nodes n
            WHERE f.model_node_id = n.id AND f.geom IS NULL;""".format(schema))  # nosec B608
        cur.execute("""UPDATE "{0}".statics_result_findings f SET geom = ST_LineInterpolatePoint(p.geom, 0.5)
            FROM "{0}".statics_model_pipes p WHERE f.model_pipe_id = p.id AND f.geom IS NULL;""".format(schema))  # nosec B608
        rows = [r for r in result.get('flexible_rows') or []]
        if rows:
            execute_values(cur, """INSERT INTO "{}".statics_result_flexible (geom, model_pipe_id, carrier, line_id, system_type,
                series_id, t_max_c, t_source, pressure_bar, p_max_bar, lifetime_a, damage_per_a, extrapolated, run_length_m,
                sigma_ax_n7mm2, sigma_max_n7mm2, utilisation, governing_check) VALUES %s;""".format(schema),  # nosec B608
                [tuple(_py(v) for v in r) for r in rows],
                template='(ST_GeomFromEWKT(%s)' + ', %s' * 17 + ')', page_size=2000)
        cur.execute("""INSERT INTO "{}".statics_result_run (model_fingerprint, solver_fingerprint, parameters, summary, status)
            VALUES (%s, %s, %s, %s, %s);""".format(schema),  # nosec B608
                    (result['model_fingerprint'], result['solver_fingerprint'],
                     json.dumps(result['summary']['parameters'], default=_py), json.dumps(result['summary'], default=_py),
                     'partial' if result['summary']['not_converged'] else 'ok'))
        cur.execute('COMMIT;')
    except Exception:
        cur.execute('ROLLBACK;')
        raise


def _py(v):
    """numpy scalars to Python numbers for psycopg2 and json."""
    if hasattr(v, 'item'):
        return v.item()
    return v


def lastRun(cur, schema):
    cur.execute("""SELECT * FROM "{}".statics_result_run ORDER BY id DESC LIMIT 1;""".format(schema))  # nosec B608
    return cur.fetchone()


def resultState(cur, schema):
    """missing, current or out of date (the model is not current, or the model or the solver inputs changed)."""
    run = lastRun(cur, schema)
    if run is None:
        return sdb.STATE_MISSING
    build = sdb.lastBuild(cur, schema)
    if (sdb.modelState(cur, schema) != sdb.STATE_CURRENT or build is None or build['fingerprint'] != run['model_fingerprint']
            or sdb.solverFingerprint(cur, schema) != run['solver_fingerprint']):
        return sdb.STATE_OUT_OF_DATE
    return sdb.STATE_CURRENT


def resultsText(cur, schema):
    """What the stored results are: version, time and whether they are out of date; None without a calculation."""
    from .translations import tr_msg
    run = lastRun(cur, schema)
    if run is None:
        return None
    text = tr_msg('Results of {}, calculated {}.').format(schema, run['run_at'].strftime('%Y-%m-%d %H:%M'))
    if resultState(cur, schema) == sdb.STATE_OUT_OF_DATE:
        text += ' ' + tr_msg('The results are out of date: the model or the inputs changed since; calculate again.')
    return text


# ---------------------------------------------------------------- result views (change statics-result-layers)
VIEW_ENVELOPE = 'envelope'
FRICTION_CASES = (CASE_MIN, CASE_DESIGN, CASE_MAX)


def resultViews():
    """The envelope, then every load step with every friction case as (step, case)."""
    return [VIEW_ENVELOPE] + [(s, c) for s in fe.STEP_NAMES for c in FRICTION_CASES]


def _schema(schema):
    if '"' in schema:
        raise ValueError('invalid schema name {!r}'.format(schema))
    return '"{}"'.format(schema)


def _stepFilter(view):
    #only the fixed step and case names reach the SQL: the layer URI is a plain string, so no driver quoting is at hand
    step, case = view
    if step not in fe.STEP_NAMES or case not in FRICTION_CASES:
        raise ValueError('unknown result view {!r}'.format(view))
    return "load_step = '{}' AND friction_case = '{}'".format(step, case)


def elementsSql(schema, view=VIEW_ENVELOPE):
    """Element rows of a view: the envelope keeps per element and carrier the row of the highest utilisation."""
    table = '{}.statics_result_elements'.format(_schema(schema))
    if view == VIEW_ENVELOPE:
        #rows of one element share its geometry (one mesh per run); rows without a verdict sort last. The id breaks
        #ties (heat-up and reheat are equal in an elastic part): the layer and the lists must pick the same row
        return ('SELECT DISTINCT ON (model_pipe_id, carrier, ST_AsEWKB(geom)) * FROM {} '
                'ORDER BY model_pipe_id, carrier, ST_AsEWKB(geom), utilisation DESC NULLS LAST, id').format(table)  # nosec B608
    return 'SELECT * FROM {} WHERE {}'.format(table, _stepFilter(view))  # nosec B608


def fatigueSql(schema):
    """Fatigue envelope: per element and carrier the characteristic row of the highest fatigue utilisation."""
    return ('SELECT DISTINCT ON (model_pipe_id, carrier, ST_AsEWKB(geom)) * FROM {}.statics_result_elements '
            'WHERE fatigue_cycles IS NOT NULL '
            'ORDER BY model_pipe_id, carrier, ST_AsEWKB(geom), fatigue_utilisation DESC NULLS LAST, id').format(_schema(schema))  # nosec B608


def padsSql(schema, view=VIEW_ENVELOPE):
    """Result nodes with a pad; the envelope keeps per node and pipe the row of the largest displacement."""
    table = '{}.statics_result_nodes'.format(_schema(schema))
    columns = '*, sqrt(coalesce(ux_mm, 0)^2 + coalesce(uy_mm, 0)^2 + coalesce(uz_mm, 0)^2) AS displacement_mm'
    if view == VIEW_ENVELOPE:
        return ('SELECT DISTINCT ON (model_pipe_id, ST_AsEWKB(geom)) {} FROM {} WHERE pad_thickness_mm > 0 '
                'ORDER BY model_pipe_id, ST_AsEWKB(geom), displacement_mm DESC, id').format(columns, table)  # nosec B608
    return 'SELECT {} FROM {} WHERE pad_thickness_mm > 0 AND {}'.format(columns, table, _stepFilter(view))  # nosec B608


def findingsSql(schema):
    return 'SELECT * FROM {}.statics_result_findings'.format(_schema(schema))  # nosec B608


def flexibleSql(schema):
    """Rows of the flexible and plastic pipes (change statics-plastic-flexible); not switched by the view."""
    return 'SELECT * FROM {}.statics_result_flexible'.format(_schema(schema))  # nosec B608


def _num(v):
    return None if v is None else float(v)


def pipeRows(cur, schema, view=VIEW_ENVELOPE):
    """Per pipe and carrier the worst element of the view and the highest fatigue utilisation, worst first."""
    cur.execute("""SELECT DISTINCT ON (e.model_pipe_id, e.carrier) e.id, e.model_pipe_id, e.carrier, p.line_id,
            e.governing_check, e.load_step, e.friction_case, e.utilisation
        FROM ({}) e LEFT JOIN {}.statics_model_pipes p ON p.id = e.model_pipe_id
        ORDER BY e.model_pipe_id, e.carrier, e.utilisation DESC NULLS LAST, e.id;""".format(elementsSql(schema, view), _schema(schema)))  # nosec B608
    rows = [dict(r) for r in cur.fetchall()]
    cur.execute("""SELECT DISTINCT ON (model_pipe_id, carrier) model_pipe_id, carrier, fatigue_utilisation, fatigue_cycles,
            fatigue_cycles_source
        FROM ({}) f ORDER BY model_pipe_id, carrier, fatigue_utilisation DESC NULLS LAST;""".format(fatigueSql(schema)))  # nosec B608
    fatigue = {(r['model_pipe_id'], r['carrier']): r for r in cur.fetchall()}
    for r in rows:
        f = fatigue.get((r['model_pipe_id'], r['carrier'])) or {}
        r['kind'] = 'elements'
        r['utilisation'] = _num(r['utilisation'])
        r['fatigue_utilisation'] = _num(f.get('fatigue_utilisation'))
        r['fatigue_cycles'] = _num(f.get('fatigue_cycles'))
        r['fatigue_cycles_source'] = f.get('fatigue_cycles_source')
    #flexible and plastic pipes: one row each, without step and case (change statics-plastic-flexible)
    cur.execute("""SELECT id, model_pipe_id, carrier, line_id, governing_check, utilisation FROM ({}) x;""".format(flexibleSql(schema)))  # nosec B608
    for r in cur.fetchall():
        rows.append({'id': r['id'], 'model_pipe_id': r['model_pipe_id'], 'carrier': r['carrier'], 'line_id': r['line_id'],
                     'governing_check': r['governing_check'], 'load_step': None, 'friction_case': None,
                     'utilisation': _num(r['utilisation']), 'fatigue_utilisation': None, 'fatigue_cycles': None,
                     'fatigue_cycles_source': None, 'kind': 'flexible'})
    rows.sort(key=lambda r: (r['utilisation'] is None, -(r['utilisation'] or 0),
                             r['fatigue_utilisation'] is None, -(r['fatigue_utilisation'] or 0)))
    return rows


def findingRows(cur, schema):
    """Findings with their stored text, errors first."""
    cur.execute("""SELECT id, rule, severity, model_node_id, model_pipe_id, line_id, text FROM {}.statics_result_findings
        ORDER BY severity <> 'error', rule, id;""".format(_schema(schema)))  # nosec B608
    return [dict(r) for r in cur.fetchall()]


def padRows(cur, schema):
    """Pads of the last run with the largest lateral displacement they take up (the mu_min run sizes them)."""
    run = lastRun(cur, schema)
    if run is None:
        return []
    summary = run['summary'] or {}
    if isinstance(summary, str):
        summary = json.loads(summary)
    cur.execute("""SELECT model_pipe_id, pad_thickness_mm, pad_length_m, max(abs(lateral_mm)) AS movement_mm
        FROM {}.statics_result_nodes WHERE pad_thickness_mm > 0 AND friction_case = %s
        GROUP BY model_pipe_id, pad_thickness_mm, pad_length_m;""".format(_schema(schema)), (CASE_MIN,))  # nosec B608
    movement = {(r['model_pipe_id'], round(float(r['pad_thickness_mm']), 3), round(float(r['pad_length_m']), 3)): _num(r['movement_mm'])
                for r in cur.fetchall()}
    rows = []
    for p in summary.get('pads') or []:
        key = (p['model_pipe_id'], round(float(p['thickness_mm']), 3), round(float(p['length_m']), 3))
        rows.append({'model_pipe_id': p['model_pipe_id'], 'line_id': p.get('line_id'), 'start_m': _num(p.get('start_m')),
                     'length_m': _num(p['length_m']), 'thickness_mm': _num(p['thickness_mm']), 'movement_mm': movement.get(key)})
    return rows


def padSums(rows):
    """Total pad length per thickness, thinnest first."""
    sums: dict = {}
    for r in rows:
        sums[r['thickness_mm']] = sums.get(r['thickness_mm'], 0.0) + (r['length_m'] or 0.0)
    return sorted(sums.items())


# ---------------------------------------------------------------- texts
def ruleLabels():
    """{code: short name} of the finding rules and governing checks."""
    from .translations import tr_msg
    return {
        'a1_membrane': tr_msg('A1 membrane stress'), 'a1_resulting': tr_msg('A1 resulting equivalent stress'),
        'a2_ratcheting': tr_msg('A2 ratcheting'), 'b1_fatigue': tr_msg('B1 fatigue'),
        'c1_strain_range': tr_msg('C1 strain range'), 'c1_uniform_strain': tr_msg('C1 uniform strain'),
        'c2_global_buckling': tr_msg('C2 global buckling'), 'product_axial_stress': tr_msg('axial stress (manufacturer)'),
        'pur_shear': tr_msg('PUR shear stress'), 'pur_compression': tr_msg('PUR compressive stress'),
        'cushion_stress': tr_msg('stress on the expansion pad'), 'pressure': tr_msg('internal pressure'),
        'kink_angle': tr_msg('small angular deviation'), 'cold_laying_too_hot': tr_msg('cold laying too hot'),
        'cover_minimum': tr_msg('minimum cover'), 'compensator_in_bend': tr_msg('compensator in a bend'),
        'compensator_not_restrained': tr_msg('compensator not restrained'),
        'compensator_straight_length': tr_msg('compensator: straight length'),
        'compensator_stretch_ends': tr_msg('compensator: ends of the stretch'), 'compensator_travel': tr_msg('compensator travel'),
        'compensator_without_spring_rate': tr_msg('compensator without spring rate'),
        'laying_method_unknown': tr_msg('laying method unknown'), 'laying_method_unsupported': tr_msg('laying method not supported'),
        'legs_need_prestress': tr_msg('legs need prestressing'), 'not_converged': tr_msg('not converged'),
        'pad_too_thick': tr_msg('expansion pad too thick'), 'connection_not_calculated': tr_msg('connection not calculated'),
        'flex_temperature_peak': tr_msg('peak temperature'), 'flex_temperature_continuous': tr_msg('continuous temperature'),
        'flex_temperature_min': tr_msg('lowest temperature'), 'flex_pressure': tr_msg('pressure limit'),
        'flex_lifetime': tr_msg('lifetime (Miner)'), 'flex_axial_stress': tr_msg('axial stress (friction-limited)'),
        'transition_movement': tr_msg('movement at the transition'), 'transition_rigid_piece': tr_msg('rigid piece after the tee'),
        'end_movement': tr_msg('movement of a free line end at a building'),
    }


def ruleLabel(rule):
    """an unknown code stays as it is"""
    return ruleLabels().get(rule, rule or '')


def verdictLabel(verdict):
    from .translations import tr_msg
    return {'pass': tr_msg('passed'), 'fail': tr_msg('failed'), 'not confirmed': tr_msg('limit not confirmed'),
            'no data': tr_msg('no data')}.get(verdict, verdict or '')


def severityLabel(severity):
    from .translations import tr_msg
    return {'error': tr_msg('error'), 'warning': tr_msg('warning')}.get(severity, severity or '')


def elementKindLabel(kind):
    from .translations import tr_msg
    return {'pipe': tr_msg('straight pipe'), 'bend': tr_msg('bend'), 'kink': tr_msg('kink'), 'tee': tr_msg('tee')}.get(kind, kind or '')


def findingText(f):
    from .translations import tr_msg
    v = f.get('values') or {}
    rule = f['rule']
    where = tr_msg('line {}').format(f['line_id']) if f.get('line_id') is not None else tr_msg('node {}').format(f.get('model_node_id'))
    texts = {
        'a1_membrane': tr_msg('{}: membrane stress {:.0f} N/mm2 above {:.0f} N/mm2 ({}).'),
        'a1_resulting': tr_msg('{}: resulting equivalent stress {:.0f} N/mm2 above {:.0f} N/mm2 ({}).'),
        'a2_ratcheting': tr_msg('{}: axial strain {:.5f} above the ratcheting limit {:.5f} ({}).'),
        'c1_uniform_strain': tr_msg('{}: axial strain {:.5f} above the local buckling limit {:.5f} ({}).'),
        'c1_strain_range': tr_msg('{}: axial strain range {:.5f} above the local buckling limit {:.5f} ({}).'),
        'c2_global_buckling': tr_msg('{}: compressive force {:.0f} kN above the critical force {:.0f} kN, upheaval buckling ({}).'),
        'pur_compression': tr_msg('{}: PUR compressive stress {:.3f} N/mm2 above {:.3f} N/mm2 ({}).'),
        'cushion_stress': tr_msg('{}: expansion cushion stress {:.0f} kPa above {:.0f} kPa ({}).'),
        'kink_angle': tr_msg('{}: angular deviation {:.1f} deg above {:.1f} deg ({}).'),
        'product_axial_stress': tr_msg('{}: axial stress {:.0f} N/mm2 above the manufacturer value {:.0f} N/mm2 ({}).'),
        'pur_shear': tr_msg('{}: PUR shear stress {:.3f} N/mm2 above {:.3f} N/mm2 ({}), the cover is too deep.'),
        'cover_minimum': tr_msg('{}: cover {:.2f} m below the minimum {:.2f} m ({}).'),
        'pressure': tr_msg('{}: pressure {:.1f} bar above {:.1f} bar ({}).'),
    }
    if rule in texts:
        return texts[rule].format(where, v.get('value') or 0, v.get('limit') or 0, v.get('source') or '')
    flex = {
        'flex_temperature_peak': tr_msg('{}: highest temperature {:.0f} degC above the peak limit {:.0f} degC ({}).'),
        'flex_temperature_continuous': tr_msg('{}: design temperature {:.0f} degC above the continuous limit {:.0f} degC ({}).'),
        'flex_temperature_min': tr_msg('{}: lowest temperature {:.0f} degC below {:.0f} degC ({}).'),
        'flex_pressure': tr_msg('{}: pressure {:.1f} bar above {:.1f} bar ({}).'),
        'flex_axial_stress': tr_msg('{}: axial stress {:.0f} N/mm2 above {:.0f} N/mm2 ({}).'),
        'transition_rigid_piece': tr_msg('{}: rigid piece of {:.1f} m between the tee and the flexible pipe, at least {:.1f} m needed ({}).'),
    }
    if rule in flex:
        return flex[rule].format(where, v.get('value') or 0, v.get('limit') or 0, v.get('source') or '')
    if rule == 'flex_lifetime':
        text = tr_msg('{}: lifetime {:.1f} years below the service life of {:.0f} years, utilisation {:.2f} ({}).').format(
            where, v.get('value') or 0, v.get('limit') or 0, v.get('utilisation') or 0, v.get('source') or '')
        return text + (' ' + tr_msg('The permissible times are extrapolated beyond the pressure ratings.') if v.get('extrapolated') else '')
    if rule == 'transition_movement':
        if v.get('verdict') == 'not calculated':
            return tr_msg('{}: transition to a flexible pipe, the movement of the rigid end is not calculated.').format(where)
        if v.get('verdict') == 'fail':
            return tr_msg('{}: the rigid end at the transition moves {:.0f} mm (axial {:.0f}, lateral {:.0f}), more than {:.0f} mm ({}).').format(
                where, v.get('value') or 0, v.get('axial_mm') or 0, v.get('lateral_mm') or 0, v.get('limit') or 0, v.get('source') or '')
        return tr_msg('{}: the rigid end at the transition moves {:.0f} mm (axial {:.0f}, lateral {:.0f}); no limit is confirmed ({}).').format(
            where, v.get('value') or 0, v.get('axial_mm') or 0, v.get('lateral_mm') or 0, v.get('source') or '')
    if rule == 'end_movement':
        if v.get('verdict') == 'fail':
            return tr_msg('{}: the free line end at the building moves {:.0f} mm (axial {:.0f}, lateral {:.0f}), more than {:.0f} mm ({}).').format(
                where, v.get('value') or 0, v.get('axial_mm') or 0, v.get('lateral_mm') or 0, v.get('limit') or 0, v.get('source') or '')
        return tr_msg('{}: the free line end at the building moves {:.0f} mm (axial {:.0f}, lateral {:.0f}); no limit is confirmed ({}).').format(
            where, v.get('value') or 0, v.get('axial_mm') or 0, v.get('lateral_mm') or 0, v.get('source') or '')
    if rule == 'b1_fatigue':
        return tr_msg('{}: fatigue utilisation {:.2f}, Miner sum {:.3f} above 1/gamma_fat {:.3f}; stress range {:.0f} N/mm2, {:.0f} cycles ({}), {}, class {} ({}).').format(
            where, v.get('utilisation') or 0, v.get('value') or 0, v.get('limit') or 0, v.get('s') or 0, v.get('cycles') or 0,
            cyclesSourceText(v.get('cycles_source')), curveText(v.get('curve')), v.get('project_class'), v.get('source') or '')
    other = {
        'pad_too_thick': tr_msg('{}: pad of {:.0f} mm needed, more than {:.0f} mm; prestress the legs or lengthen the leg.'),
        'cold_laying_too_hot': tr_msg('{}: cold laying at {:.0f} degC above {:.0f} degC.'),
        'legs_need_prestress': tr_msg('{}: leg movement {:.0f} mm above {:.0f} mm; the legs must be prestressed.'),
        'compensator_travel': tr_msg('{}: one-time compensator travel {:.0f} mm above {:.0f} mm.'),
        'compensator_straight_length': tr_msg('{}: one-time compensator with {:.1f} m straight pipe on a side, at least {:.0f} m needed.'),
    }
    if rule in other:
        return other[rule].format(where, v.get('value') or 0, v.get('limit') or 0)
    plain = {
        'laying_method_unknown': tr_msg('{}: unknown laying method {}.').format(where, v.get('method')),
        'laying_method_unsupported': tr_msg('{}: laying method {} is not supported, the section is not calculated.').format(where, v.get('method')),
        'compensator_without_spring_rate': tr_msg('{}: compensator without spring rate, treated as rigid pipe.').format(where),
        'compensator_not_restrained': tr_msg('{}: one-time compensator outside the restrained zone.').format(where),
        'compensator_in_bend': tr_msg('{}: one-time compensator in a bend.').format(where),
        'compensator_stretch_ends': tr_msg('{}: one-time compensator stretch without an expansion leg or fixed point at both ends.').format(where),
        'not_converged': tr_msg('{}: the part was not calculated ({}).').format(where, v.get('message')),
    }
    return plain.get(rule, '{}: {}'.format(where, rule))


def cyclesSourceText(source):
    from .translations import tr_msg
    return {sf.SOURCE_SIMULATION: tr_msg('simulation'), sf.SOURCE_LOWER: tr_msg('Table 14 lower end'),
            sf.SOURCE_UPPER: tr_msg('Table 14 upper end, no simulation results')}.get(source, source or '')


def curveText(curve):
    from .translations import tr_msg
    return {'butt_weld': tr_msg('curve 1 (butt weld)'), 'fillet_weld': tr_msg('curve 2 (fillet weld)')}.get(curve, curve or '')


def fatigueReport(fatigue):
    """Lines of the section 'Fatigue (B1)' of the report."""
    from .translations import tr_msg
    lines = ['', tr_msg('Fatigue (B1, EN 13941-1 6.7, 7.2.3), service life {:g} years').format(fatigue['service_life_a'])]
    lines.append(tr_msg('Equivalent full cycles at 110 K per line:'))
    lines.extend('  ' + tr_msg('line {}: {:.0f} ({}; Table 14 row {})').format(
        lid, v['cycles'], cyclesSourceText(v['source']), sf.table14Row(v['line_type'])) for lid, v in fatigue['lines'].items())
    if fatigue['worst']:
        lines.append(tr_msg('Highest utilisations:'))
        lines.extend('  ' + tr_msg('line {}, pipe row {} ({}): stress range {:.0f} N/mm2 (pressure part {:.0f}), {:.0f} cycles, {}, class {}: {:.2f}').format(
            w['line_id'], w['model_pipe_id'], w['kind'], w['s'], w['s_p'], w['cycles'], curveText(w['curve']), w['class'],
            w['utilisation']) for w in fatigue['worst'])
    lines.extend('  ' + tr_msg('line {}: project class {} raised to {} by the section override').format(
        r['line_id'], r['computed'], r['applied']) for r in fatigue['raised_classes'])
    lines.extend('  ' + tr_msg('line {}: override class {} below the computed class {}, ignored').format(
        r['line_id'], r['override'], r['computed']) for r in fatigue['ignored_overrides'])
    lines.append(tr_msg('Stress ranges are pseudo-elastic and scaled in proportion to the temperature range (EN 13941-1 eq. 70).'))
    lines.append(tr_msg('Not checked: fixing bars of twin pipes (Annex E) and high cycle fatigue (B2).'))
    return lines


def assumptionsReport(summary):
    """Lines of the assumptions of a stored run (text report)."""
    from .translations import tr_msg
    params = summary.get('parameters') or {}
    info = summary.get('assumptions') or {}
    rows = assumptionRows({k: v.get('value') for k, v in params.items()}, {k: v.get('source') for k, v in params.items()},
                          info.get('simulated'))
    lines = [tr_msg('Assumptions') + ':']
    lines.extend('  {}: {} ({})'.format(*row) for row in rows)
    lines.append('  ' + overridesText(info.get('section_overrides', 0), info.get('point_overrides', 0)))
    return lines


def buildingEndsReport(ends):
    """Lines on the line ends at buildings of a stored run."""
    from .translations import tr_msg
    if not ends or not (ends.get('held') or ends.get('free')):
        return []
    lines = ['', tr_msg('Line ends at buildings: {} held, {} free.').format(ends.get('held', 0), ends.get('free', 0))]
    force = ends.get('largest_force')
    if force:
        lines.append('  ' + tr_msg('Largest axial force on a held end: {:.0f} kN (node {}, line {}).').format(
            force['kn'], force['model_node_id'], force['line_id']))
    for e in ends.get('free_ends') or []:
        if e['axial_mm'] is None:
            lines.append('  ' + tr_msg('node {}: movement not calculated').format(e['model_node_id']))
        else:
            lines.append('  ' + tr_msg('node {}: axial {:.0f} mm, lateral {:.0f} mm ({})').format(
                e['model_node_id'], e['axial_mm'], e['lateral_mm'], verdictLabel(e['verdict'])))
    limit = ends.get('movement_limit') or {}
    if ends.get('free') and (limit.get('value') is None or str(limit.get('source') or '').startswith(sc.TO_CONFIRM)):
        lines.append('  ' + tr_msg('The movement limit of a free line end is not confirmed (end_max_movement_mm): the movements are reported without a verdict.'))
    return lines


def flexibleReport(flexible):
    """Lines of the report section on the flexible and plastic pipes and their transitions."""
    from .translations import tr_msg
    if not flexible.get('pipes') and not flexible.get('transitions'):
        return []
    lines = ['', tr_msg('Flexible and plastic pipes') + ':',
             '  ' + tr_msg('{} pipe rows on {} lines checked against the limits of their series (temperature, pressure, lifetime after ISO 13760, axial stress of metal pipes).').format(
                 flexible.get('pipes', 0), flexible.get('lines', 0))]
    worst = [w for w in flexible.get('worst') or [] if w['utilisation'] is not None]
    if worst:
        lines.append('  ' + tr_msg('Highest utilisations:'))
        lines.extend('    ' + tr_msg('line {}, pipe row {} ({}): {} {:.2f}').format(
            w['line_id'], w['model_pipe_id'], w['system_type'], w['check'], w['utilisation']) for w in worst)
    transitions = flexible.get('transitions') or []
    if transitions:
        lines.append('  ' + tr_msg('Transitions to rigid pipes: {}').format(len(transitions)))
        for t in transitions:
            if t['axial_mm'] is None:
                lines.append('    ' + tr_msg('node {}: movement not calculated').format(t['model_node_id']))
            else:
                lines.append('    ' + tr_msg('node {}: axial {:.0f} mm, lateral {:.0f} mm ({})').format(
                    t['model_node_id'], t['axial_mm'], t['lateral_mm'], t['verdict']))
    limit = flexible.get('movement_limit') or {}
    if limit.get('value') is None or str(limit.get('source') or '').startswith(sc.TO_CONFIRM):
        lines.append('  ' + tr_msg('The movement limit at transitions is not confirmed (transition_max_movement_mm): the movements are reported without a verdict.'))
    angle = flexible.get('free_end_angle_deg') or {}
    lines.append('  ' + tr_msg('A straight run of a flexible metal pipe ends at bends of at least {:.0f} deg ({}).').format(
        angle.get('value') or 30.0, angle.get('source') or ''))
    for n in flexible.get('not_checked') or []:
        lines.append('  ' + tr_msg('line {}, pipe row {}: {} not checked ({})').format(n['line_id'], n['model_pipe_id'], n['check'], n['reason']))
    return lines


def formatReport(summary, findings):
    """(summary text, details) of a calculation for the user."""
    from .translations import tr_msg
    by_rule = summary['findings_by_rule']
    text = tr_msg('Statics calculated: {} parts, {} pipe rows, {} element results, {} findings.').format(
        summary['parts'], summary['members'], summary['elements'], sum(by_rule.values()))
    text += '\n' + tr_msg('Checks after {}, including fatigue (B1).').format(summary.get('standard', EN))
    classes = summary.get('project_classes') or {}
    lines = assumptionsReport(summary) + buildingEndsReport(summary.get('building_ends'))
    lines += ['', tr_msg('Project classes (EN 13941-1 Figure 1)') + ': ' + ', '.join(
        '{} {}'.format(c, len(v)) for c, v in classes.items())]
    lines.extend('  {}: {}'.format(c, ', '.join(str(x) for x in v[:50])) for c, v in classes.items() if v)
    if summary.get('fatigue'):
        lines.extend(fatigueReport(summary['fatigue']))
    if summary.get('flexible'):
        lines.extend(flexibleReport(summary['flexible']))
    lines.append('')
    lines.append(tr_msg('Parameters') + ':')
    lines.extend('  {} = {} ({})'.format(k, '' if v['value'] is None else '{:g}'.format(v['value']), v['source'] or '')
                 for k, v in summary['parameters'].items())
    if summary['twin_without_results']:
        lines.append('')
        lines.append(tr_msg('Twin pipes without simulation results: both carriers at the design temperature, the bending from their temperature difference is not included.'))
    if summary['skipped_lines']:
        lines.append('')
        lines.append('{} ({})'.format(tr_msg('Skipped lines'), len(summary['skipped_lines'])))
        lines.extend('  ' + tr_msg('line {}: {}').format(s['line_id'], s['reason']) for s in summary['skipped_lines'])
    if summary['not_converged']:
        lines.append('')
        lines.append('{} ({})'.format(tr_msg('Parts not converged'), len(summary['not_converged'])))
        lines.extend('  {}: {}'.format(p['members'][:10], p['message']) for p in summary['not_converged'])
    if summary['pads']:
        lines.append('')
        lines.append('{} ({})'.format(tr_msg('Expansion pads'), len(summary['pads'])))
        lines.extend('  ' + tr_msg('line {}, pipe row {}: {:.0f} mm over {:.0f} m from {:.1f} m').format(
            p['line_id'], p['model_pipe_id'], p['thickness_mm'], p['length_m'], p['start_m']) for p in summary['pads'])
    if findings:
        lines.append('')
        lines.append('{} ({})'.format(tr_msg('Findings'), len(findings)))
        lines.extend('  ' + findingText(f) for f in findings)
    return text, '\n'.join(lines)
