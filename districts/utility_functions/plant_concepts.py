# coding=utf-8
"""Plant concepts of a version (OpenSpec change plant-concepts, D4-D6): versions/<version>/plant_concepts.json, a list
of concepts {name, description, features: [{type, id, template, parameters: {"component.parameter": value}}]}. The base
design is concept 0 and not stored. A concept's template must offer every connection of the plant it replaces, matched
by connection type and sequence, because the standalone estimate feeds them with the base run's series. No Qt here."""
import copy
import json
import os

FILE_NAME = 'plant_concepts.json'
FEATURE_TYPES = ('energy_plant',)  # customers in a later change; the structure already holds a type per feature


def conceptsPath(config, version=None):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', version or config['versionName'], FILE_NAME)


def loadConcepts(config, version=None):
    path = conceptsPath(config, version)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as handle:
        data = json.load(handle)
    return [normalizedConcept(c) for c in data.get('concepts', [])]


def saveConcepts(config, concepts, version=None):
    path = conceptsPath(config, version)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump({'concepts': [normalizedConcept(c) for c in concepts]}, handle, indent=1, ensure_ascii=False)


def newConcept(name, description=''):
    return {'name': name, 'description': description, 'checked': True, 'features': []}


def conceptFeature(fid, template, parameters=None, feature_type='energy_plant'):
    return {'type': feature_type, 'id': int(fid), 'template': int(template), 'parameters': dict(parameters or {})}


def normalizedConcept(concept):
    result = newConcept(str(concept.get('name') or ''), str(concept.get('description') or ''))
    result['checked'] = bool(concept.get('checked', True))
    result['features'] = [conceptFeature(f['id'], f['template'], {str(k): float(v) for k, v in (f.get('parameters') or {}).items()},
                                         f.get('type') or 'energy_plant') for f in concept.get('features', [])]
    return result


def copiedConcept(concept, names):
    """a copy named '<name> (2)', '<name> (3)', ... not in `names`"""
    result = copy.deepcopy(normalizedConcept(concept))
    k = 2
    while '{} ({})'.format(concept['name'], k) in names:
        k += 1
    result['name'] = '{} ({})'.format(concept['name'], k)
    return result


def parameterKey(component, parameter):
    return '{}.{}'.format(component, parameter)


def splitParameterKey(key):
    component, _, parameter = key.partition('.')
    return component, parameter


def missingConnections(plant_layout, template_layout):
    """the connections (conn_type_id, conn_seq) of the replaced plant that the template does not offer"""
    return sorted(set(plant_layout) - set(template_layout))


def conceptProblems(concept, plant_ids, plant_layouts, template_layouts):
    """[(kind, fid, detail)]: 'missing_plant' (the plant is gone), 'missing_template', 'layout' (connections the
    template lacks); a concept with problems is skipped by the run"""
    problems = []
    for feature in concept['features']:
        fid = feature['id']
        if fid not in plant_ids:
            problems.append(('missing_plant', fid, None))
        elif feature['template'] not in template_layouts:
            problems.append(('missing_template', fid, feature['template']))
        else:
            missing = missingConnections(plant_layouts.get(fid, ()), template_layouts[feature['template']])
            if missing:
                problems.append(('layout', fid, missing))
    return problems


def fittingTemplates(plant_layout, template_layouts):
    """({template: True}, {template: missing connections}) for one plant"""
    fits, reasons = {}, {}
    for template, layout in template_layouts.items():
        missing = missingConnections(plant_layout, layout)
        if missing:
            reasons[template] = missing
        else:
            fits[template] = True
    return fits, reasons


def offeredParameters(template_values, mappings):
    """[(component, parameter, template value)] of a template that the parameter mapping covers (D6): the mapped
    (component, parameter) pairs present in the template, names compared case-insensitively"""
    offered = []
    lower = {comp.lower(): (comp, values) for comp, values in template_values.items()}
    for component, parameter in mappings:
        found = lower.get(component.lower())
        if not found:
            continue
        comp, values = found
        names = {k.lower(): k for k in values if not k.startswith('@')}
        if parameter.lower() in names:
            offered.append((comp, names[parameter.lower()], values[names[parameter.lower()]]))
    return offered


