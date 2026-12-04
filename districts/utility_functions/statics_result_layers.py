"""Layer group 'Statics results' (change statics-result-layers): PostgreSQL query layers on the result tables of the
loaded version (no copies, no DB objects), the envelope or one load step and friction case, styled by utilisation."""
from qgis.core import (
    Qgis, QgsApplication, QgsAuthMethodConfig, QgsCategorizedSymbolRenderer, QgsDataProvider, QgsDataSourceUri,
    QgsPalLayerSettings, QgsProject, QgsRendererCategory, QgsRuleBasedRenderer, QgsSymbol, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

from . import statics_db as sdb
from . import statics_solve_db as ssd
from .translations import tr_msg

RESULT_PROPERTY = 'districts_statics_results'
VIEW_PROPERTY = 'districts_statics_results_view'
#layer kinds, in the order of the group (top first)
FINDINGS, PADS, ELEMENTS, FATIGUE, FLEXIBLE = 'findings', 'pads', 'elements', 'fatigue', 'flexible'
SWITCHING = (ELEMENTS, PADS)
UTILISATION_COLORS = ('#1a9641', '#e6e600', '#fdae61', '#d7191c')
NO_VERDICT_COLOR = '#9e9e9e'
SEVERITY_COLORS = {'error': '#d7191c', 'warning': '#fdae61'}
PAD_SIZES = ((40, 2.5), (80, 3.5), (None, 4.5))


def stepLabel(step):
    return {'heat_up': tr_msg('heat-up'), 'cooling': tr_msg('cool-down'), 'reheat': tr_msg('reheat')}.get(step, step)


def caseLabel(case):
    return {ssd.CASE_MIN: tr_msg('μ min'), ssd.CASE_DESIGN: tr_msg('μ max design'), ssd.CASE_MAX: tr_msg('μ max')}.get(case, case)


def viewLabel(view):
    if view == ssd.VIEW_ENVELOPE:
        return tr_msg('envelope')
    return '{}, {}'.format(stepLabel(view[0]), caseLabel(view[1]))


def layerName(kind, view=ssd.VIEW_ENVELOPE):
    names = {FINDINGS: tr_msg('Statics findings'), PADS: tr_msg('Statics pads'), ELEMENTS: tr_msg('Statics elements'), FLEXIBLE: tr_msg('Statics flexible pipes'),
             FATIGUE: tr_msg('Statics fatigue')}
    if kind in SWITCHING:
        return '{} ({})'.format(names[kind], viewLabel(view))
    return names[kind]


def groupName(state):
    name = tr_msg('Statics results')
    return name + ' ' + tr_msg('(out of date)') if state == sdb.STATE_OUT_OF_DATE else name


def utilisationClasses(field):
    """(label, expression, colour) of the four classes; the grey ELSE class takes rows without a verdict."""
    f = '"{}"'.format(field)
    return [
        ('≤ 0.5', '{} <= 0.5'.format(f), UTILISATION_COLORS[0]),
        ('0.5 – 0.8', '{0} > 0.5 AND {0} <= 0.8'.format(f), UTILISATION_COLORS[1]),
        ('0.8 – 1.0', '{0} > 0.8 AND {0} <= 1.0'.format(f), UTILISATION_COLORS[2]),
        ('> 1.0', '{} > 1.0'.format(f), UTILISATION_COLORS[3]),
        (tr_msg('no verdict'), 'ELSE', NO_VERDICT_COLOR),
    ]


def _rule(symbol, expression, label):
    return QgsRuleBasedRenderer.Rule(symbol, 0, 0, expression, label)


def utilisationRenderer(field):
    root = QgsRuleBasedRenderer.Rule(None)
    for label, expression, color in utilisationClasses(field):
        symbol = QgsSymbol.defaultSymbol(Qgis.GeometryType.Line)
        symbol.setColor(QColor(color))
        symbol.setWidth(1.2)
        root.appendChild(_rule(symbol, expression, label))
    return QgsRuleBasedRenderer(root)


def padClasses():
    """(label, expression, size) by pad thickness in mm."""
    out, lower = [], None
    for upper, size in PAD_SIZES:
        if upper is None:
            out.append(('> {} mm'.format(lower), '"pad_thickness_mm" > {}'.format(lower), size))
        elif lower is None:
            out.append(('≤ {} mm'.format(upper), '"pad_thickness_mm" <= {}'.format(upper), size))
        else:
            out.append(('{} – {} mm'.format(lower, upper), '"pad_thickness_mm" > {} AND "pad_thickness_mm" <= {}'.format(lower, upper), size))
        lower = upper
    return out


def padRenderer():
    root = QgsRuleBasedRenderer.Rule(None)
    for label, expression, size in padClasses():
        symbol = QgsSymbol.defaultSymbol(Qgis.GeometryType.Point)
        symbol.setColor(QColor('#2b83ba'))
        symbol.setSize(size)
        root.appendChild(_rule(symbol, expression, label))
    return QgsRuleBasedRenderer(root)


def findingsRenderer():
    categories = []
    labels = {'error': tr_msg('error'), 'warning': tr_msg('warning')}
    for severity, color in SEVERITY_COLORS.items():
        symbol = QgsSymbol.defaultSymbol(Qgis.GeometryType.Point)
        symbol.setColor(QColor(color))
        symbol.setSize(4)
        categories.append(QgsRendererCategory(severity, symbol, labels[severity]))
    return QgsCategorizedSymbolRenderer('severity', categories)


def ruleLabels(layer):
    settings = QgsPalLayerSettings()
    settings.fieldName = 'rule'
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)


