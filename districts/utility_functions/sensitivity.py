# coding=utf-8
"""Sensitivity analysis of the cost optimization (OpenSpec change cost-sensitivity): the parameter table, the variant
designs, the overrides of a variant (the stored scenario stays unchanged), the estimate per variant from the best
iteration of the last run, the statistics and the result file versions/<version>/sensitivity.json."""
import copy
import itertools
import json
import os

import numpy as np

from .translations import tr_msg

PRICE_GROUPS = ('electricity', 'fuel', 'purchased_heat')
CURVE_GROUPS = ('heat', 'cold')
ESCALATION_GROUPS = ('electricity', 'fuel', 'purchased_heat', 'heat', 'cold', 'maintenance', 'investment')
RUN_KEYS = ('price_kh', 'price_kwh', 'dp_spez_max', 'v_max')
DESIGNS = ('one_at_a_time', 'combinations', 'sample')
MODES = ('estimate', 'full')
DESIGN_LABELS = {'one_at_a_time': 'One at a time', 'combinations': 'All combinations', 'sample': 'Latin-hypercube sample'}
MODE_LABELS = {'estimate': 'Estimate (no simulation)', 'full': 'Full optimization per variant'}
RESULT_FILE = 'sensitivity.json'
# confirmation before a longer analysis (design D3)
CONFIRM_SECONDS = 600
ESTIMATE_SECONDS_PER_STAGE = 2.0


def parameterRows(scenario, parms):
    """[{'key', 'label', 'unit', 'base'}] of the parameters a variant can change (design D1); a parameter without a base
    value in the scenario (e.g. a cost group without start price) is left out"""
    sc = scenario['scenario']
    groups = scenario.get('groups', {})
    rows = [{'key': 'interest_pct', 'label': tr_msg('Interest rate'), 'unit': '%/a', 'base': float(sc.get('interest_pct') or 0)},
            {'key': 'period_a', 'label': tr_msg('Period'), 'unit': 'a', 'base': float(sc.get('period_a') or 0)}]
    for g in PRICE_GROUPS:
        price = (groups.get(g) or {}).get('start_price')
        if price is not None:
            rows.append({'key': 'price:' + g, 'label': tr_msg('Start price {}').format(tr_msg(g)), 'unit': '€/kWh', 'base': float(price)})
    for g in CURVE_GROUPS:
        if scenario.get('curves', {}).get(g):
            rows.append({'key': 'price:' + g, 'label': tr_msg('Price curve {} (factor)').format(tr_msg(g)), 'unit': '×', 'base': 1.0})
    for g in ESCALATION_GROUPS:
        if g in groups:
            rows.append({'key': 'escalation:' + g, 'label': tr_msg('Escalation {}').format(tr_msg(g)), 'unit': '%/a',
                         'base': float(groups[g].get('escalation_pct') or 0)})
    for key, label in (('factor:pipe', 'Pipe costs (factor)'), ('factor:trench', 'Trench costs (factor)'), ('factor:pumps', 'Pump costs (factor)'),
                       ('factor:components', 'Component costs (factor)')):
        rows.append({'key': key, 'label': tr_msg(label), 'unit': '×', 'base': 1.0})
    for key, label, unit in (('price_kh', 'Penalty per degree hour', '€/Kh'), ('price_kwh', 'Penalty per unmet kWh', '€/kWh'),
                             ('dp_spez_max', 'Limit specific pressure loss', 'Pa/m'), ('v_max', 'Limit velocity', 'm/s')):
        if parms.get(key) is not None:
            rows.append({'key': key, 'label': tr_msg(label), 'unit': unit, 'base': float(parms[key])})
    return rows


def boundValue(base, mode, value):
    """a − or + value of the table: absolute, or relative in % of the base"""
    return float(value) if mode == 'abs' else base * (1 + float(value) / 100)