def conceptReplaceDict(feature):
    """the concept's parameter values in the form of invoke's replaceDict {':FEATURE': {component: {parameter: value}}}"""
    result: dict = {}
    for key, value in feature['parameters'].items():
        component, parameter = splitParameterKey(key)
        if component and parameter:
            result.setdefault(':FEATURE', {}).setdefault(component, {})[parameter] = value
    return result


# --- database -------------------------------------------------------------------------------------------------------

def templateLayouts(cur):
    """{energy plant template id: [(conn_type_id, conn_seq)]} of every plant template of the project"""
    cur.execute("""SELECT t.template, b.conn_type_id, ct.sequence AS conn_seq
        FROM public.energy_plant_templates t
        JOIN public.bundle_type_conns b ON b.conn_bundle_type_id = t.conn_bundle_type
        JOIN public.connection_type_connections ct ON ct.connection_type_id = b.conn_type_id
        ORDER BY t.template, b.sequence, ct.sequence;""")
    layouts: dict = {}
    for row in cur.fetchall():
        layouts.setdefault(row['template'], []).append((row['conn_type_id'], row['conn_seq']))
    cur.execute('SELECT template FROM public.energy_plant_templates;')
    for row in cur.fetchall():
        layouts.setdefault(row['template'], [])
    return layouts


def templateNames(cur):
    cur.execute('SELECT template, template_name FROM public.energy_plant_templates ORDER BY template;')
    return {row['template']: row['template_name'] for row in cur.fetchall()}


def plantTemplates(cur, schema):
    """{plant id: template id} of the version"""
    cur.execute('SELECT id, template FROM "{}".energy_plants ORDER BY id;'.format(schema))  # nosec B608
    return {row['id']: row['template'] for row in cur.fetchall()}


def plantMappings(cur):
    """[(component, parameter)] of the parameter mapping into the plant templates (macro :FEATURE, towards IDA)"""
    cur.execute("SELECT to_regclass('public.model_parms') IS NOT NULL AS ok;")
    if not cur.fetchone()['ok']:
        return []
    cur.execute("""SELECT DISTINCT model_name, parm_name FROM public.model_parms
        WHERE type = 2 AND macro_name = ':FEATURE' AND mapping_direction IN ('-->', '<-->')
        AND model_name IS NOT NULL AND parm_name IS NOT NULL ORDER BY model_name, parm_name;""")
    return [(row['model_name'], row['parm_name']) for row in cur.fetchall()]


def versionProblems(cur, schema, concepts):
    """[(concept, problems)] of every concept in the version"""
    plants = plantTemplates(cur, schema)
    layouts = templateLayouts(cur)
    plant_layouts = {fid: layouts.get(template, []) for fid, template in plants.items()}
    return [(c, conceptProblems(c, set(plants), plant_layouts, layouts)) for c in concepts]


# --- estimate (D7, D8) ----------------------------------------------------------------------------------------------

WORK_FOLDER = 'plant_concepts'
DEFAULT_THRESHOLDS = {'temp_k': 1.0, 'hours_pct': 5.0, 'heat_pct': 2.0}
CP = 4186.0


def workFolder(config, k, period_index, fid):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', config['versionName'], WORK_FOLDER,
                        'c{}_p{}_plant{}'.format(k, period_index or 0, fid))


def runList(concepts, periods):
    """[(concept index, period index or None)] of the checked concepts without problems; periods: the indices of the
    representative periods of the base run, [None] for a run over the whole period"""
    return [(k, p) for k, c in enumerate(concepts, 1) if c.get('checked', True) for p in periods]


def prepareRun(cur, config, plugin_dir, k, concept, period_index=None, period=None):
    """invokes each plant of the concept on its template with the concept's parameters, binds every connection to the
    base run (of the period), and moves the invoked model into its own folder so that the runs do not overwrite each
    other; returns [(fid, wrapper path)]"""
    import shutil
    from .feature_boundaries import applyBoundarySources, invokedWrapperPath, readModel, writeModel
    from .invoke import invokeOneFeature
    prepared = []
    for feature in concept['features']:
        fid = feature['id']
        invokeOneFeature(False, str(fid), cur, config, feature['type'], False, template_override=feature['template'],
                         extra_replace=conceptReplaceDict(feature))
        files = applyBoundarySources(cur, config, feature['type'], fid, force_run=True, period=period, period_index=period_index,
                                     plugin_dir=plugin_dir, template=feature['template'])
        wrapper, folder, name = invokedWrapperPath(config, feature['type'], fid)
        target = workFolder(config, k, period_index, fid)
        if os.path.isdir(target):
            shutil.rmtree(target)
        os.makedirs(target)
        shutil.copytree(os.path.join(folder, name), os.path.join(target, name))
        sf_macro = os.path.join(target, name, 'sf-macro.idm')
        text, crlf = readModel(sf_macro)
        for prn in files.values():
            moved = os.path.join(target, os.path.basename(prn))
            shutil.move(prn, moved)
            # the model writes the SOURCE-FILE path with doubled backslashes
            text = text.replace(prn.replace(os.sep, os.sep * 2), moved.replace(os.sep, os.sep * 2))
        writeModel(sf_macro, text, crlf)
        moved_wrapper = os.path.join(target, name + '.idm')
        for ext in ('.idm', '.idc'):
            if os.path.exists(os.path.join(folder, name + ext)):
                shutil.copy(os.path.join(folder, name + ext), os.path.join(target, name + ext))
        prepared.append((fid, moved_wrapper))
    return prepared


