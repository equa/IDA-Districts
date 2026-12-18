# coding=utf-8
"""Comparison of a version with its ancestors (OpenSpec change version-comparison): the ancestor chain, geometric
matching of lines (pieces), customers and plants (nearest point), removed and changed elements, result differences of
one pair and the table of the generations. No Qt: the dialog, the report and the MCP tool call compare() and its
siblings with a cursor; nothing is written to the database."""
import re

DEFAULT_TOL = 0.5        # m, line buffer
DEFAULT_TOL_POINT = 2.0  # m, customers and plants
STATISTICS = ('min', 'mean', 'max', 'integral')
POINT_KINDS = ('customers', 'energy_plants')
# result tables of one value per feature and time step, by the feature table they belong to
RESULT_PREFIXES = (('customer_s_', 'customers'), ('energy_plant_s_', 'energy_plants'), ('line_s_', 'lines'))
_PERIOD_COPY = re.compile(r'_period\d+$')
_IDENT = re.compile(r'^[a-z0-9_$]+$')


def _schema(name):
    # the names are put into SQL as quoted identifiers; versions are [a-z0-9_] (sanitize_pg_identifier)
    if not name or not _IDENT.match(name):
        raise ValueError('invalid identifier: {!r}'.format(name))
    return name


# ---------------------------------------------------------------- chain
def ancestorChain(cur, version):
    """the ancestors of version whose schema exists, nearest first (mother, grandmother, ...)"""
    from .db import getParentVersion
    chain, seen = [], {version}
    parent = getParentVersion(cur, version)
    while parent and parent not in seen:
        chain.append(parent)
        seen.add(parent)
        parent = getParentVersion(cur, parent)
    return chain


def generations(cur, version, ancestor):
    """[g0 = ancestor, ..., gN = version]; ValueError when ancestor is not an ancestor of version"""
    chain = ancestorChain(cur, version)
    if ancestor not in chain:
        raise ValueError('{} is not an ancestor of {}'.format(ancestor, version))
    return list(reversed(chain[:chain.index(ancestor) + 1])) + [version]


def stageStarts(stages, gens):
    """{version: start year} of the generations listed in a 'Stages' table [{'version', 'start'}]; the stages are the
    children of the version that holds the table, so the table of the oldest generation is the one to pass"""
    return {s['version']: int(s['start']) for s in stages or [] if s.get('version') in gens and s.get('start') is not None}


def generationLabel(k, version, starts):
    return '{} ({})'.format(version, starts[version]) if version in starts else 'g{} {}'.format(k, version)


# ---------------------------------------------------------------- lines
_SPLIT_SQL = """WITH o AS (
    SELECT k, ST_GeomFromEWKT(g) AS geom, lid, net FROM unnest(%(g)s::text[], %(lid)s::int[], %(net)s::int[]) WITH ORDINALITY AS t(g, lid, net, k)
), c AS (
    -- an old line covers the piece only where it runs along it: a crossing or a touching end overlaps by at most
    -- about 2 tol (more for an oblique crossing), so overlaps of up to 4 tol (60 %% of a short piece) are no cover
    SELECT o.*, (SELECT ST_Union(b) FROM (SELECT ST_Buffer(ST_Force2D(p.geom), %(tol)s, 'endcap=flat') AS b FROM "{s}".lines p
                 WHERE p.network = o.net AND ST_DWithin(p.geom, o.geom, %(tol)s)) bp
                 WHERE ST_Length(ST_Intersection(o.geom, b)) > least(4 * %(tol)s, 0.6 * ST_Length(o.geom))) AS cover
    FROM o
), parts AS (
    SELECT lid, net, 'in' AS side, CASE WHEN cover IS NULL THEN NULL ELSE ST_CollectionExtract(ST_Intersection(geom, cover), 2) END AS g FROM c
    UNION ALL
    SELECT lid, net, 'out', CASE WHEN cover IS NULL THEN geom ELSE ST_CollectionExtract(ST_Difference(geom, cover), 2) END FROM c
)
SELECT lid, net, side, ST_AsEWKT(d.geom) AS g, ST_Length(d.geom) AS length
FROM parts, LATERAL ST_Dump(ST_LineMerge(ST_Multi(g))) d
WHERE g IS NOT NULL AND NOT ST_IsEmpty(g) AND ST_Length(d.geom) > 0;"""


