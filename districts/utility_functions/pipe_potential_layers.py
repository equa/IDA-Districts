# coding=utf-8
"""Layer group 'Pipe potential' (OpenSpec change pipe-potential, D5, D8): PostgreSQL query layers on the table
pipe_potential joined with the lines of the loaded version, one feature per line and pair. kW are computed in the
query with the ΔT of each pair as a constant, so a changed ΔT or unit only reloads the group."""
from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsClassificationQuantile, QgsDataSourceUri, QgsGradientColorRamp,
    QgsGraduatedSymbolRenderer, QgsProject, QgsRendererCategory, QgsSymbol, QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

from .pipe_potential import CP
from .statics_result_layers import _credentials, utilisationRenderer
from .translations import tr_msg

RESULT_PROPERTY = 'districts_pipe_potential'
# layer kinds in the order of the group (top first)
CAP_FIXED, CAP_RAISE, MARGIN, UTILISATION, BINDING = 'cap_fixed', 'cap_raise', 'margin', 'utilisation', 'binding'
KINDS = (CAP_FIXED, CAP_RAISE, MARGIN, UTILISATION, BINDING)
UNITS = ('kg/s', 'kW')
CRITERION_COLORS = {'R_max': '#d7191c', 'v_max': '#fdae61', 'dp_min': '#2b83ba', 'dp_plant': '#7b3294', 'p_max': '#1a1a1a'}


def layerName(kind, unit):
    names = {CAP_FIXED: tr_msg('Capacity without changing the plant'), CAP_RAISE: tr_msg('Capacity with plant raise'),
             MARGIN: tr_msg('Pipe margin'), UTILISATION: tr_msg('Utilisation'), BINDING: tr_msg('Binding limit')}
    return '{} [{}]'.format(names[kind], unit) if kind in (CAP_FIXED, CAP_RAISE, MARGIN) else names[kind]


def groupName(out_of_date=False):
    name = tr_msg('Pipe potential')
    return name + ' ' + tr_msg('(out of date)') if out_of_date else name


def criterionLabel(criterion):
    return {'R_max': tr_msg('pressure loss R_max'), 'v_max': tr_msg('velocity v_max'), 'dp_min': tr_msg('customer Δp_min'),
            'dp_plant': tr_msg('plant Δp limit'), 'p_max': tr_msg('pipe pressure rating')}.get(criterion, criterion or '')


def _schema(schema):
    if '"' in schema:
        raise ValueError(schema)
    return schema


def baseSql(schema):
    """one row per line and pair: the margin, both capacities in kg/s, the utilisation and the binding criterion of
    the capacity without changing the plant (min(b1, b2), D3)"""
    s = _schema(schema)
    return ('SELECT row_number() OVER (ORDER BY a.lid, a.supply) AS id, l.geom, a.lid, a.supply, a.return_seq, '
            'a.mdot_kg_s AS margin, a.utilisation, b1.approximate OR coalesce(b2.approximate, false) AS approximate, '
            'CASE WHEN b2.mdot_kg_s IS NULL THEN NULL ELSE LEAST(b1.mdot_kg_s, b2.mdot_kg_s) END AS cap_fixed, '
            'CASE WHEN b3.mdot_kg_s IS NULL THEN NULL ELSE LEAST(b1.mdot_kg_s, b3.mdot_kg_s) END AS cap_raise, '
            'CASE WHEN b2.mdot_kg_s IS NULL OR b1.mdot_kg_s <= b2.mdot_kg_s THEN b1.criterion ELSE b2.criterion END AS binding '
            'FROM "{s}".pipe_potential a JOIN "{s}".lines l ON l.id = a.lid '
            "LEFT JOIN \"{s}\".pipe_potential b1 ON b1.lid = a.lid AND b1.supply = a.supply AND b1.level = 'b1' "
            "LEFT JOIN \"{s}\".pipe_potential b2 ON b2.lid = a.lid AND b2.supply = a.supply AND b2.level = 'b2' "
            "LEFT JOIN \"{s}\".pipe_potential b3 ON b3.lid = a.lid AND b3.supply = a.supply AND b3.level = 'b3' "
            "WHERE a.level = 'a'").format(s=s)


