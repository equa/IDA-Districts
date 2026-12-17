# coding=utf-8
"""Costed components of the plant and customer templates, per project (OpenSpec change component-costs, D1, D2):
<project>\\components.json with each component's type (a key of public.component_costs), its size source and its stage
rule. Detected from the templates, changed by the user; the list functions of the network pump list work on it."""
import json
import math
import os
import re

from .network_pumps import FEATURES, entryKey, markMissing, mergeDetection, removeEntry, templatePath
from .template_graph import parseTemplate

COMPONENT_FILE = 'components.json'
SIZE_SOURCES = ('parameter', 'formula', 'peak', 'count')
STAGE_RULES = ('steps', 'all_stages')
# 'peak' of a plant: its heat (or cold) into the network
PEAKS = ('heat', 'cold')
UNLIMITED = 99999.0  # the default QMax of IDA's boilers and chillers: no limit, so no size

# IDA type -> (component type, size source, expression, unit, stage rule) per feature type, or for both (None); a
# customer's heat exchanger is its substation, a plant's one a heat exchanger station. Valves and expansion vessels
# are not proposed: the substation and plant prices include them (economic-scenario-ui D4).
DETECTED_TYPES: dict = {
    '|hx|': {'customer': ('heat_exchanger', 'formula', 'QRat/1000', 'kW', 'all_stages'),
             'energy_plant': ('heat_exchanger_station', 'formula', 'QRat/1000', 'kW', 'steps')},
    'HP_B2B': {None: ('heat_pump_brine', 'formula', 'Q_cond_1*nUnits/1000', 'kW', 'steps')},
    'HP_B2B_': {None: ('heat_pump_brine', 'formula', 'Q_cond_1*nUnits/1000', 'kW', 'steps')},
    'TANKSTRAT': {None: ('tank', 'formula', 'pi*rTank^2*hTank', 'm³', 'all_stages')},
    'BOIL1CIRC': {None: ('boiler', 'parameter', 'QMax', 'kW', 'steps')},
    'CHIL1CIRC': {None: ('chiller', 'parameter', 'QMax', 'kW', 'steps')},
}
# a QMax at IDA's default (or unset) has no meaning as a size: the plant's simulated peak instead (T12)
PEAK_IF_UNLIMITED = {'BOIL1CIRC': 'heat', 'CHIL1CIRC': 'cold'}
# IDA's default values of the parameters the expressions use, where a template does not set them
DEFAULTS = {'|hx|': {'QRat': 10000.0}, 'BOIL1CIRC': {'QMax': UNLIMITED}, 'CHIL1CIRC': {'QMax': UNLIMITED},
            'TANKSTRAT': {'hTank': 1.2, 'rTank': 0.55}, 'HP_B2B': {'nUnits': 1.0}, 'HP_B2B_': {'nUnits': 1.0}}

_PAR = re.compile(r'^\s*\(:PAR :N \|?([^|\s)]+)\|? :V ([^\s)]+)\)', re.M)
# a component's model resource, e.g. the dimensioning of a heat pump: (:RES :N |model| :V "HP_B2B_MODEL")
_MODEL = re.compile(r'^\s*\(:RES :N \|?model\|? :V "([^"]+)"\)', re.M)
MODEL_KEY = '@model'


def componentFilePath(config):
    return os.path.join(config['pathProjects'] + config['projectName'], COMPONENT_FILE)


def entryName(feature, template, component):
    return '{}_{}_{}'.format(feature, template, component)


def newEntry(feature, template, component, type, size_source, expr, unit, stage_rule, source='found', ida_type='', name=''):
    return {'name': name or entryName(feature, template, component), 'feature': feature, 'template': template, 'component': component,
            'ida_type': ida_type, 'type': type, 'size': {'source': size_source, 'expr': expr, 'unit': unit}, 'stage_rule': stage_rule,
            'source': source}


def loadComponentList(config):
    """{'entries': [...], 'removed': [[feature, template, component], ...]}, or None without the file"""
    path = componentFilePath(config)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    data.setdefault('entries', [])
    data.setdefault('removed', [])
    return data


def saveComponentList(config, data):
    clean = {'entries': [{k: v for k, v in e.items() if k != 'missing'} for e in data['entries']],
             'removed': [list(key) for key in data['removed']]}
    with open(componentFilePath(config), 'w', encoding='utf-8') as f:
        json.dump(clean, f, indent=1, ensure_ascii=False)


