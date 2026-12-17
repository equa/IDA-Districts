# coding=utf-8
"""Pipe potential of a version (OpenSpec change pipe-potential, D4, D6, D7, D11): the inputs from the result tables,
the result table pipe_potential and versions/<version>/pipe_potential.json. The calculation itself is in
pipe_potential.py (no DB)."""
import datetime
import json
import os
from collections import defaultdict

import numpy as np

from .flow_tracing import getNetworkGraph
from .network_economics import periodSources, tableExists, timeSteps

# the same SQL as the pipe potential block of DB_versionTablesDefault.txt ($versionName$); test_pipe_potential_db checks it
POTENTIAL_TABLE_SQL = '''CREATE TABLE IF NOT EXISTS "$versionName$".pipe_potential
(
  id serial,
  lid integer,
  supply integer,
  return_seq integer,
  level text,
  mdot_kg_s numeric,
  time timestamp,
  period integer,
  criterion text,
  binding_lid integer,
  binding_seq integer,
  binding_cid integer,
  binding_epid integer,
  utilisation numeric,
  approximate boolean DEFAULT false,
  reason text,
  dt_sim_k numeric,
  CONSTRAINT pipe_potential_pkey PRIMARY KEY (id)
);'''

PLANT_LIMIT_COLUMN = 'dp_max_bar'
FILE_NAME = 'pipe_potential.json'
LIMIT_KEYS = {'r_max': 'dp_spec_max_pa_m', 'v_max': 'v_max_m_s', 'dp_min': 'substation_dp_min_bar'}
SOURCE_DEFAULT, SOURCE_PROJECT = 'default (model checks)', 'project'
SIZING_V_MAX = 2.0  # m/s, the dynamic sizing's own default (it saves no limits), named in the tooltip


def potentialTableSql(schema):
    return POTENTIAL_TABLE_SQL.replace('$versionName$', schema)


def ensurePipePotential(cur, schema):
    """The result table and the plant limit of versions created before pipe-potential (D11); nothing else changes."""
    cur.execute(potentialTableSql(schema))
    cur.execute("""SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = 'energy_plants';""", (schema,))
    if cur.fetchone():
        cur.execute('ALTER TABLE "{}".energy_plants ADD COLUMN IF NOT EXISTS {} numeric;'.format(schema, PLANT_LIMIT_COLUMN))


# ---------------------------------------------------------------- limits (D6)
def defaultLimits():
    """{key: {'value', 'source'}} from the model checks; dp_min in bar as entered"""
    from .model_checks import DEFAULTS
    return {key: {'value': float(DEFAULTS[name]), 'source': SOURCE_DEFAULT} for key, name in LIMIT_KEYS.items()}


def solverLimits(limits):
    """the limits in the units of pipe_potential.calculate (dp_min bar -> Pa)"""
    return {'r_max': float(limits['r_max']['value']), 'v_max': float(limits['v_max']['value']),
            'dp_min': float(limits['dp_min']['value']) * 1e5}


# ---------------------------------------------------------------- inputs (D4)
def resultSources(cur, config):
    """(table -> [(source table, period or None)], period run): the weeks of a period run, else the plain tables of
    any simulated period (no weights: a minimum needs none)"""
    run = periodSources(cur, config)
    if run:
        ks = run[0]
        return (lambda table: [('{}_period{}'.format(table, k), k) for k in ks]), True
    return (lambda table: [(table, None)]), False


def timesOf(cur, schema, sources, table):
    """sorted steps of all source tables and the period of each step"""
    steps = {}
    for source, k in sources(table):
        if tableExists(cur, schema, source):
            for t in timeSteps(cur, schema, source):
                steps.setdefault(t, k)
    times = sorted(steps)
    return times, [steps[t] for t in times]


def seriesBySegment(cur, schema, sources, table, column, index, n, segment=None):
    """{fid: array} of a result column, averaged over the segments or of one segment"""
    out = {}
    where = ' WHERE segment = {}'.format(int(segment)) if segment is not None else ''
    for source, _ in sources(table):
        if not tableExists(cur, schema, source):
            continue
        cur.execute('SELECT fid, time, avg("{c}") AS v FROM "{s}"."{t}"{w} GROUP BY fid, time;'.format(c=column, s=schema, t=source, w=where))  # nosec B608
        for row in cur.fetchall():
            if row['v'] is None or row['time'] not in index:
                continue
            out.setdefault(row['fid'], np.zeros(n))[index[row['time']]] = float(row['v'])
    return out