def readOutput(folder, pattern):
    """(columns {lower name: index}, data) of the newest output file matching pattern under folder, None without"""
    import glob
    from .feature_boundaries import loadPrnData
    from .network_pumps import prnColumns
    found = glob.glob(os.path.join(folder, '**', pattern), recursive=True)
    if not found:
        return None
    path = max(found, key=os.path.getmtime)
    with open(path, encoding='utf-8', errors='replace') as handle:
        columns = prnColumns(handle.readline())
    return columns, loadPrnData(path)


def plantEnergy(output, entries):
    """{carrier: (hours, W)} of a standalone run's EnergyUse output: entries [(entry, column)] of the plant's template"""
    import numpy as np
    if output is None:
        return {}
    columns, data = output
    result: dict = {}
    for entry, column in entries:
        col = columns.get(column.lower())
        if col is None or entry.get('carrier') == 'delivered':
            continue
        hours, power = result.get(entry['carrier'], (data[:, 0], np.zeros(len(data))))
        result[entry['carrier']] = (hours, power + data[:, col])
    return result


def plantDelivery(output, connections):
    """(hours, supply temperatures {conn_seq: array}, heat [W]) of a standalone run's connection output: the heat is
    c_p * sum(mdot * T) over the connections (supply leaving positive, return entering negative, as the results)"""
    import numpy as np
    if output is None:
        return None
    columns, data = output
    hours = data[:, 0]
    heat = np.zeros(len(data))
    supply = {}
    for conn in connections:
        m, t = columns.get('mdot_{}'.format(conn['conn_seq'])), columns.get('temp_{}'.format(conn['conn_seq']))
        if m is None or t is None:
            continue
        heat += CP * data[:, m] * data[:, t]
        if conn['type'] == 1:
            supply[conn['conn_seq']] = data[:, t]
    return hours, supply, heat


FLOW_SHARE = 0.01  # a supply below this share of the plant's peak flow has no temperature of the plant's making


def deviation(base, concept, weights=None, startup_mask=None, thresholds=None, flows=None):
    """{'hours_pct': share of the hours with a supply temperature more than temp_k below the base, 'heat_pct': heat
    below the base [%] (weighted), 'flag': needs validation} (D8); base/concept: (supply temps {seq: array}, heat array)
    on the same hours; flows {seq: base mass flow}: a supply temperature counts only while its connection carries flow"""
    import numpy as np
    thresholds = dict(DEFAULT_THRESHOLDS, **(thresholds or {}))
    b_supply, b_heat = base
    c_supply, c_heat = concept
    n = len(b_heat)
    keep = np.ones(n, dtype=bool) if startup_mask is None else ~np.asarray(startup_mask, dtype=bool)
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    low = np.zeros(n, dtype=bool)
    peak = max((float(np.max(np.abs(f))) for f in (flows or {}).values() if len(f)), default=0.0)
    for seq, temps in b_supply.items():
        if seq in c_supply:
            below = (np.asarray(temps) - np.asarray(c_supply[seq])) > thresholds['temp_k']
            if flows and seq in flows:
                below &= np.abs(np.asarray(flows[seq])) > FLOW_SHARE * peak
            low |= below
    hours_pct = 100.0 * float(np.sum(low & keep)) / max(1, int(np.sum(keep)))
    base_heat = float(np.sum(w * np.abs(b_heat) * keep))
    heat_pct = 100.0 * (base_heat - float(np.sum(w * np.abs(c_heat) * keep))) / base_heat if base_heat else 0.0
    return {'hours_pct': hours_pct, 'heat_pct': heat_pct,
            'flag': hours_pct > thresholds['hours_pct'] or heat_pct > thresholds['heat_pct']}