def templateParameters(text):
    """{component: {parameter: value}} of a template's text: the (:PAR :N name :V value) lines of each component block;
    the block's first line is skipped, it may hold the stored state of a sub model (:X ...) with other values"""
    from .template_graph import _HEADER, topLevelBlocks
    result: dict = {}
    for block in topLevelBlocks(text):
        lines = block.splitlines()
        header = _HEADER.search(lines[0]) if lines else None
        if not header:
            continue
        body = '\n'.join(lines[1:])
        values: dict = {}
        for name, value in _PAR.findall(body):
            try:
                values[name] = float(value)
            except ValueError:
                continue
        model = _MODEL.search(body)
        if model:
            values[MODEL_KEY] = model.group(1)
        # a DB-RESOURCE block (a model of the template) is kept under its name like a component
        result[header.group(1)] = values
    return result


def libraryModelPower(lib_dir, model):
    """Q_cond_1 [W] of a heat pump model in IDA's resource database (lib/districts/dbdata.lsp): the number after the
    first dimensioning point of its DB-OBJECT; None when not found"""
    path = os.path.join(lib_dir or '', 'lib', 'districts', 'dbdata.lsp')
    if not lib_dir or not os.path.exists(path):
        return None
    with open(path, encoding='utf-8', errors='replace') as f:
        text = f.read()
    match = re.search(r'^\(DB-OBJECT :TYPE \|HP_B2B_model\| :ATTRIBUTES \(\S+ "' + re.escape(model) + r'"(.*?)\)\)', text, re.M | re.S)
    if not match:
        return None
    tokens = re.sub(r'"[^"]*"', ' ', match.group(1)).split()
    for k, token in enumerate(tokens[:-1]):
        if token.lower().startswith('dimpoint'):
            try:
                return float(tokens[k + 1])
            except ValueError:
                return None
    return None


def readTemplate(path, lib_dir=None):
    """({component: IDA type}, {component: {parameter: value}}) of a template file; a component with a model resource
    gets the resource's parameters it does not set itself, from the template's files (its folder and the template file
    beside the folder) or from IDA's resource database"""
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        text = f.read()
    types, _, _ = parseTemplate(text)
    parameters = templateParameters(text)
    folder = os.path.dirname(path)
    others = [os.path.join(folder, name) for name in sorted(os.listdir(folder)) if name.lower().endswith('.idm')]
    others.append(folder + '.idm')
    resources: dict = {}
    for other in others:
        if os.path.normcase(other) == os.path.normcase(path) or not os.path.exists(other):
            continue
        with open(other, encoding='utf-8-sig', errors='replace') as f:
            resources.update(templateParameters(f.read()))
    resources.update(parameters)
    for comp, values in parameters.items():
        model = values.get(MODEL_KEY)
        if not model:
            continue
        for name, value in resources.get(model, {}).items():
            values.setdefault(name, value)
        if parameterValue(values, 'Q_cond_1') is None:
            power = libraryModelPower(lib_dir, model)
            if power is not None:
                values['Q_cond_1'] = power
    return types, parameters


def detectComponents(path, feature):
    """[entry fields] of the costed components of one template file"""
    types, parameters = readTemplate(path)
    found = []
    for comp, typ in sorted(types.items()):
        rules = DETECTED_TYPES.get(typ)
        if not rules:
            continue
        rule = rules.get(feature) or rules.get(None)
        if not rule:
            continue
        ctype, source, expr, unit, stage = rule
        if typ in PEAK_IF_UNLIMITED:
            qmax = parameterValue(parameters.get(comp, {}), 'QMax', DEFAULTS.get(typ, {}))
            if qmax is None or qmax >= UNLIMITED:
                source, expr = 'peak', PEAK_IF_UNLIMITED[typ]
        found.append({'component': comp, 'ida_type': typ, 'type': ctype, 'source': source, 'expr': expr, 'unit': unit, 'stage_rule': stage})
    return found


def detectProject(config, templates):
    """Detection on the project's templates {feature: [t_name]}: ({key: entry}, [(feature, t_name, warning)])"""
    found, warnings = {}, []
    for feature, t_names in templates.items():
        for t_name in t_names:
            path = templatePath(config, feature, t_name)
            if not os.path.exists(path):
                warnings.append((feature, t_name, ('missing_template', path, '')))
                continue
            for c in detectComponents(path, feature):
                entry = newEntry(feature, t_name, c['component'], c['type'], c['source'], c['expr'], c['unit'], c['stage_rule'], ida_type=c['ida_type'])
                found[entryKey(entry)] = entry
    return found, warnings