def variedBounds(varied):
    """{key: (base, low, high)} of the varied rows [{'key', 'base', 'mode', 'minus', 'plus'}]; the period as whole years"""
    bounds = {}
    for row in varied:
        low, high = boundValue(row['base'], row['mode'], row['minus']), boundValue(row['base'], row['mode'], row['plus'])
        if row['key'] == 'period_a':
            low, high = float(round(low)), float(round(high))
        bounds[row['key']] = (row['base'], low, high)
    return bounds


def designVariants(bounds, design='one_at_a_time', size=20, seed=0):
    """[{'name', 'values': {key: value}}] of a design (design D3), the base first; every variant names every varied key"""
    base = {key: b for key, (b, _, _) in bounds.items()}
    variants = [{'name': 'base', 'values': dict(base)}]
    keys = list(bounds)
    if design == 'one_at_a_time':
        for key in keys:
            for sign, index in (('-', 1), ('+', 2)):
                variants.append({'name': '{} {}'.format(key, sign), 'values': dict(base, **{key: bounds[key][index]})})
    elif design == 'combinations':
        for k, combo in enumerate(itertools.product((0, 1, 2), repeat=len(keys))):
            if all(c == 0 for c in combo):
                continue
            variants.append({'name': 'c{}'.format(k), 'values': {key: bounds[key][c] for key, c in zip(keys, combo)}})
    elif design == 'sample':
        rng = np.random.default_rng(int(seed))
        # Latin hypercube: each parameter's range cut into size strata, each stratum used once
        strata = {key: (rng.permutation(size) + rng.random(size)) / size for key in keys}
        for k in range(size):
            values = {}
            for key in keys:
                _, low, high = bounds[key]
                value = low + strata[key][k] * (high - low)
                values[key] = float(round(value)) if key == 'period_a' else float(value)
            variants.append({'name': 's{}'.format(k + 1), 'values': values})
    else:
        raise ValueError(design)
    return variants


def variantCount(n_varied, design, size):
    if design == 'one_at_a_time':
        return 2 * n_varied + 1
    if design == 'combinations':
        return 3 ** n_varied
    return size + 1


def applyOverrides(scenario, overrides):
    """a copy of the scenario with the variant's scenario values (design D2); the cost factor of the pipes as
    scenario['cost_factors']['pipe'], read where the pipe costs are"""
    if not overrides:
        return scenario
    result = copy.deepcopy(scenario)
    sc, groups = result['scenario'], result.setdefault('groups', {})
    for key, value in overrides.items():
        kind, _, name = key.partition(':')
        if key in ('interest_pct', 'period_a'):
            sc[key] = int(round(value)) if key == 'period_a' else value
        elif kind == 'price' and name in CURVE_GROUPS:
            result['curves'][name] = [(t, price * value) for t, price in result.get('curves', {}).get(name, [])]
        elif kind == 'price':
            groups.setdefault(name, {'cost_group': name, 'start_price': None, 'escalation_pct': 0.0})['start_price'] = value
        elif kind == 'escalation':
            groups.setdefault(name, {'cost_group': name, 'start_price': None, 'escalation_pct': 0.0})['escalation_pct'] = value
        elif key == 'factor:trench':
            result['trench'] = {surface: (a * value, b * value) for surface, (a, b) in result.get('trench', {}).items()}
        elif key == 'factor:pumps':
            pumps = result.setdefault('components', {}).get('pumps')
            if pumps:
                result['components']['pumps'] = dict(pumps, a_eur=pumps['a_eur'] * value, b_eur=pumps['b_eur'] * value)
        elif key == 'factor:pipe':
            result.setdefault('cost_factors', {})['pipe'] = value
        elif key == 'factor:components':
            # read where the component items are costed (component-costs D3)
            result.setdefault('cost_factors', {})['components'] = value
        else:
            raise KeyError(key)
    return result


def variantParameters(parms, values):
    """the run parameters of a variant: the penalty prices and limits set, the scenario values as 'overrides'"""
    result = dict(parms)
    result['overrides'] = {key: value for key, value in values.items() if key not in RUN_KEYS}
    for key in RUN_KEYS:
        if key in values:
            result[key] = values[key]
    return result


