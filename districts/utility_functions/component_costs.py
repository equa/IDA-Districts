# coding=utf-8
"""Investment items of the costed components of a version (OpenSpec change component-costs, D2-D4): the sizes of the
component list's entries per feature, their cost from the component type of the scenario or from an override of the
component, one item per entry summed over its features."""
import numpy as np

from .component_list import ensureComponentList, entrySize, templateParameterSets
from .economic_data import componentCost, outsideRange

FEATURE_TABLES = {'customer': ('customers', 'customer_templates'), 'energy_plant': ('energy_plants', 'energy_plant_templates')}


def projectTemplateNames(cur):
    """{feature: [template folder names]} of the project, e.g. '1_simplified_consumer'"""
    from .db import getTemplateNames
    return {feature: getTemplateNames(cur, feature, seperator='_') for feature in FEATURE_TABLES}


def featuresByTemplate(cur, schema):
    """{(feature, template folder): [feature ids]} of the version"""
    result: dict = {}
    for feature, (table, templates) in FEATURE_TABLES.items():
        cur.execute('SELECT f.id, f.template, t.template_name FROM "{s}".{f} f JOIN public.{t} t ON t.template = f.template ORDER BY f.id;'.format(  # nosec B608
            s=schema, f=table, t=templates))
        for row in cur.fetchall():
            result.setdefault((feature, '{}_{}'.format(row['template'], row['template_name'])), []).append(row['id'])
    return result


def mappedParameters(cur, schema, feature):
    """{feature id: {component: {parameter: value}}} of the parameter mapping (public.model_parms, dialog "Parameter
    mapping") into the template of each feature: the values the model build writes into the feature's model, e.g. QRat of
    the substation from the customer's design load. Only mappings into the template itself (macro :FEATURE) towards
    IDA; an expression that cannot be evaluated is left out, the template's value then holds"""
    from .invoke import substituteFields
    from .utility import safe_eval
    cur.execute("SELECT to_regclass('public.model_parms') IS NOT NULL AS ok;")
    if not cur.fetchone()['ok']:
        return {}
    cur.execute("""SELECT model_name, parm_name, mapping_expression FROM public.model_parms
        WHERE type = %s AND macro_name = ':FEATURE' AND mapping_direction IN ('-->', '<-->') ORDER BY id;""", (1 if feature == 'customer' else 2,))
    mappings = [row for row in cur.fetchall() if row['model_name'] and row['parm_name'] and row['mapping_expression']]
    if not mappings:
        return {}
    table = FEATURE_TABLES[feature][0]
    cur.execute('SELECT * FROM "{}".{};'.format(schema, table))  # nosec B608
    result: dict = {}
    for fields in cur.fetchall():
        per = result.setdefault(fields['id'], {})
        for m in mappings:
            try:
                value = float(safe_eval(substituteFields(m['mapping_expression'], fields)))
            except Exception:  # noqa: BLE001 - any failing user expression leaves the template's value
                continue
            per.setdefault(m['model_name'], {})[m['parm_name']] = value
    return result


def featureParameters(template_values, mapped):
    """the parameters of one feature's components: the template's values with the feature's mapped ones over them
    (names compared case-insensitively: the mapping may write RTANK for the template's rTank)"""
    if not mapped:
        return template_values
    result = {}
    for comp in set(template_values) | set(mapped):
        own = mapped.get(comp) or {}
        lower = {name.lower() for name in own}
        merged = {name: value for name, value in (template_values.get(comp) or {}).items() if name.lower() not in lower}
        merged.update(own)
        result[comp] = merged
    return result


def plantPeaks(cur, schema, sources, times):
    """{plant id: {'heat': kW, 'cold': kW}}: the largest heat into and out of the network over the simulated steps,
    summed over the plant's connection pairs"""
    from .network_energy import pairHeat
    from .network_modes import TABLE_TEMP, connectionHeatFlows, plantPairs
    from .network_economics import plantConnections, resultTables
    index = {t: k for k, t in enumerate(times)}
    n = len(times)
    flows = connectionHeatFlows(cur, schema, resultTables(cur, schema, TABLE_TEMP), sources, index, n, per_plant=True)
    pairs = plantPairs(plantConnections(cur, schema))
    peaks = {}
    for fid in {fid for fid, _ in flows}:
        q = sum((pairHeat(flows, fid, s, r, n) for s, r, _ in pairs), np.zeros(n))
        peaks[fid] = {'heat': max(float(np.max(q)), 0.0) / 1000 if n else 0.0, 'cold': max(-float(np.min(q)), 0.0) / 1000 if n else 0.0}
    return peaks


def overrideFor(scenario, name, fid):
    """the override of a component for one feature: the feature's own one, else the one for every feature; None"""
    best = None
    for row in scenario.get('overrides') or []:
        if row.get('component_name') != name:
            continue
        if row.get('feature_id') is not None and int(row['feature_id']) == int(fid):
            return row
        if row.get('feature_id') is None:
            best = row
    return best