# --- crossing with the variants (cost-sensitivity: concepts crossed with the variants) ------------------------------

def conceptStatistics(npvs, labels, base_index=0):
    """npvs {concept name: [NPV per variant]} (the base design included), labels [variant label]: per concept the
    NPV of the base variant, min, median, max and the share of variants with the lowest NPV; flips: the variants whose
    best concept differs from the base variant's [(label, best, best of the base variant)]"""
    import numpy as np
    names = list(npvs)
    n = len(labels)
    best = [min(names, key=lambda c: npvs[c][k]) for k in range(n)]
    rows = []
    for name in names:
        values = np.asarray(npvs[name], dtype=float)
        rows.append({'name': name, 'base': float(values[base_index]), 'min': float(values.min()), 'median': float(np.median(values)),
                     'max': float(values.max()), 'wins_pct': 100.0 * sum(1 for b in best if b == name) / n if n else 0.0})
    flips = [(labels[k], best[k], best[base_index]) for k in range(n) if best[k] != best[base_index]]
    return {'rows': rows, 'flips': flips, 'best': best}


def conceptNpv(cur, config, parms, settings, prices, basis, penalty_values, concept_eval):
    """(NPV, split) of the basis design with a variant's values and a concept's plants (None: the base design); the
    network, its pumps and the comfort penalties stay those of the base run (D7)"""
    from .economic_data import loadScenario
    from .network_economics import evaluateVersion
    from .penalties import penaltyCost, penaltyNpv
    from .sensitivity import applyOverrides
    scenario = applyOverrides(loadScenario(cur, parms['scenario']), parms.get('overrides'))
    sc = scenario['scenario']
    version = basis['versions'][0]
    evaluation = evaluateVersion(cur, dict(config, versionName=version), scenario, settings, profile_dir=prices, concept=concept_eval)
    if 'npv' not in evaluation:
        raise ValueError('the results of version {} cannot be evaluated'.format(version))
    split = dict(evaluation['npv']['split'])
    yearly = penaltyCost(penalty_values.get(version, {}), parms['price_kh'], parms['price_kwh'])
    split['penalties'] = penaltyNpv(yearly, float(sc.get('interest_pct') or 0), int(sc.get('period_a') or 0))
    return sum(split.values()), split


# --- the estimate's runs over the periods of the base run -----------------------------------------------------------

def basePeriods(cur, config):
    """[(period index, {'startup': (from, to), 'calc': (from, to)})] of a period run with kept tables, else [(None,
    None)]: one run over the version's own simulation period"""
    import datetime
    from .network_economics import periodSources
    run = periodSources(cur, config)
    if not run:
        return [(None, None)]
    parse = lambda text: datetime.datetime.strptime(text[:19], '%Y-%m-%d %H:%M:%S')  # noqa: E731
    weeks = {int(w['period']): w for w in run[2].get('weeks', [])}
    return [(k, {'startup': (parse(weeks[k]['startup_from']), parse(weeks[k]['startup_to'])),
                 'calc': (parse(weeks[k]['calc_from']), parse(weeks[k]['calc_to']))}) for k in run[0] if k in weeks]


def baseDelivery(cur, schema, fid, connections, period_index=None):
    """(hours of the year, supply temperatures {conn_seq: array}, heat [W], supply mass flows {conn_seq: array}) of a
    plant in the base run (of a period)"""
    import numpy as np
    from .feature_boundaries import connectionIdent, hoursOfYear, runTable
    times, temps, flows = None, {}, {}
    for conn in connections:
        ident = connectionIdent(conn)
        for kind, col, store in (('temp', '$temp', temps), ('mdot', '$mdot', flows)):
            cur.execute('SELECT time, "{}" AS v FROM "{}"."{}" WHERE fid = %s ORDER BY time;'.format(col, schema, runTable(kind, ident, period_index)),  # nosec B608
                        (fid,))
            rows = cur.fetchall()
            if times is None and rows:
                times = [r['time'] for r in rows]
            store[conn['conn_seq']] = np.array([float(r['v'] or 0.0) for r in rows])
    if times is None:
        return None
    heat = sum((CP * flows[s] * temps[s] for s in flows if s in temps and len(flows[s]) == len(times)), np.zeros(len(times)))
    supply = {c['conn_seq']: temps[c['conn_seq']] for c in connections if c['type'] == 1 and c['conn_seq'] in temps}
    supply_flows = {s: flows[s] for s in supply if s in flows and len(flows[s]) == len(times)}
    return hoursOfYear(times), supply, heat, supply_flows