def pipeCostFactor(scenario):
    return float((scenario.get('cost_factors') or {}).get('pipe', 1.0))


# ---------------------------------------------------------------- estimate (design D4)
def estimateBasis(cur, rows, run_parms):
    """the best iteration of the last run: {'iteration', 'npv', 'versions', 'stages', 'states', 'no_smaller'}; raises
    ValueError with the reason when there is none or the versions no longer carry its pipes"""
    from ..cost_optimization import lineState
    if not rows:
        raise ValueError(tr_msg('The loaded version has no cost optimization run.'))
    best = min(rows, key=lambda r: r['npv'])
    stage_versions = run_parms.get('stage_versions') or []
    if best.get('stage_states'):
        states = {version: {int(lid): bid for lid, bid in state.items()} for version, state in best['stage_states'].items()}
    else:
        states = {run_parms.get('version'): {int(lid): bid for lid, bid in (best.get('state') or {}).items()}}
    for version, state in states.items():
        cur.execute('SELECT nspname FROM pg_namespace WHERE nspname = %s;', (version,))
        if cur.fetchone() is None:
            raise ValueError(tr_msg('The version {} of the run does not exist anymore.').format(version))
        if lineState(cur, version) != state:
            raise ValueError(tr_msg('The pipes of version {} differ from the best iteration {} of the run: set its pipes again or run the '
                                    'optimization again.').format(version, best['iteration']))
    starts = [int(s['start']) for s in (run_parms.get('stages') or [])]
    stages = [{'version': v, 'start': s} for v, s in zip(stage_versions, starts)] if len(stage_versions) > 1 else None
    no_smaller = sorted({lid for r in rows for lid in (r.get('penalty_reverted') or [])})
    return {'iteration': best['iteration'], 'npv': best['npv'], 'versions': list(states), 'stages': stages, 'states': states, 'no_smaller': no_smaller}


def estimateVariant(cur, config, parms, settings, prices, basis, penalty_values, roots=None):
    """one variant of the estimate (worker thread): the NPV of the basis design with the variant's values and one step
    of the cost model with them. penalty_values: {version: {cid: (Kh, kWh)}} of the basis (they do not depend on
    prices). roots: stageRoots of the stage versions (a step names a line group's root)."""
    from ..cost_optimization import modelStep
    from .economic_data import loadScenario
    from .network_economics import evaluateVersion
    from .network_stages import stagesNpv
    from .penalties import penaltyCost, penaltyNpv
    scenario = applyOverrides(loadScenario(cur, parms['scenario']), parms.get('overrides'))
    sc = scenario['scenario']
    versions = basis['versions']
    evaluations = []
    for version in versions:
        evaluation = evaluateVersion(cur, dict(config, versionName=version), scenario, settings, profile_dir=prices)
        if 'npv' not in evaluation:
            raise ValueError(tr_msg('The results of version {} cannot be evaluated: {}').format(version, evaluation.get('missing') or evaluation.get('short')))
        evaluations.append(evaluation)
    yearly = [penaltyCost(penalty_values.get(v, {}), parms['price_kh'], parms['price_kwh']) for v in versions]
    if basis['stages']:
        result = stagesNpv(scenario, basis['stages'], evaluations, yearly)
        split, npv = dict(result['split']), result['npv']
    else:
        split = dict(evaluations[0]['npv']['split'])
        split['penalties'] = penaltyNpv(yearly[0], float(sc.get('interest_pct') or 0), int(sc.get('period_a') or 0))
        npv = sum(split.values())
    step = modelStep(cur, dict(config, versionName=versions[0]), parms, settings, prices, set(basis['no_smaller']), basis['stages'], write=False)
    steps = (step or {}).get('steps') or []
    after = dict(split)
    for s in steps:
        for key, value in (s.get('split') or {}).items():
            after[key] = after.get(key, 0.0) + value
    changes = []
    for s in steps:
        if basis['stages'] and roots is not None:
            root = (int(s['stage']) - 1, int(s['line']))
            targets = [(version, lid) for version, per in zip(versions, roots) for lid, r in per.items() if r == root]
        else:
            targets = [(versions[0], int(s['line']))]
        for version, lid in targets:
            changes.append({'version': version, 'line': lid, 'before': sorted(s['before'].values()), 'after': sorted(s['after'].values()),
                            'larger': bool(s.get('larger'))})
    return {'npv': npv, 'npv_after': npv + sum(float(s['dnpv']) for s in steps), 'split': split, 'split_after': after,
            'changes': changes, 'n_changed': len(steps),
            # the validation writes them into its child versions (sensitivity-validation D3)
            'steps': [{'line': int(s['line']), 'stage': int(s.get('stage') or 1), 'after': {str(seq): int(pid) for seq, pid in s['after'].items()}}
                      for s in steps]}