def conceptFeatures(features, mapped, concept):
    """the features by template and the mapped parameters with a plant concept's plants moved to their concept template
    and the concept's parameter values over the mapped ones (plant-concepts D7); concept {fid: {'template': folder,
    'parameters': {component: {parameter: value}}}}"""
    if not concept:
        return features, mapped
    moved = {key: [fid for fid in fids if not (key[0] == 'energy_plant' and fid in concept)] for key, fids in features.items()}
    mapped = {feature: dict(values) for feature, values in mapped.items()}
    for fid, change in concept.items():
        moved.setdefault(('energy_plant', change['template']), []).append(fid)
        own = {comp: dict(values) for comp, values in (mapped['energy_plant'].get(fid) or {}).items()}
        for comp, values in (change.get('parameters') or {}).items():
            own.setdefault(comp, {}).update(values)
        mapped['energy_plant'][fid] = own
    return moved, mapped


def componentItems(cur, config, scenario, sources, times, data=None, concept=None):
    """({('component', entry name): item}, summary): one investment item per entry, its cost the sum over the features of
    its template; the summary per entry for the start check and the reports (D3, D8); concept: plants of a plant concept
    on their concept template (plant-concepts D7)"""
    schema = config['versionName']
    data = data if data is not None else ensureComponentList(config, projectTemplateNames(cur))
    entries = [e for e in data.get('entries', []) if not e.get('missing')]
    if not entries:
        return {}, []
    features = featuresByTemplate(cur, schema)
    parameters = templateParameterSets(config, data)
    mapped = {feature: mappedParameters(cur, schema, feature) for feature in FEATURE_TABLES}
    features, mapped = conceptFeatures(features, mapped, concept)
    peaks = plantPeaks(cur, schema, sources, times) if times and any((e.get('size') or {}).get('source') == 'peak' for e in entries) else {}
    types = scenario.get('components') or {}
    factor = float((scenario.get('cost_factors') or {}).get('components', 1.0))
    items, summary = {}, []
    for entry in entries:
        fids = features.get((entry['feature'], entry['template']), [])
        if not fids:
            continue
        ctype = types.get(entry['type']) or {}
        has_costs = bool(ctype) and (bool(ctype.get('points')) if ctype.get('cost_form') == 'points' else bool(ctype.get('b_eur') or ctype.get('a_eur')))
        total, maintenance_weighted, sizes, no_size, outside, overridden = 0.0, 0.0, [], 0, 0, 0
        feature_costs = {}
        lifetime = float(ctype.get('lifetime_a') or 0)
        for fid in fids:
            values = featureParameters(parameters.get((entry['feature'], entry['template']), {}), mapped[entry['feature']].get(fid))
            size = entrySize(entry, values, peaks.get(fid))
            override = overrideFor(scenario, entry['name'], fid)
            if size is None and not (override and override.get('investment_eur') is not None):
                no_size += 1
                continue
            if size is not None:
                sizes.append(size)
            if override and override.get('investment_eur') is not None:
                cost = float(override['investment_eur'])
                overridden += 1
            elif has_costs:
                cost = componentCost(ctype, size) * factor
                outside += outsideRange(ctype, size) is not None
            else:
                cost = 0.0
            own = (override or {}).get('maintenance_pct')
            maintenance = float(own if own is not None else ctype.get('maintenance_pct') or 0)
            if override and override.get('lifetime_a') is not None:
                lifetime = float(override['lifetime_a'])
            total += cost
            feature_costs[str(fid)] = cost
            maintenance_weighted += cost * maintenance
        summary.append({'name': entry['name'], 'type': entry['type'], 'feature': entry['feature'], 'template': entry['template'],
                        'component': entry['component'], 'size_source': (entry.get('size') or {}).get('source'),
                        'size_expr': (entry.get('size') or {}).get('expr'), 'unit': (entry.get('size') or {}).get('unit'),
                        'stage_rule': entry.get('stage_rule'), 'features': len(fids), 'sizes': [round(s, 3) for s in sizes],
                        'no_size': no_size, 'outside': outside, 'overridden': overridden, 'has_costs': has_costs, 'investment': total,
                        'maintenance_pct': maintenance_weighted / total if total else 0.0, 'lifetime': lifetime})
        if total > 0:
            items[('component', entry['name'])] = {'cost': total, 'lifetime': lifetime, 'maintenance_pct': maintenance_weighted / total,
                                                  'name': entry['name'], 'component_type': entry['type'], 'count': len(fids) - no_size,
                                                  'stage_rule': entry.get('stage_rule') or 'steps', 'feature_costs': feature_costs}
    return items, summary


def componentNotes(summary):
    """[(kind, entry name, detail)] of the summary that the start check and the reports name: components without size,
    types without costs, sizes outside the validity range"""
    notes = []
    for s in summary:
        if s['no_size']:
            notes.append(('no_size', s['name'], s['no_size']))
        if not s['has_costs'] and not s['overridden']:
            notes.append(('no_costs', s['name'], s['type']))
        if s['outside']:
            notes.append(('outside', s['name'], s['outside']))
    return notes