def layerSql(schema, unit, dts):
    """the base query with `value_*` columns in the unit; dts {supply: ΔT [K]}: the kW factor per pair"""
    if unit == 'kW':
        cases = ' '.join('WHEN {} THEN {!r}'.format(int(s), float(dt) * CP / 1000.0) for s, dt in sorted(dts.items()))
        factor = '(CASE p.supply {} ELSE NULL END)'.format(cases) if cases else 'NULL'
    else:
        factor = '1.0'
    return ('SELECT p.*, p.margin * {f} AS value_margin, p.cap_fixed * {f} AS value_cap_fixed, '
            'p.cap_raise * {f} AS value_cap_raise FROM ({b}) p').format(f=factor, b=baseSql(schema))


def _uri(config, credentials, sql, srid):
    uri = QgsDataSourceUri()
    uri.setConnection(config['host'], config['port'], config['projectName'], *credentials)
    uri.setDataSource('', '({})'.format(sql), 'geom', '', 'id')
    uri.setWkbType(Qgis.WkbType.LineStringZ)
    if srid:
        uri.setSrid(str(srid))
    return uri.uri(False)


def resultGroup():
    for group in QgsProject.instance().layerTreeRoot().findGroups(True):
        if group.customProperty(RESULT_PROPERTY):
            return group
    return None


def resultLayers():
    return {layer.customProperty(RESULT_PROPERTY): layer for layer in QgsProject.instance().mapLayers().values()
            if layer.customProperty(RESULT_PROPERTY)}


def removePipePotentialLayers():
    project = QgsProject.instance()
    for layer in resultLayers().values():
        project.removeMapLayer(layer.id())
    group = resultGroup()
    if group is not None:
        group.parent().removeChildNode(group)


def graduatedRenderer(layer, field):
    """five quantile classes from red (little or negative potential) to green"""
    symbol = QgsSymbol.defaultSymbol(Qgis.GeometryType.Line)
    symbol.setWidth(1.2)
    renderer = QgsGraduatedSymbolRenderer(field)
    renderer.setSourceSymbol(symbol)
    renderer.setClassificationMethod(QgsClassificationQuantile())
    renderer.updateClasses(layer, 5)
    renderer.updateColorRamp(QgsGradientColorRamp(QColor('#d7191c'), QColor('#1a9641')))
    return renderer


def bindingRenderer():
    categories = []
    for criterion, color in CRITERION_COLORS.items():
        symbol = QgsSymbol.defaultSymbol(Qgis.GeometryType.Line)
        symbol.setColor(QColor(color))
        symbol.setWidth(1.2)
        categories.append(QgsRendererCategory(criterion, symbol, criterionLabel(criterion)))
    return QgsCategorizedSymbolRenderer('binding', categories)


def _srid(cur, schema):
    cur.execute("SELECT Find_SRID(%s, 'lines', 'geom') AS srid;", (schema,))
    return cur.fetchone()['srid']


def loadPipePotentialLayers(config, cur, unit, dts, out_of_date=False):
    """(re)loads the group; {kind: layer}, None without results"""
    removePipePotentialLayers()
    schema = config['versionName']
    cur.execute('SELECT count(*) AS n FROM "{}".pipe_potential;'.format(_schema(schema)))  # nosec B608
    if not cur.fetchone()['n']:
        return None
    credentials = _credentials(config)
    uri = _uri(config, credentials, layerSql(schema, unit, dts), _srid(cur, schema))
    group = QgsProject.instance().layerTreeRoot().insertGroup(0, groupName(out_of_date))
    group.setCustomProperty(RESULT_PROPERTY, True)
    layers = {}
    for kind in KINDS:
        layer = QgsVectorLayer(uri, layerName(kind, unit), 'postgres')
        if not layer.isValid():
            continue
        layer.setCustomProperty(RESULT_PROPERTY, kind)
        layer.setReadOnly(True)
        if kind == UTILISATION:
            layer.setRenderer(utilisationRenderer('utilisation'))
        elif kind == BINDING:
            layer.setRenderer(bindingRenderer())
        else:
            layer.setRenderer(graduatedRenderer(layer, 'value_{}'.format(kind)))
        QgsProject.instance().addMapLayer(layer, False)
        node = group.addLayer(layer)
        # only the main capacity is shown at first: five layers on top of each other hide each other
        node.setItemVisibilityChecked(kind == CAP_FIXED)
        layers[kind] = layer
    return layers