def _lines(cur, schema):
    cur.execute('SELECT id, network, ST_AsEWKT(ST_Force2D(geom)) AS g, ST_Length(geom) AS length FROM "{}".lines '
                'WHERE geom IS NOT NULL ORDER BY id;'.format(_schema(schema)))  # nosec B608
    return [{'lid': int(r['id']), 'net': int(r['network'] or 0), 'g': r['g'], 'length': float(r['length'])} for r in cur.fetchall()]


def splitLines(cur, pieces, schema, tol):
    """(inside, outside): the pieces [{'lid', 'net', 'g' (EWKT)}] cut at the buffer of the lines of schema in the same
    network that run along them. An outside part shorter than tol is a sliver of a slightly shifted line and counts
    as inside."""
    if not pieces:
        return [], []
    cur.execute(_SPLIT_SQL.format(s=_schema(schema)), {'g': [p['g'] for p in pieces], 'lid': [p['lid'] for p in pieces],
                                                       'net': [p['net'] for p in pieces], 'tol': float(tol)})  # nosec B608
    inside, outside = [], []
    for r in cur.fetchall():
        part = {'lid': int(r['lid']), 'net': int(r['net']), 'g': r['g'], 'length': float(r['length'])}
        if r['side'] == 'in':
            inside.append(part)
        else:
            (outside if part['length'] >= tol else inside).append(part)
    return inside, outside


def linePieces(cur, gens, tol=DEFAULT_TOL):
    """the lines of gens[-1] as pieces [{'lid', 'net', 'g', 'length', 'generation'}]: the oldest generation from which
    on the piece lies, without a break, within tol of a line of the same network"""
    n = len(gens) - 1
    open_pieces, done = _lines(cur, gens[-1]), []
    for k in range(n - 1, -1, -1):
        open_pieces, outside = splitLines(cur, open_pieces, gens[k], tol)
        done += [dict(p, generation=k + 1) for p in outside]
    done += [dict(p, generation=0) for p in open_pieces]
    return done


_PARTNER_SQL = """SELECT DISTINCT ON (lid) lid, pid, length, overlap FROM (
    SELECT c.id AS lid, p.id AS pid, ST_Length(c.geom) AS length, ST_HausdorffDistance(c.geom, p.geom) AS distance,
        ST_Length(ST_Intersection(ST_Force2D(c.geom), ST_Buffer(ST_Force2D(p.geom), {tol!r}, 'endcap=flat'))) AS overlap
    FROM "{child}".lines c JOIN "{parent}".lines p ON p.network = c.network AND ST_DWithin(c.geom, p.geom, {tol!r})
) x ORDER BY lid, round(overlap::numeric, 2) DESC, distance"""


def partnerSql(child, parent, tol=DEFAULT_TOL):
    """SQL (lid, pid, overlap) of the line of parent with the longest overlap per line of child (equal overlaps, as of
    a parallel line within the tolerance, by the closest geometry); an overlap of at most
    4 tol (60 % of a short line) is a line that only touches or crosses (a branch at a junction) and is no partner"""
    return 'SELECT lid, pid, overlap FROM ({}) m WHERE overlap > least({!r}, 0.6 * length)'.format(
        _PARTNER_SQL.format(child=_schema(child), parent=_schema(parent), tol=float(tol)), 4 * float(tol))  # nosec B608


def parentDiameterSql(child, parent, tol=DEFAULT_TOL):
    """SQL (id, d) of the inner diameter of the pipe %s (sequence) of each line's partner in parent (pipe diameter
    style compared with the parent version, D8)"""
    return """SELECT m.lid AS id, pp.innerpipediameter::float8 AS d FROM ({}) m
    JOIN "{}".lines l ON l.id = m.pid
    JOIN public.bundle_pipes bp ON bp.pipe_bundle_type_id = l.pipe_bundle_type_id AND bp.sequence = %s
    JOIN public.pipes pp ON pp.id = bp.pipe_id WHERE pp.innerpipediameter IS NOT NULL;""".format(partnerSql(child, parent, tol), _schema(parent))  # nosec B608