def templateFolder(cur, template):
    cur.execute('SELECT template, template_name FROM public.energy_plant_templates WHERE template = %s;', (int(template),))
    row = cur.fetchone()
    return '{}_{}'.format(row['template'], row['template_name'])


def nestedParameters(parameters):
    """{component: {parameter: value}} of a concept feature's {'component.parameter': value}"""
    result: dict = {}
    for key, value in parameters.items():
        component, parameter = splitParameterKey(key)
        result.setdefault(component, {})[parameter] = value
    return result


def collectConcept(cur, config, k, concept, periods, thresholds=None):
    """the evaluation argument of a concept from its finished runs {'plants', 'energy'} and its deviation {'hours_pct',
    'heat_pct', 'flag', 'missing': [(fid, period)] without output} (D7, D8)"""
    import numpy as np
    from .energy_use import loadEnergyList, outputColumns
    from .feature_boundaries import featureConnections
    energy_list = loadEnergyList(config)
    plants, energy, missing = {}, {}, []
    base_parts, concept_parts, flow_parts = ([], []), ([], []), []
    for feature in concept['features']:
        fid = feature['id']
        folder_name = templateFolder(cur, feature['template'])
        plants[fid] = {'template': folder_name, 'parameters': nestedParameters(feature['parameters'])}
        entries = outputColumns(energy_list, 'energy_plant', folder_name)
        conns = featureConnections(cur, config, 'energy_plant', fid, feature['template'])
        own = featureConnections(cur, config, 'energy_plant', fid)
        per_carrier: dict = {}
        for period_index, _ in periods:
            folder = workFolder(config, k, period_index, fid)
            delivery = plantDelivery(readOutput(folder, 'Connection type sequence_*.prn'), conns)
            base = baseDelivery(cur, config['versionName'], fid, own, period_index)
            if delivery is None or base is None:
                missing.append((fid, period_index))
                continue
            base_hours = base[0]
            if base_hours.size and (delivery[0][-1] < base_hours[0] or delivery[0][0] > base_hours[-1]):
                raise ValueError('the run of plant {} does not cover the hours of the base run'.format(fid))
            # compared at the standalone output's times: it saves more sparsely than the base run, which interpolates
            # well onto them, while the reverse smears every transient
            inside = (delivery[0] >= base_hours[0]) & (delivery[0] <= base_hours[-1])
            hours = delivery[0][inside]
            at = lambda values: np.interp(hours, base_hours, values)  # noqa: E731
            by_seq = {c['conn_seq']: o['conn_seq'] for c in conns for o in own if (c['conn_type_id'], c['conn_seq']) == (o['conn_type_id'], o['conn_seq'])}
            base_parts[0].append({s: at(t) for s, t in base[1].items()})
            base_parts[1].append(at(base[2]))
            flow_parts.append({s: at(f) for s, f in base[3].items()})
            concept_parts[0].append({by_seq.get(s, s): t[inside] for s, t in delivery[1].items()})
            concept_parts[1].append(delivery[2][inside])
            for carrier, (h, power) in plantEnergy(readOutput(folder, 'EnergyUse*.prn'), entries).items():
                old = per_carrier.get(carrier, (np.array([]), np.array([])))
                per_carrier[carrier] = (np.concatenate([old[0], h]), np.concatenate([old[1], power]))
        energy[fid] = per_carrier
    check: dict = {'hours_pct': 0.0, 'heat_pct': 0.0, 'flag': bool(missing)}
    if base_parts[1]:
        seqs = set().union(*base_parts[0]) if base_parts[0] else set()
        cat = lambda parts: {s: np.concatenate([p.get(s, np.zeros(0)) for p in parts]) for s in seqs}  # noqa: E731
        check = deviation((cat(base_parts[0]), np.concatenate(base_parts[1])), (cat(concept_parts[0]), np.concatenate(concept_parts[1])),
                          thresholds=thresholds, flows=cat(flow_parts))
        check['flag'] = check['flag'] or bool(missing)
    check['missing'] = missing
    return {'plants': plants, 'energy': energy}, check