# ---------------------------------------------------------------- statistics (design D7)
def ranks(values):
    """ranks with ties averaged (1-based)"""
    values = np.asarray(values, dtype=float)
    order = np.argsort(values, kind='mergesort')
    result = np.empty(len(values))
    result[order] = np.arange(1, len(values) + 1)
    for value in np.unique(values):
        tie = values == value
        result[tie] = result[tie].mean()
    return result


def spearman(x, y):
    """Spearman rank correlation; 0 when one of them does not vary"""
    rx, ry = ranks(x), ranks(y)
    if np.std(rx) == 0 or np.std(ry) == 0:
        return 0.0
    return float(np.corrcoef(rx, ry)[0, 1])


def resultNpv(variant):
    """the NPV a variant's results are compared by: after the step (estimate) or of the run (full)"""
    result = variant.get('result') or {}
    return result.get('npv_after', result.get('npv'))


def tornado(analysis):
    """[(key, npv at −, npv at +)] sorted by the swing, of a one-at-a-time design; [] otherwise"""
    if analysis.get('design') != 'one_at_a_time':
        return []
    by_name = {v['name']: v for v in analysis['variants'] if v.get('result')}
    rows = []
    for key in analysis['bounds']:
        low, high = by_name.get('{} -'.format(key)), by_name.get('{} +'.format(key))
        if low and high:
            rows.append((key, resultNpv(low), resultNpv(high)))
    return sorted(rows, key=lambda r: -abs(r[2] - r[1]))


def correlations(analysis):
    """[(key, Spearman rank correlation with the NPV)] sorted by magnitude"""
    done = [v for v in analysis['variants'] if v.get('result')]
    npv = [resultNpv(v) for v in done]
    rows = [(key, spearman([v['values'][key] for v in done], npv)) for key in analysis['bounds']]
    return sorted(rows, key=lambda r: -abs(r[1]))


def flips(analysis):
    """{(version, line): {'before': pipes of the basis, 'base': pipes after the base variant's step or None, 'after':
    {variant name: pipes}}} of the lines where a variant ends with other pipes than the base variant. The base variant's
    own step is the reference, not a sensitivity: a line it changes the same way in every variant (e.g. a step the run
    already simulated and found worse, the cost model's error) is not listed."""
    done = [v for v in analysis['variants'] if v.get('result')]
    changes = {v['name']: {(c['version'], int(c['line'])): c for c in v['result'].get('changes', [])} for v in done}
    base = changes.get('base', {})
    result: dict = {}
    for key in sorted({key for per in changes.values() for key in per}):
        before = next(per[key]['before'] for per in changes.values() if key in per)
        reference = sorted(base[key]['after']) if key in base else sorted(before)
        after = {}
        for v in done:
            if v['name'] == 'base':
                continue
            final = changes[v['name']][key]['after'] if key in changes[v['name']] else before
            if sorted(final) != reference:
                after[v['name']] = final
        if after:
            result[key] = {'before': before, 'base': base[key]['after'] if key in base else None, 'after': after}
    return result


def flipColumns(analysis):
    """the variants that change at least one line, in their order: the columns of the flip table"""
    changing = {name for entry in flips(analysis).values() for name in entry['after']}
    return [v['name'] for v in analysis['variants'] if v['name'] in changing]