def linePartners(cur, child, parent, tol=DEFAULT_TOL):
    """{lid of child: (pid of parent, overlap m)}"""
    cur.execute(partnerSql(child, parent, tol) + ';')
    return {int(r['lid']): (int(r['pid']), float(r['overlap'])) for r in cur.fetchall()}


# ---------------------------------------------------------------- points
def _columns(cur, schema, table):
    cur.execute("""SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s;""",
                (schema, table))
    return {r['column_name']: r['data_type'] for r in cur.fetchall()}


def loadColumns(cur, schema):
    """numeric attribute columns of the customers (loads, areas: added by the attribute dialogs)"""
    return sorted(c for c, t in _columns(cur, schema, 'customers').items()
                  if t in ('numeric', 'double precision', 'real', 'integer', 'bigint') and c not in ('id', 'template', 'submodel'))


def points(cur, schema, kind):
    """{id: {'g', 'template', <load columns>}} of the customers or energy plants"""
    assert kind in POINT_KINDS, kind
    extra = loadColumns(cur, schema) if kind == 'customers' else []
    cur.execute('SELECT id, template, ST_AsEWKT(ST_Force2D(geom)) AS g{} FROM "{}".{} WHERE geom IS NOT NULL ORDER BY id;'.format(
        ''.join(', "{}"'.format(c) for c in extra), _schema(schema), kind))  # nosec B608
    return {int(r['id']): dict(r) for r in cur.fetchall()}


def matchPoints(cur, newer, older, kind, tol_point=DEFAULT_TOL_POINT):
    """{id in newer: id in older}: nearest pairs within tol_point, each point in at most one pair (closest first)"""
    cur.execute("""SELECT a.id AS a, b.id AS b, ST_Distance(a.geom, b.geom) AS d FROM "{n}".{k} a JOIN "{o}".{k} b
    ON ST_DWithin(a.geom, b.geom, %s) ORDER BY d, a.id, b.id;""".format(n=_schema(newer), o=_schema(older), k=kind), (float(tol_point),))  # nosec B608
    pairs, used = {}, set()
    for r in cur.fetchall():
        if int(r['a']) not in pairs and int(r['b']) not in used:
            pairs[int(r['a'])] = int(r['b'])
            used.add(int(r['b']))
    return pairs


# ---------------------------------------------------------------- pairs of consecutive generations
def pairDifference(cur, newer, older, tol=DEFAULT_TOL, tol_point=DEFAULT_TOL_POINT):
    """what newer added and removed against older: line parts and points (with their attributes)"""
    _, added = splitLines(cur, _lines(cur, newer), older, tol)
    _, removed = splitLines(cur, _lines(cur, older), newer, tol)
    out = {'added_lines': added, 'removed_lines': removed}
    for kind in POINT_KINDS:
        new_points, old_points = points(cur, newer, kind), points(cur, older, kind)
        pairs = matchPoints(cur, newer, older, kind, tol_point)
        matched = set(pairs.values())
        out['added_' + kind] = [dict(p, id=i) for i, p in new_points.items() if i not in pairs]
        out['removed_' + kind] = [dict(p, id=i) for i, p in old_points.items() if i not in matched]
        out['pairs_' + kind] = pairs
    return out


def connectedLoad(customers):
    """sum of the customers' load attributes [kW] (columns *load_w), None without such a column"""
    total, found = 0.0, False
    for c in customers:
        for key, value in c.items():
            if key.endswith('load_w') and value is not None:
                total += float(value)
                found = True
    return round(total / 1000, 1) if found else None


def summaryRow(diff):
    return {'trench_added_m': round(sum(p['length'] for p in diff['added_lines']), 1),
            'trench_removed_m': round(sum(p['length'] for p in diff['removed_lines']), 1),
            'customers_added': len(diff['added_customers']), 'customers_removed': len(diff['removed_customers']),
            'plants_added': len(diff['added_energy_plants']), 'plants_removed': len(diff['removed_energy_plants']),
            'load_added_kw': connectedLoad(diff['added_customers'])}