def ensureComponentList(config, templates):
    """The project's component list; detected and saved if the project has none yet"""
    data = loadComponentList(config)
    if data is None:
        found, _ = detectProject(config, templates)
        data = mergeDetection(None, found)
        saveComponentList(config, data)
    return markMissing(config, data)


# ---------------------------------------------------------------- sizes (D2)
def parameterValue(values, name, defaults=None):
    """a parameter by name, case-insensitive (IDA writes some names upper case), else its default, else None"""
    for key, value in values.items():
        if key.lower() == name.lower() and not isinstance(value, str):
            return value
    for key, value in (defaults or {}).items():
        if key.lower() == name.lower():
            return value
    return None


_TOKEN = re.compile(r'\s*(?:(\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)|([A-Za-z_][A-Za-z_0-9]*)|(\*\*|[-+*/^()]))')


def evaluateFormula(expr, values, defaults=None):
    """the value of a small expression over parameter names (+ - * / ^ **, parentheses, pi), without eval; raises
    ValueError on a syntax error or an unknown name"""
    tokens, pos = [], 0
    expr = (expr or '').strip()
    while pos < len(expr):
        match = _TOKEN.match(expr, pos)
        if not match or match.end() == pos:
            raise ValueError('syntax: ' + expr[pos:])
        number, name, op = match.groups()
        tokens.append(('n', float(number)) if number else ('v', name) if name else ('o', '^' if op == '**' else op))
        pos = match.end()
    k = [0]

    def peek():
        return tokens[k[0]] if k[0] < len(tokens) else (None, None)

    def take():
        k[0] += 1
        return tokens[k[0] - 1] if k[0] <= len(tokens) else (None, None)

    def atom():
        kind, value = take()
        if kind == 'n':
            return value
        if kind == 'v':
            name = str(value)
            if name.lower() == 'pi':
                return math.pi
            found = parameterValue(values, name, defaults)
            if found is None:
                raise ValueError('unknown parameter: ' + name)
            return found
        if (kind, value) == ('o', '('):
            result = add()
            if take() != ('o', ')'):
                raise ValueError('missing )')
            return result
        if (kind, value) == ('o', '-'):
            return -power()
        raise ValueError('syntax: ' + str(value))

    def power():
        base = atom()
        if peek() == ('o', '^'):
            take()
            return base ** power()
        return base

    def mul():
        result = power()
        while peek() in (('o', '*'), ('o', '/')):
            op = take()[1]
            right = power()
            result = result * right if op == '*' else result / right
        return result

    def add():
        result = mul()
        while peek() in (('o', '+'), ('o', '-')):
            op = take()[1]
            right = mul()
            result = result + right if op == '+' else result - right
        return result

    result = add()
    if k[0] != len(tokens):
        raise ValueError('syntax: unexpected ' + str(tokens[k[0]][1]))
    return result


def entrySize(entry, parameters, peaks=None):
    """the size of one component of an entry: from its template's parameters {component: {name: value}}, from the
    simulated peaks {('heat'|'cold'): kW} of its plant, or a count; None when it cannot be determined"""
    size = entry.get('size') or {}
    source, expr = size.get('source'), size.get('expr')
    values = parameters.get(entry['component'], {})
    defaults = DEFAULTS.get(entry.get('ida_type'), {})
    try:
        if source == 'parameter':
            return parameterValue(values, expr, defaults)
        if source == 'formula':
            return evaluateFormula(expr, values, defaults)
        if source == 'count':
            return float(str(expr))
        if source == 'peak':
            return (peaks or {}).get(expr)
    except (ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None
    return None


def templateParameterSets(config, data):
    """{(feature, template): {component: {name: value}}} of the templates the entries use"""
    result = {}
    for entry in data.get('entries', []):
        key = (entry['feature'], entry['template'])
        if key in result:
            continue
        path = templatePath(config, *key)
        result[key] = readTemplate(path, config.get('pathDistricts'))[1] if os.path.exists(path) else {}
    return result


__all__ = ['COMPONENT_FILE', 'FEATURES', 'SIZE_SOURCES', 'STAGE_RULES', 'PEAKS', 'detectProject', 'ensureComponentList', 'entryKey',
           'entrySize', 'evaluateFormula', 'loadComponentList', 'markMissing', 'mergeDetection', 'newEntry', 'removeEntry',
           'saveComponentList', 'templateParameterSets', 'templateParameters']