def markConceptOnly(data, concept_templates, used_templates):
    """sets 'concept_only' on the plant entries of templates picked by concepts that no plant of the version uses, and
    clears it on the others (D11)"""
    for entry in data.get('entries', []):
        if entry.get('feature') != 'energy_plant':
            continue
        if entry['template'] in concept_templates and entry['template'] not in used_templates:
            entry['concept_only'] = True
        else:
            entry.pop('concept_only', None)
    return data


def detectConceptTemplates(cur, config, concepts):
    """the component and energy-use entries of the concepts' templates: detected into the project's lists when the
    template has none yet, marked as used only by concepts while no plant of the version uses it (D11)"""
    from . import component_list, energy_use
    from .component_costs import projectTemplateNames
    folders = {templateFolder(cur, f['template']) for c in concepts for f in c['features']}
    used = {templateFolder(cur, t) for t in set(plantTemplates(cur, config['versionName']).values())}
    templates = projectTemplateNames(cur)
    for module, load, save in ((component_list, component_list.loadComponentList, component_list.saveComponentList),
                               (energy_use, energy_use.loadEnergyList, energy_use.saveEnergyList)):
        data = load(config)
        if data is None:
            module_ensure = component_list.ensureComponentList if module is component_list else energy_use.ensureEnergyList
            data = module_ensure(config, templates)
        listed = {e['template'] for e in data.get('entries', []) if e.get('feature') == 'energy_plant'}
        new = sorted(folders - listed)
        if new:
            found, _ = module.detectProject(config, {'energy_plant': new})
            data = module.mergeDetection(data, found)
        save(config, markConceptOnly(data, folders, used))


def analysisConcepts(analysis):
    """(statistics of conceptStatistics, {name: concept info}) of an estimate with plant concepts, None without; the
    variants that have a value of every concept count (a stopped run keeps the finished ones)"""
    concepts = (analysis or {}).get('concepts')
    variants = [v for v in (analysis or {}).get('variants', []) if (v.get('result') or {}).get('concepts')]
    if not concepts or not variants:
        return None
    names = list(variants[0]['result']['concepts'])
    variants = [v for v in variants if all(n in v['result']['concepts'] for n in names)]
    npvs = {name: [v['result']['concepts'][name] for v in variants] for name in names}
    base_index = next((k for k, v in enumerate(variants) if v['name'] == 'base'), 0)
    return conceptStatistics(npvs, [v['name'] for v in variants], base_index), {c['name']: c for c in concepts}


# --- validation of a (concept, variant) pair (D10) ------------------------------------------------------------------

PARAMETERS_FILE = 'feature_parameters.json'


def parametersPath(config, version=None):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', version or config['versionName'], PARAMETERS_FILE)


def loadFeatureParameters(config, version=None):
    """{(feature type, fid): replaceDict part} of a version: parameter values set by a concept, which every invoke of
    the feature writes over the mapped ones (also when the network build invokes it again)"""
    path = parametersPath(config, version)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as handle:
        data = json.load(handle)
    return {(row['type'], int(row['id'])): row['replace'] for row in data.get('features', [])}


def applyConcept(cur, config, concept, version=None):
    """the concept's plants on their templates in the (validation) version, its parameter values in the version's
    feature_parameters.json"""
    version = version or config['versionName']
    rows = []
    for feature in concept['features']:
        cur.execute('UPDATE "{}".energy_plants SET template = %s WHERE id = %s;'.format(version), (feature['template'], feature['id']))  # nosec B608
        replace = conceptReplaceDict(feature)
        if replace:
            rows.append({'type': feature['type'], 'id': feature['id'], 'replace': replace})
    path = parametersPath(config, version)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump({'concept': concept['name'], 'features': rows}, handle, indent=1)


def conceptValidation(concept_name, variant, row, version):
    """the simulated NPV of a validated pair against the concept's estimate"""
    estimate = ((variant.get('result') or {}).get('concepts') or {}).get(concept_name)
    simulated = float(row['npv'])
    error = simulated - estimate if estimate is not None else None
    return {'concept': concept_name, 'variant': variant['name'], 'version': version, 'npv_estimate': estimate, 'npv_simulated': simulated,
            'error_eur': error, 'error_pct': 100.0 * error / estimate if error is not None and estimate else None}