def pointGenerations(pairs_by_step, newest):
    """{id of gN: origin generation} from the point pairs of each consecutive step (pairs_by_step[k] maps g(k+1) to gk):
    a point is as old as its unbroken chain of partners"""
    n = len(pairs_by_step)
    out = {}
    for i in newest:
        k, cur_id = n, i
        while k > 0 and cur_id in pairs_by_step[k - 1]:
            cur_id = pairs_by_step[k - 1][cur_id]
            k -= 1
        out[i] = k
    return out


def compare(cur, gens, tol=DEFAULT_TOL, tol_point=DEFAULT_TOL_POINT, progress=None):
    """the geometric comparison of the chain gens (g0 ... gN): pieces of gN by generation, the points of gN by
    generation, the removed elements of each step and the summary row of each generation"""
    def report(text):
        if progress:
            progress(text)
    n = len(gens) - 1
    report('lines')
    pieces = linePieces(cur, gens, tol)
    steps, removed, summary = [], [], [{'trench_added_m': None, 'trench_removed_m': None, 'customers_added': None, 'customers_removed': None,
                                        'plants_added': None, 'plants_removed': None, 'load_added_kw': None}]
    for k in range(n):
        report('{} - {}'.format(gens[k], gens[k + 1]))
        diff = pairDifference(cur, gens[k + 1], gens[k], tol, tol_point)
        steps.append(diff)
        summary.append(summaryRow(diff))
        removed += [{'kind': 'lines', 'g': p['g'], 'id': p['lid'], 'generation': k + 1, 'length': p['length']} for p in diff['removed_lines']]
        for kind in POINT_KINDS:
            removed += [{'kind': kind, 'g': p['g'], 'id': p['id'], 'generation': k + 1} for p in diff['removed_' + kind]]
    out_points = []
    for kind in POINT_KINDS:
        newest = points(cur, gens[-1], kind)
        origin = pointGenerations([s['pairs_' + kind] for s in steps], newest)
        out_points += [{'kind': kind, 'id': i, 'g': p['g'], 'generation': origin[i], 'template': p.get('template')} for i, p in newest.items()]
    return {'generations': list(gens), 'tolerance': tol, 'tol_point': tol_point, 'pieces': pieces, 'points': out_points,
            'removed': removed, 'summary': summary,
            'network_length': [round(sum(p['length'] for p in _lines(cur, g)), 1) for g in gens]}


# ---------------------------------------------------------------- changed elements of the picked pair
def bundleDiameters(cur, sequence):
    cur.execute("""SELECT bp.pipe_bundle_type_id AS b, p.innerpipediameter::float8 AS d FROM public.bundle_pipes bp
    JOIN public.pipes p ON p.id = bp.pipe_id WHERE bp.sequence = %s AND p.innerpipediameter IS NOT NULL;""", (int(sequence),))
    return {int(r['b']): float(r['d']) for r in cur.fetchall()}


def changes(cur, newer, older, sequence=1, tol=DEFAULT_TOL, tol_point=DEFAULT_TOL_POINT):
    """changed elements of newer against older: lines with another pipe bundle (Δd [mm] of the pipe sequence, None when
    one side has no pipe in it), customers with another template or load attributes, plants with another template"""
    diameters = bundleDiameters(cur, sequence)
    cur.execute('SELECT id, pipe_bundle_type_id AS b, ST_AsEWKT(ST_Force2D(geom)) AS g FROM "{}".lines;'.format(_schema(newer)))  # nosec B608
    new_lines = {int(r['id']): r for r in cur.fetchall()}
    cur.execute('SELECT id, pipe_bundle_type_id AS b FROM "{}".lines;'.format(_schema(older)))  # nosec B608
    old_bundle = {int(r['id']): r['b'] for r in cur.fetchall()}
    lines = []
    for lid, (pid, _) in linePartners(cur, newer, older, tol).items():
        b_new, b_old = new_lines[lid]['b'], old_bundle.get(pid)
        if b_new != b_old:
            d_new, d_old = diameters.get(b_new), diameters.get(b_old)
            lines.append({'kind': 'lines', 'id': lid, 'partner': pid, 'g': new_lines[lid]['g'], 'bundle': b_new, 'partner_bundle': b_old,
                          'what': 'pipe', 'delta_d_mm': round((d_new - d_old) * 1000, 1) if d_new is not None and d_old is not None else None})
    out = lines
    for kind in POINT_KINDS:
        new_points, old_points = points(cur, newer, kind), points(cur, older, kind)
        shared = sorted(set(loadColumns(cur, newer)) & set(loadColumns(cur, older))) if kind == 'customers' else []
        for i, j in matchPoints(cur, newer, older, kind, tol_point).items():
            a, b = new_points[i], old_points[j]
            what = []
            if a.get('template') != b.get('template'):
                what.append('template')
            if any(_differ(a.get(c), b.get(c)) for c in shared):
                what.append('load')
            if what:
                out.append({'kind': kind, 'id': i, 'partner': j, 'g': a['g'], 'what': ','.join(what),
                            'template': a.get('template'), 'partner_template': b.get('template')})
    return out