def linePipeData(cur, schema):
    """{(lid, seq): {'d', 'k', 'length', 'p_max' [Pa]}} of the lines' bundle pipes with an inner diameter"""
    cur.execute("""SELECT l.id AS lid, bp.sequence AS seq, ST_Length(l.geom) AS length, p.innerpipediameter AS d,
        p.piperoughnessfactor AS k, p.p_max_bar
        FROM "{}".lines l JOIN public.bundle_pipes bp ON bp.pipe_bundle_type_id = l.pipe_bundle_type_id
        JOIN public.pipes p ON p.id = bp.pipe_id WHERE p.innerpipediameter > 0;""".format(schema))  # nosec B608
    return {(row['lid'], row['seq']): {'d': float(row['d']), 'k': float(row['k'] or 0.0), 'length': float(row['length'] or 0.0),
                                       'p_max': float(row['p_max_bar']) * 1e5 if row['p_max_bar'] else None} for row in cur.fetchall()}


def plantLimits(cur, schema):
    """{epid: dp_max [Pa] or None}"""
    cur.execute('SELECT id, {} AS dp FROM "{}".energy_plants ORDER BY id;'.format(PLANT_LIMIT_COLUMN, schema))  # nosec B608
    return {row['id']: float(row['dp']) * 1e5 if row['dp'] is not None else None for row in cur.fetchall()}


def loadInputs(cur, config, pair):
    """the inputs of pipe_potential.calculate for a pair and the missing outputs by name; None without line mass
    flows of the supply sequence"""
    schema = config['versionName']
    s, _ = pair
    sources, _ = resultSources(cur, config)
    times, periods = timesOf(cur, schema, sources, 'line_s_mdot${}'.format(s))
    if not times:
        return None
    n = len(times)
    index = {t: k for k, t in enumerate(times)}
    mdot, temp, pressure, missing = {}, {}, {}, []
    for seq in pair:
        for lid, arr in seriesBySegment(cur, schema, sources, 'line_s_mdot${}'.format(seq), '$mdot', index, n).items():
            mdot[(lid, seq)] = arr
        for lid, arr in seriesBySegment(cur, schema, sources, 'line_s_temp${}'.format(seq), '$temp', index, n).items():
            temp[(lid, seq)] = arr
        start = seriesBySegment(cur, schema, sources, 'line_s_p${}'.format(seq), '$p', index, n, segment=1)
        end = seriesBySegment(cur, schema, sources, 'line_s_p${}'.format(seq), '$p', index, n, segment=2)
        for lid in start:
            if lid in end:
                pressure[(lid, seq)] = (start[lid], end[lid])
    if not any(key[1] == s for key in temp):
        missing.append('temp_lines')
    if not pressure:
        missing.append('p_lines')
    return {'graph': getNetworkGraph(cur, config), 'pipes': linePipeData(cur, schema), 'mdot': mdot, 'temp': temp,
            'pressure': pressure or None, 'plants': plantLimits(cur, schema), 'times': times, 'periods': periods,
            'missing': missing}


def resultFingerprint(cur, config, pairs):
    """oids of the line result tables read: loading results recreates them (D6, out of date)"""
    schema = config['versionName']
    sources, _ = resultSources(cur, config)
    oids = []
    for s, r in pairs:
        for seq in (s, r):
            for prefix in ('line_s_mdot$', 'line_s_temp$', 'line_s_p$'):
                for source, _ in sources('{}{}'.format(prefix, seq)):
                    cur.execute('SELECT to_regclass(%s)::oid AS oid;', ('"{}"."{}"'.format(schema, source),))
                    oid = cur.fetchone()['oid']
                    oids.append(int(oid) if oid is not None else None)
    return oids


def defaultPairs(cur, config):
    """[{'supply', 'return', 'dt', 'dt_source'}] from the plants' connections (pipe_pairs), ΔT from their design
    temperatures"""
    from .pipe_pairs import getPlantConnections, suggestPairs
    from .pipe_potential import defaultDeltaT
    cur.execute('SELECT DISTINCT unnest(network) AS n FROM "{}".energy_plants ORDER BY 1;'.format(config['versionName']))  # nosec B608
    rows = []
    for row in cur.fetchall():
        rows.extend(getPlantConnections(cur, config, row['n']))
    pairs, _ = suggestPairs(rows)
    out = []
    for s, r, t_s, t_r in pairs:
        design = t_s is not None and t_r is not None and t_s != t_r
        out.append({'supply': s, 'return': r, 'dt': defaultDeltaT(t_s, t_r, cooling=design and t_s < t_r),
                    'dt_source': 'design' if design else 'default'})
    return out or [{'supply': 1, 'return': 2, 'dt': defaultDeltaT(None, None), 'dt_source': 'default'}]


# ---------------------------------------------------------------- results (D7)
def _plain(value):
    # psycopg2 writes a numpy scalar as its repr (np.float64(...)), which PostgreSQL reads as a schema name
    return value.item() if isinstance(value, np.generic) else value