def pipeText(ids, catalog, before=None):
    """the pipes of a line as one text (a bundle of equal pipes once), with ↑ or ↓ against the pipes before"""
    names = []
    for i in ids:
        name = str(catalog.get(int(i), {}).get('name', i))
        if name not in names:
            names.append(name)
    text = ', '.join(names)
    if before:
        d_new = max((float(catalog.get(int(i), {}).get('d') or 0) for i in ids), default=0.0)
        d_old = max((float(catalog.get(int(i), {}).get('d') or 0) for i in before), default=0.0)
        text += ' ↑' if d_new > d_old else ' ↓' if d_new < d_old else ''
    return text


def differences(analysis):
    """{variant name: number of lines ending with other pipes than the base variant}"""
    counts: dict = {}
    for entry in flips(analysis).values():
        for name in entry['after']:
            counts[name] = counts.get(name, 0) + 1
    return counts


def robustness(analysis):
    """{(version, line): share of the variants (without the base) ending with other pipes than the base variant}"""
    done = [v for v in analysis['variants'] if v.get('result') and v['name'] != 'base']
    if not done:
        return {}
    return {key: len(entry['after']) / len(done) for key, entry in flips(analysis).items()}


def baseStep(analysis, rows):
    """the base variant's own step of an estimate, against the run: {'lines': [(line, larger)], 'tested': the run
    simulated this step after its best iteration, 'iteration', 'npv_diff' simulated, 'model_diff' expected} or None"""
    if analysis.get('mode') != 'estimate':
        return None
    base = next((v for v in analysis['variants'] if v['name'] == 'base' and v.get('result')), None)
    lines = sorted({(int(c['line']), bool(c['larger'])) for c in (base or {}).get('result', {}).get('changes', [])})
    if not lines:
        return None
    basis = analysis.get('basis') or {}
    by_iteration = {r['iteration']: r for r in rows}
    best, after = by_iteration.get(basis.get('iteration')), by_iteration.get((basis.get('iteration') or 0) + 1)
    info = {'lines': lines, 'tested': False}
    if best and after:
        run_lines = sorted({(int(s['line']), bool(s.get('larger'))) for s in best.get('steps') or []})
        info.update(tested=run_lines == lines, iteration=after['iteration'], npv_diff=after['npv'] - best['npv'],
                    model_diff=(best['npv_next'] - best['npv']) if best.get('npv_next') is not None else None)
    return info


def signedMoney(value):
    return ('+' if value >= 0 else '−') + '{:,.0f}'.format(abs(value)).replace(',', "'")


def baseStepText(info):
    if not info:
        return ''
    lines = ', '.join('{} {}'.format(line, tr_msg('larger') if larger else tr_msg('smaller')) for line, larger in info['lines'])
    text = tr_msg("The base variant's own step (the cost model with the run's values): {}.").format(lines)
    if info.get('tested'):
        text += ' ' + tr_msg('The run simulated this step as iteration {}: NPV {} € against the {} € the cost model expected, so it was '
                             'not kept. It is the reference of the variants, not a sensitivity.').format(
            info['iteration'], signedMoney(info['npv_diff']), signedMoney(info['model_diff'] or 0.0))
    else:
        text += ' ' + tr_msg('It is the reference of the variants, not a sensitivity: the run stopped before the cost model found no change.')
    return text


# ---------------------------------------------------------------- validation by simulation (change sensitivity-validation)
VALIDATION_CHOICES = ('all', 'selected', 'filtered')
VALIDATION_SUFFIX = '_v'


def canValidate(analysis):
    """None, or why the analysis cannot be validated: only an estimate that saved the steps of its variants (D3, D6)"""
    if not analysis or analysis.get('mode') != 'estimate':
        return tr_msg('Only an estimate can be validated.')
    done = [v for v in analysis.get('variants', []) if v.get('result')]
    if not done:
        return tr_msg('The estimate has no results.')
    if any('steps' not in v['result'] for v in done):
        return tr_msg('The estimate was saved before the steps of the variants were saved: run the estimate again.')
    if not any(v['result']['steps'] for v in done):
        return tr_msg('No variant of the estimate changes a pipe: there is nothing to simulate.')
    return None