def _differ(a, b):
    if a is None or b is None:
        return (a is None) != (b is None)
    return abs(float(a) - float(b)) > 1e-9 * max(1.0, abs(float(a)))


# ---------------------------------------------------------------- result differences of the picked pair
def valueTables(cur, schema):
    """{table: (feature table, value column)} of the result tables with one value per feature and time step (period
    copies excluded)"""
    cur.execute("""SELECT table_name, array_agg(column_name::text ORDER BY column_name) AS cols FROM information_schema.columns
    WHERE table_schema = %s GROUP BY table_name;""", (schema,))
    out = {}
    for r in cur.fetchall():
        name = r['table_name']
        feature = next((f for prefix, f in RESULT_PREFIXES if name.startswith(prefix)), None)
        if feature is None or _PERIOD_COPY.search(name):
            continue
        values = [c for c in r['cols'] if c.startswith('$')]
        if len(values) == 1 and set(r['cols']) == {'id', 'fid', 'time', 'geom', values[0]}:
            out[name] = (feature, values[0])
    return out


def sharedQuantities(cur, newer, older):
    """the result tables both versions have, sorted: {table: (feature table, value column)}"""
    a, b = valueTables(cur, newer), valueTables(cur, older)
    return {t: a[t] for t in sorted(a) if t in b and a[t] == b[t]}


def defaultStatistic(table):
    # supply temperature and pressure: the critical (lowest) value; energies: over the simulated time
    return 'integral' if table.startswith('line_s_qamb') or 'power' in table or 'energy' in table else 'min'


def coverage(cur, schema, table):
    cur.execute('SELECT min(time) AS t0, max(time) AS t1, count(DISTINCT time) AS n FROM "{}"."{}";'.format(_schema(schema), _schema(table)))  # nosec B608
    r = cur.fetchone()
    return {'start': r['t0'], 'end': r['t1'], 'steps': int(r['n'] or 0),
            'days': round((r['t1'] - r['t0']).total_seconds() / 86400, 3) if r['t0'] and r['t1'] else 0.0}


def comparable(cov_a, cov_b, weeks_a=None, weeks_b=None):
    """None when the two result coverages can be compared, else the reason"""
    if not cov_a['steps'] or not cov_b['steps']:
        return 'no results'
    if cov_a['steps'] != cov_b['steps'] or abs(cov_a['days'] - cov_b['days']) > 1e-6:
        return 'different simulated periods ({:g} days, {} steps / {:g} days, {} steps)'.format(
            cov_a['days'], cov_a['steps'], cov_b['days'], cov_b['steps'])
    if (weeks_a or None) != (weeks_b or None):
        return 'different representative periods'
    return None


def periodWeeks(config):
    """the start days of the weeks of the version's period run, None without one"""
    from .periods import loadPeriods
    data = loadPeriods(config)
    return [w.get('start_day') for w in data.get('weeks', [])] if data else None


_STAT_SQL = {'min': 'min(v)', 'mean': 'avg(v)', 'max': 'max(v)', 'integral': 'sum(v)'}