def writeResults(cur, schema, results):
    """replaces all rows; results [(pair, {lid: {level: row}}, {lid: ΔT}, times, periods)]; the caller commits"""
    cur.execute('DELETE FROM "{}".pipe_potential;'.format(schema))  # nosec B608
    rows = []
    for (s, r), levels, dt_sim, times, periods in results:
        for lid, per in levels.items():
            for level, row in per.items():
                step = row['step']
                rows.append((lid, s, r, level, _plain(row['mdot']), times[step] if step is not None else None,
                             periods[step] if step is not None else None, row['criterion'], _plain(row['binding_lid']),
                             _plain(row['binding_seq']), _plain(row['binding_cid']), _plain(row['binding_epid']),
                             _plain(row['utilisation']), bool(row['approximate']), row['reason'], _plain(dt_sim.get(lid))))
    if rows:
        from psycopg2.extras import execute_values
        execute_values(cur, """INSERT INTO "{}".pipe_potential (lid, supply, return_seq, level, mdot_kg_s, time, period, criterion,
            binding_lid, binding_seq, binding_cid, binding_epid, utilisation, approximate, reason, dt_sim_k) VALUES %s;""".format(schema), rows)  # nosec B608
    return len(rows)


def readResults(cur, schema):
    """{(lid, supply, return_seq): {level: row}}"""
    if not tableExists(cur, schema, 'pipe_potential'):
        return {}
    cur.execute('SELECT * FROM "{}".pipe_potential ORDER BY lid, supply, level;'.format(schema))  # nosec B608
    out: dict = defaultdict(dict)
    for row in cur.fetchall():
        out[(row['lid'], row['supply'], row['return_seq'])][row['level']] = dict(row)
    return dict(out)


def savePlantLimits(cur, schema, limits):
    """limits {epid: bar or None} into energy_plants.dp_max_bar; the caller commits"""
    for epid, value in limits.items():
        cur.execute('UPDATE "{}".energy_plants SET {} = %s WHERE id = %s;'.format(schema, PLANT_LIMIT_COLUMN), (value, int(epid)))  # nosec B608


def runCalculation(cur, config, limits, pairs, progress=None, cancelled=None):
    """calculates every pair and replaces the table; returns {'rows', 'missing': {pair label: [outputs]}, 'skipped':
    [pair labels without results]} or None when cancelled (the table is then unchanged); the caller commits"""
    from .pipe_potential import calculate
    results, missing, skipped = [], {}, []
    solver = solverLimits(limits)
    for k, p in enumerate(pairs):
        pair = (int(p['supply']), int(p['return']))
        label = '{}/{}'.format(*pair)
        data = loadInputs(cur, config, pair)
        if data is None:
            skipped.append(label)
            continue
        if data['missing']:
            missing[label] = data['missing']
        share = (lambda f, k=k: progress((k + f) / len(pairs))) if progress else None
        out = calculate(data['graph'], data['pipes'], data['mdot'], data['temp'], data['pressure'], data['plants'], solver, pair,
                        progress=share, cancelled=cancelled)
        if out is None:
            return None
        results.append((pair, out[0], out[1], data['times'], data['periods']))
    if cancelled and cancelled():
        return None
    rows = writeResults(cur, config['versionName'], results)
    return {'rows': rows, 'missing': missing, 'skipped': skipped}


# ---------------------------------------------------------------- file (D6, D10)
def filePath(config):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', config['versionName'], FILE_NAME)


def loadState(config):
    """{'limits', 'pairs', 'calculation', 'validations'} of the version, the limits completed with the defaults"""
    path = filePath(config)
    state = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            state = json.load(f)
    limits = defaultLimits()
    limits.update(state.get('limits') or {})
    state['limits'] = limits
    state.setdefault('pairs', None)
    state.setdefault('calculation', None)
    state.setdefault('validations', {})
    return state


def saveState(config, state):
    path = filePath(config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1, default=str)


def calculationRecord(limits, pairs, fingerprint):
    return {'at': datetime.datetime.now().isoformat(timespec='seconds'), 'limits': {k: v['value'] for k, v in limits.items()},
            'pairs': [[p['supply'], p['return']] for p in pairs], 'fingerprint': fingerprint}


def outOfDate(state, limits, pairs, fingerprint):
    """reasons the stored results do not match: results loaded again, limits or pairs changed (ΔT only redraws)"""
    record = state.get('calculation')
    if not record:
        return ['not calculated']
    reasons = []
    if record.get('fingerprint') != fingerprint:
        reasons.append('results loaded after the calculation')
    if record.get('limits') != {k: v['value'] for k, v in limits.items()}:
        reasons.append('limits changed')
    if record.get('pairs') != [[p['supply'], p['return']] for p in pairs]:
        reasons.append('pairs changed')
    return reasons