def validationTargets(analysis, choice, selected=None, passing=None):
    """the names of the variants to simulate: those with a step among all, the selected one or those passing the filter
    (D1, D6)"""
    done = [v for v in analysis.get('variants', []) if v.get('result') and v['result'].get('steps')]
    if choice == 'selected':
        done = [v for v in done if v['name'] == selected]
    elif choice == 'filtered' and passing is not None:
        done = [v for v in done if v['name'] in set(passing)]
    return [v['name'] for v in done]


def validationVersion(base_version, existing):
    """the next free child version name <version>_v<k> (D2, D6)"""
    k = 1
    while '{}{}{}'.format(base_version, VALIDATION_SUFFIX, k) in existing:
        k += 1
    return '{}{}{}'.format(base_version, VALIDATION_SUFFIX, k)


def validationLimits(cur, config, parms, settings, prices, versions):
    """the lines of each simulated version over a limit (D4): {version: {'peak': [lines], 'p_max': bool}} (worker thread)"""
    from ..cost_optimization import runScenario
    from .cost_model_data import buildModel
    scenario = runScenario(cur, parms)
    result = {}
    for version in versions:
        model = buildModel(cur, dict(config, versionName=version), scenario, parms['pairs'], settings, profile_dir=prices)
        if model is None:
            continue
        model.dp_spez_max, model.v_max = parms['dp_spez_max'], parms['v_max']
        result[version] = model.limitLines()
    return result


def validationResult(variant, row, versions, limits):
    """the comparison of a variant's forecast with its simulation (D4): row is iteration 0 of the validation run"""
    result = variant['result']
    basis, forecast, simulated = float(result['npv']), float(result['npv_after']), float(row['npv'])
    error = simulated - forecast
    penalty_basis = float((result.get('split') or {}).get('penalties', 0.0))
    penalty_run = float((row.get('split') or {}).get('penalties', 0.0))
    return {'npv_basis': basis, 'npv_forecast': forecast, 'npv_simulated': simulated, 'error_eur': error,
            'error_pct': 100 * error / abs(simulated) if simulated else None, 'confirmed': simulated < basis,
            'penalty_change': penalty_run - penalty_basis, 'limits': limits, 'versions': list(versions)}


def limitText(limits):
    """the lines over a limit of a validation, per version when there are several"""
    parts = []
    for version, per in (limits or {}).items():
        items = [str(lid) for lid in per.get('peak', [])] + ([tr_msg('plant pressure above p_max')] if per.get('p_max') else [])
        if items:
            parts.append(('{}: '.format(version) if len(limits) > 1 else '') + ', '.join(items))
    return '; '.join(parts)


def validationRows(analysis):
    """per variant with a step: [name, basis, forecast, simulated, error €, error %, confirmed, penalty change, limits,
    versions], or the reason it has none"""
    rows = []
    for v in analysis.get('variants', []):
        result = v.get('result') or {}
        if not result:
            continue
        check = v.get('validation')
        if check:
            rows.append([v['name'], check['npv_basis'], check['npv_forecast'], check['npv_simulated'], check['error_eur'], check['error_pct'],
                         tr_msg('yes') if check['confirmed'] else tr_msg('no'), check['penalty_change'], limitText(check['limits']),
                         ', '.join(check['versions'])])
        else:
            reason = tr_msg('not simulated: the step changes no pipe') if not result.get('steps') else tr_msg('not selected')
            rows.append([v['name'], result.get('npv'), result.get('npv_after'), None, None, None, reason, None, '', ''])
    return rows


# ---------------------------------------------------------------- result file (design D6)
def sensitivityPath(config):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', config['versionName'], RESULT_FILE)


def saveAnalysis(config, analysis):
    with open(sensitivityPath(config), 'w', encoding='utf-8') as f:
        json.dump(analysis, f, indent=1, default=str)


def loadAnalysis(config):
    path = sensitivityPath(config)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)