def aggregates(cur, schema, table, column, statistic):
    """{fid: value}; 'integral' = sum of value x time step [h] (W -> Wh)"""
    assert statistic in STATISTICS, statistic
    cov = coverage(cur, schema, table)
    cur.execute('SELECT fid, {} AS v FROM (SELECT fid, "{}"::float8 AS v FROM "{}"."{}") t GROUP BY fid;'.format(
        _STAT_SQL[statistic], _schema(column), _schema(schema), _schema(table)))  # nosec B608
    factor = (cov['days'] * 24 / (cov['steps'] - 1)) if statistic == 'integral' and cov['steps'] > 1 else 1.0
    return {int(r['fid']): float(r['v']) * factor for r in cur.fetchall() if r['fid'] is not None and r['v'] is not None}


def resultDifference(cur, config, newer, older, table, statistic=None, tol=DEFAULT_TOL, tol_point=DEFAULT_TOL_POINT):
    """{'reason'} when not comparable, else {'feature', 'statistic', 'items': [{'id', 'g', 'value', 'partner_value',
    'delta'}]}: Δ = newer - older per matched element, new elements with delta None"""
    quantities = sharedQuantities(cur, newer, older)
    if table not in quantities:
        return {'reason': 'the result table {} is not in both versions'.format(table)}
    feature, column = quantities[table]
    statistic = statistic or defaultStatistic(table)
    reason = comparable(coverage(cur, newer, table), coverage(cur, older, table),
                        periodWeeks(dict(config, versionName=newer)), periodWeeks(dict(config, versionName=older)))
    if reason:
        return {'reason': reason}
    a, b = aggregates(cur, newer, table, column, statistic), aggregates(cur, older, table, column, statistic)
    if feature == 'lines':
        partners = {lid: pid for lid, (pid, _) in linePartners(cur, newer, older, tol).items()}
        cur.execute('SELECT id, ST_AsEWKT(ST_Force2D(geom)) AS g FROM "{}".lines;'.format(_schema(newer)))  # nosec B608
        geoms = {int(r['id']): r['g'] for r in cur.fetchall()}
    else:
        partners = matchPoints(cur, newer, older, feature, tol_point)
        geoms = {i: p['g'] for i, p in points(cur, newer, feature).items()}
    items = []
    for fid, g in geoms.items():
        value = a.get(fid)
        partner = partners.get(fid)
        partner_value = b.get(partner) if partner is not None else None
        items.append({'id': fid, 'g': g, 'partner': partner, 'value': value, 'partner_value': partner_value,
                      'delta': value - partner_value if value is not None and partner_value is not None else None})
    return {'feature': feature, 'table': table, 'statistic': statistic, 'items': items}


# ---------------------------------------------------------------- table of the generations
def srid(cur, schema):
    cur.execute("SELECT Find_SRID(%s, 'lines', 'geom') AS srid;", (schema,))
    return int(cur.fetchone()['srid'] or 0)


def scenarioText(cur, scenario_id):
    """'name (interest %, period a)' of the economic scenario, None without one"""
    if scenario_id is None:
        return None
    cur.execute('SELECT name, interest_pct, period_a FROM public.economic_scenarios WHERE id = %s;', (scenario_id,))
    r = cur.fetchone()
    if not r:
        return None
    return '{} ({:g} %, {} a)'.format(r['name'], float(r['interest_pct'] or 0), r['period_a'])


def pairResult(cur, config, newer, options, tol=DEFAULT_TOL, tol_point=DEFAULT_TOL_POINT):
    """the changed elements and, with options['table'], the result differences of newer against options['pair']"""
    older = options['pair']
    out = {'older': older, 'changes': changes(cur, newer, older, options.get('sequence') or 1, tol, tol_point), 'results': None}
    if options.get('table'):
        out['results'] = resultDifference(cur, config, newer, older, options['table'], options.get('statistic'), tol, tol_point)
    return out


# the last comparison per project and version, for the report (nothing is stored, T3)
_LAST = {}


def rememberComparison(config, result):
    _LAST[(config['projectName'], config['versionName'])] = result


def lastComparison(config):
    return _LAST.get((config['projectName'], config['versionName']))