def _credentials(config):
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(config['auth_id'], auth_cfg, True)
    return auth_cfg.config('username'), auth_cfg.config('password')


def _sql(kind, schema, view):
    if kind == ELEMENTS:
        return ssd.elementsSql(schema, view)
    if kind == PADS:
        return ssd.padsSql(schema, view)
    if kind == FATIGUE:
        return ssd.fatigueSql(schema)
    if kind == FLEXIBLE:
        return ssd.flexibleSql(schema)
    return ssd.findingsSql(schema)


def _uri(config, credentials, kind, view, srid):
    uri = QgsDataSourceUri()
    uri.setConnection(config['host'], config['port'], config['projectName'], *credentials)
    uri.setDataSource('', '({})'.format(_sql(kind, config['versionName'], view)), 'geom', '', 'id')
    #given, so QGIS does not scan the query for the geometry type
    uri.setWkbType(Qgis.WkbType.LineStringZ if kind in (ELEMENTS, FATIGUE, FLEXIBLE) else Qgis.WkbType.PointZ)
    if srid:
        uri.setSrid(str(srid))
    return uri.uri(False)


def resultGroup():
    for group in QgsProject.instance().layerTreeRoot().findGroups(True):
        if group.customProperty(RESULT_PROPERTY):
            return group
    return None


def resultLayers():
    """{kind: layer} of the loaded result group."""
    return {layer.customProperty(RESULT_PROPERTY): layer for layer in QgsProject.instance().mapLayers().values()
            if layer.customProperty(RESULT_PROPERTY)}


def currentView():
    group = resultGroup()
    view = group.customProperty(VIEW_PROPERTY) if group is not None else None
    if not view or view == ssd.VIEW_ENVELOPE:
        return ssd.VIEW_ENVELOPE
    return tuple(view.split('|'))


def removeStaticsResultLayers():
    project = QgsProject.instance()
    for layer in resultLayers().values():
        project.removeMapLayer(layer.id())
    group = resultGroup()
    if group is not None:
        group.parent().removeChildNode(group)


def _srid(cur, schema):
    cur.execute("SELECT Find_SRID(%s, 'statics_result_elements', 'geom') AS srid;", (schema,))
    return cur.fetchone()['srid']


def loadStaticsResultLayers(config, cur, view=ssd.VIEW_ENVELOPE):
    """Loads (or reloads) the group of the loaded version; returns {kind: layer}, None without a calculation run."""
    removeStaticsResultLayers()
    schema = config['versionName']
    state = ssd.resultState(cur, schema)
    if state == sdb.STATE_MISSING:
        return None
    credentials = _credentials(config)
    srid = _srid(cur, schema)
    root = QgsProject.instance().layerTreeRoot()
    group = root.insertGroup(0, groupName(state))
    group.setCustomProperty(RESULT_PROPERTY, True)
    group.setCustomProperty(VIEW_PROPERTY, _viewKey(view))
    layers = {}
    for kind in (FINDINGS, PADS, ELEMENTS, FLEXIBLE, FATIGUE):
        layer = QgsVectorLayer(_uri(config, credentials, kind, view, srid), layerName(kind, view), 'postgres')
        if not layer.isValid():
            continue
        layer.setCustomProperty(RESULT_PROPERTY, kind)
        layer.setReadOnly(True)
        if kind in (ELEMENTS, FATIGUE, FLEXIBLE):
            layer.setRenderer(utilisationRenderer('fatigue_utilisation' if kind == FATIGUE else 'utilisation'))
        elif kind == PADS:
            layer.setRenderer(padRenderer())
        else:
            layer.setRenderer(findingsRenderer())
            ruleLabels(layer)
        QgsProject.instance().addMapLayer(layer, False)
        node = group.addLayer(layer)
        if kind == FATIGUE:
            node.setItemVisibilityChecked(False)
        layers[kind] = layer
    return layers


def _viewKey(view):
    return view if view == ssd.VIEW_ENVELOPE else '|'.join(view)


def setResultView(config, cur, view):
    """Switches the elements and pads layers to a view; the fatigue and findings layers stay as they are."""
    group = resultGroup()
    layers = resultLayers()
    if group is None or not all(kind in layers for kind in SWITCHING):
        return loadStaticsResultLayers(config, cur, view)
    credentials = _credentials(config)
    srid = _srid(cur, config['versionName'])
    for kind in SWITCHING:
        layer = layers[kind]
        #keeps the renderer: the geometry type does not change
        layer.setDataSource(_uri(config, credentials, kind, view, srid), layerName(kind, view), 'postgres',
                            QgsDataProvider.ProviderOptions())
        layer.triggerRepaint()
    group.setCustomProperty(VIEW_PROPERTY, _viewKey(view))
    return layers


def refreshStaticsResultLayers(config, cur):
    """Reloads a shown group with its view (after a model build or a calculation); does nothing without one."""
    if resultGroup() is None:
        return None
    return loadStaticsResultLayers(config, cur, currentView())