# ---------------------------------------------------------------- Δ classes of the renderers
DELTA_CLASSES = 3  # classes -3 ... +3 of a diverging ramp around 0


def deltaClass(delta, max_abs):
    """-3 ... +3, None without a Δ"""
    if delta is None:
        return None
    if not max_abs:
        return 0
    return max(-DELTA_CLASSES, min(DELTA_CLASSES, int(round(DELTA_CLASSES * delta / max_abs))))


def deltaClassKey(delta, max_abs):
    cls = deltaClass(delta, max_abs)
    return 'new' if cls is None else str(cls)


def deltaClassKeys():
    return [(str(c), c) for c in range(-DELTA_CLASSES, DELTA_CLASSES + 1)] + [('new', None)]


def deltaClassLabel(cls, max_abs, symbol='Δ', unit=''):
    unit = ' ' + unit if unit else ''
    if cls == 0 or not max_abs:
        return '{} ≈ 0{}'.format(symbol, unit)
    step = max_abs / DELTA_CLASSES
    low, high = max((cls - 0.5) * step, -max_abs), min((cls + 0.5) * step, max_abs)
    return '{} {:+.3g} … {:+.3g}{}'.format(symbol, low, high, unit)


def generationTable(cur, config, gens, summary, parms, settings, prices, required, progress=None):
    """one row per generation: the summary of compare(), the key figures (version_kpis without economics) and the NPV
    computed fresh with parms (the active scenario, the same inputs for all generations, each its own network)"""
    from ..cost_optimization import versionNpvRow
    from .version_kpis import versionKpis
    rows = []
    for k, version in enumerate(gens):
        if progress:
            progress(version)
        cfg = dict(config, versionName=version)
        kpis = versionKpis(cur, cfg, parms.get('scenario'), with_economics=False)
        if parms.get('scenario') is None:
            evaluation = {'error': 'no economic scenario'}
        else:
            try:
                evaluation = versionNpvRow(cur, cfg, parms, settings, prices, required)
            except Exception as e:  # one broken ancestor must not stop the table
                evaluation = {'error': str(e)}
        npv = evaluation.get('npv') if isinstance(evaluation, dict) else None
        rows.append(dict(summary[k], version=version, generation=k, network_length_m=kpis['network_length']['value'],
                         results_basis=kpis['results_basis']['basis'], heat_delivered_kwh=_heat(kpis),
                         npv=npv, npv_reason=None if npv is not None else _npvReason(evaluation)))
    return rows


def _heat(kpis):
    values = [n['heat_delivered']['value'] for n in kpis['networks'].values() if isinstance(n.get('heat_delivered'), dict)]
    values = [v for v in values if v is not None]
    return round(sum(values), 1) if values else None


def _npvReason(evaluation):
    if evaluation.get('error'):
        return evaluation['error']
    if evaluation.get('missing'):
        return 'not simulated'
    if evaluation.get('short') is not None:
        return 'results too short'
    return 'not simulated'


def chainComparison(cur, config, plugin_dir, ancestor=None, scenario_id=None, npv_inputs=None):
    """the table of the comparison without geometries (MCP tool compare_version_chain): the same functions as the
    dialog; npv_inputs = version_comparison_dialog.npvInputs (passed in: this module has no Qt)"""
    version = config['versionName']
    chain = ancestorChain(cur, version)
    if not chain:
        return {'error': 'the version {} has no parent version'.format(version)}
    gens = generations(cur, version, ancestor or chain[0])
    parms, settings, prices, required, stages = npv_inputs(cur, config, plugin_dir, gens[0])
    if scenario_id is not None:
        parms['scenario'] = scenario_id
    geometric = compare(cur, gens)
    starts = stageStarts(stages, gens)
    return {'generations': [{'version': v, 'label': generationLabel(k, v, starts)} for k, v in enumerate(gens)],
            'tolerance_m': geometric['tolerance'], 'tolerance_points_m': geometric['tol_point'],
            'scenario': scenarioText(cur, parms.get('scenario')),
            'table': generationTable(cur, config, gens, geometric['summary'], parms, settings, prices, required)}
