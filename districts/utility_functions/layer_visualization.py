import math
import os
from qgis.core import (
    QgsAction, QgsApplication, QgsAttributeEditorAction, QgsAuthMethodConfig, QgsFeatureRequest, QgsPalLayerSettings, QgsProperty,
    QgsSimpleMarkerSymbolLayer, QgsStyle, QgsSymbolLayer, QgsVectorLayerSimpleLabeling,
)
from .compat import MessageCritical, MessageWarning
from .db import getNetworks, getPlantIds, getTemplatesInfo
from .files import loadProjectConfig
from .dynamic_sizing_results import removeSizingLayers
from .economic_data import trenchSurfaces
from .height_check import removeHeightCheckLayers
from .zeta import removeZetaLayers
from .reports import setupCustomerDataSheet
from .show_on_map import removeResultVisLayers
from .translations import tr, tr_msg
from .utility import strToDict
from qgis.core import  Qgis, QgsMessageLog, QgsDefaultValue, QgsCredentials, QgsDataSourceUri, QgsFieldConstraints, QgsExpression, QgsOptionalExpression,QgsAttributeEditorField,QgsAttributeEditorContainer, QgsEditFormConfig, QgsProject, QgsSvgMarkerSymbolLayer, QgsEditorWidgetSetup, QgsVectorLayer, QgsSymbol, QgsRendererCategory, QgsCategorizedSymbolRenderer
from qgis.utils import iface
from qgis.PyQt.QtGui import QColor
from itertools import cycle

import traceback

# the value of a ValueMap entry that stands for NULL (QgsValueMapFieldFormatter.NULL_VALUE)
NULL_VALUE_MAP = '{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}'
from .debug_log import dprint, debug_enabled



def setupCustomerLoadValue(config,plugin_dir,projectConfig):    
    feature_layer=QgsProject.instance().mapLayersByName(tr('@default','customers'))[0] 
    dprint(feature_layer)
    
    action_text="""from districts.ida_ph import *
ShowLoadAttributeDialog([%id%])"""

    helpAction = QgsAction(Qgis.AttributeActionType.GenericPython, tr('@default','set_load_attribute'), action_text, None, capture=False, shortTitle=tr('@default','set_load_attribute'), actionScopes={'Feature'})
    feature_layer.actions().addAction(helpAction)

    form_config = feature_layer.editFormConfig()

    rootContainer = form_config.invisibleRootContainer()
    dprint(rootContainer)
    editorAction = QgsAttributeEditorAction(helpAction, rootContainer)
    rootContainer.addChildElement(editorAction)

    feature_layer.setEditFormConfig(form_config)
    
def setupCustomerGFAValue(config,plugin_dir,projectConfig):    
    feature_layer=QgsProject.instance().mapLayersByName(tr('@default','customers'))[0] 
    dprint(feature_layer)
    
    action_text="""from districts.ida_ph import *
ShowGFAAttributeDialog([%id%])"""

    helpAction = QgsAction(Qgis.AttributeActionType.GenericPython, tr('@default','set_gfa_attribute'), action_text, None, capture=False, shortTitle=tr('@default','set_gfa_attribute'), actionScopes={'Feature'})
    feature_layer.actions().addAction(helpAction)

    form_config = feature_layer.editFormConfig()

    rootContainer = form_config.invisibleRootContainer()
    dprint(rootContainer)
    editorAction = QgsAttributeEditorAction(helpAction, rootContainer)
    rootContainer.addChildElement(editorAction)

    feature_layer.setEditFormConfig(form_config)
    
def setupFeatureLayerDialog(layer_name,cur,config,plugin_dir):
    removeLayer(layer_name)
    loadFeatureLayer(config['versionName'],config,plugin_dir,layer_name,cur)
    setupVersionForm(cur,plugin_dir,config)
    versionLayersAliasNames()
    setupCustomerDataSheet(config,plugin_dir,loadProjectConfig(config))
    setupCustomerLoadValue(config,plugin_dir,loadProjectConfig(config))
    setupCustomerGFAValue(config,plugin_dir,loadProjectConfig(config))
    if layer_name=='lines':
        valueRelationPipeBundleType()
        setupPipeDiameterStyleAction()
    if layer_name in ['lines','customers','energy_plants']:
        setupHeightCheckActions([layer_name])
    if layer_name in ['lines','junctions']:
        setupZetaActions([layer_name])
        
def loadLayersConfig(config,plugin_dir,project_name):
    layers_config=''
    if project_name:
        config_f="{}{}\\layersConfig.txt".format(config['pathProjects'],project_name)
        dprint(config_f)
        if os.path.exists(config_f):
            dprint(config_f)
            with open(config_f, "r") as myfile:   
                for line in myfile:        
                    layers_config+=line
        else:
            file_template=plugin_dir+"\\config\\layersConfig_template.txt"
            if os.path.exists(file_template):
                dprint(file_template)
                with open(file_template, "r") as myfile:   
                    for line in myfile:        
                        layers_config+=line
        layers_config=strToDict(layers_config)
    else:
        dprint('No project name')
        pass
    dprint(layers_config)    
    return layers_config
    
def writeLayersConfig(config,project_name,layersConfig):
    config_path=config_f="{}{}".format(config['pathProjects'],project_name)
    config_f=config_path+"\\layersConfig.txt"
    if os.path.exists(config_path):
        with open(config_f, "w") as myfile:   
            myfile.write(str(layersConfig))
           
def zoomToLayer(layer_name):
    # Get the active QGIS map canvas
    canvas = iface.mapCanvas()

    # Get the layer you want to zoom to (replace with your layer name)
    layer = QgsProject.instance().mapLayersByName(tr('@default',layer_name))
    if layer:
        # Get the extent of the layer
        layer_extent = layer[0].extent()

        # Set the canvas to zoom to the layer's extent
        canvas.setExtent(layer_extent)

        # Refresh the canvas to apply the change
        canvas.refresh()

def setEditorWidgetListType(list_type_dict):
    """{layer: [col_names]}"""
    config = {'EmptyIsEmptyArray': True, 'EmptyIsNull': False}
    editor_setup = QgsEditorWidgetSetup("List", config)

    for layer_name in list_type_dict:
        dprint(layer_name)
        layer=QgsProject.instance().mapLayersByName(tr('@default',layer_name))[0]
        for col in list_type_dict[layer_name]:
            field_index = layer.fields().indexOf(col)
            dprint(field_index)

            # Apply the widget setup to the field
            layer.setEditorWidgetSetup(field_index, editor_setup)

def setFieldConstraints(constraints_dict):
    """{layer: {col_names : constraint}}"""
    for layer_name in constraints_dict:
        dprint(layer_name)
        layer=QgsProject.instance().mapLayersByName(tr('@default',layer_name))
        if layer:
            layer=layer[0]
            for col in constraints_dict[layer_name]:
                field_index = layer.fields().indexOf(col)
                dprint(field_index)
                layer.setFieldConstraint(field_index, QgsFieldConstraints.ConstraintExpression)
                layer.setConstraintExpression(field_index, constraints_dict[layer_name][col])
                
def setFieldDefaultValues(getDefaultValueDict):
    """{layer: {col_names : constraint}}"""
    for layer_name in getDefaultValueDict:
        dprint(layer_name)
        layer=QgsProject.instance().mapLayersByName(tr('@default',layer_name))
        if layer:
            layer=layer[0]
            for col in getDefaultValueDict[layer_name]:
                field_index = layer.fields().indexOf(col)
                dprint(field_index)
                default_val = QgsDefaultValue(getDefaultValueDict[layer_name][col], False)

                layer.setDefaultValueDefinition(field_index, default_val)

            
def getDHCLayerNames():
    return ["lines","junctions","energy_plants","customers","boreholes"]
    
def updateTableSrid(versions,cur,srid):
    """Updates the srid of geometry tables in each version"""
    sql="""SELECT UpdateGeometrySRID('%schema%', '%table%', 'geom', {});""".format(srid) # nosec B608
    for version in versions:
        sql_version=sql.replace("%schema%",version)
        #version tables
        for table in ['lines','junctions','customers','energy_plants','buildings','streets','submodels','boreholes']:
            if debug_enabled(): dprint(sql_version.replace("%table%",table))
            try:
                cur.execute(sql_version.replace("%table%",table))
            except Exception:
                QgsMessageLog.logMessage(
                    traceback.format_exc(),
                    "Districts",
                    MessageCritical
                )
            
    sql_temp=sql.replace("%schema%","temp")        
    #temp tables 
    dprint(sql_temp)
    for table in ['lines','lines_cooling','lines_heating','junctions','customers','streets_help']:
        if debug_enabled(): dprint(sql_temp.replace("%table%",table))
        try:
            cur.execute(sql_temp.replace("%table%",table))
        except Exception:
            QgsMessageLog.logMessage(
                traceback.format_exc(),
                "Districts",
                MessageCritical
            )
            
def mapValueLinesNetwork(cur,config):
    layer=QgsProject.instance().mapLayersByName(tr('@default','lines'))[0]
    field_index = layer.fields().indexOf('network')
    networks=getNetworks(cur,config)
    val_map = {tr('@default','network')+': '+str(i) : i for i in networks}
    config_map = {'map': val_map}
    layer.setEditorWidgetSetup(field_index, QgsEditorWidgetSetup('ValueMap', config_map))

def getFeatureTypes(cur,feature):
    sql="""SELECT id, type FROM {}_types ORDER BY id;""".format(feature) # nosec B608
    cur.execute(sql)
    return cur.fetchall()
    
def mapValueFeatureType(layer,feature,cur,config):
    field_index = layer.fields().indexOf('type')
    types=getFeatureTypes(cur,feature)
    val_map = { "\u200B" * i + tr('@default',type['type']) : type['id'] for i,type in enumerate(types)}
    config_map = {'map': val_map}
    layer.setEditorWidgetSetup(field_index, QgsEditorWidgetSetup('ValueMap', config_map))
        
    default_val = QgsDefaultValue("0", False)
    layer.setDefaultValueDefinition(field_index, default_val)
  
def mapValueFeatureTemplate(layer,layer_name,cur,config):
    field_index = layer.fields().indexOf('template')
    templates=getTemplatesInfo(layer_name,cur)

    val_map = { "\u200B" * i + tr('@default',template['template_name']) : template['template'] for i,template in enumerate(templates)}
    config_map = {'map': val_map}
    layer.setEditorWidgetSetup(field_index, QgsEditorWidgetSetup('ValueMap', config_map))

    default_val = QgsDefaultValue("0", False)
    layer.setDefaultValueDefinition(field_index, default_val)
 
def valueRelationPipeBundleType():
    """value relation pipe bundle types in lines"""
    config = {'AllowMulti': False,
              'AllowNull': True,
              'FilterExpression': '',
              'Key': 'id',
              'Layer': QgsProject.instance().mapLayersByName('pipe_bundle_types')[0].id(),
              'NofColumns': 1,
              'OrderByValue': False,
              'UseCompleter': False,
              'Value': 'description',
              # AKTIVIERE DIE ÜBERSETZUNG DER WERTE:
              'UseComplexExpression': True, 
              'DisplayExpression': 'tr("description")' # Hier passiert die Linguist-Übersetzung
    }
    widget_setup = QgsEditorWidgetSetup('ValueRelation',config)
    fields = QgsProject.instance().mapLayersByName(tr('@default','lines'))[0].fields()
    field_idx = fields.indexOf('pipe_bundle_type_id')
    QgsProject.instance().mapLayersByName(tr('@default','lines'))[0].setEditorWidgetSetup(field_idx, widget_setup)

def setupPipeDiameterStyleAction():
    """action in lines (layer and form) to style the lines by the inner pipe diameter"""
    layer = QgsProject.instance().mapLayersByName(tr('@default', 'lines'))[0]
    action_text = """from districts.ida_ph import *
ShowPipeDiameterStyleDialog()"""
    styleAction = QgsAction(Qgis.AttributeActionType.GenericPython, tr('@default', 'style_pipe_diameter'), action_text, None, capture=False,
                            shortTitle=tr('@default', 'style_pipe_diameter'), actionScopes={'Feature', 'Layer'})
    layer.actions().addAction(styleAction)

    form_config = layer.editFormConfig()
    rootContainer = form_config.invisibleRootContainer()
    rootContainer.addChildElement(QgsAttributeEditorAction(styleAction, rootContainer))
    layer.setEditFormConfig(form_config)

def setupHeightCheckActions(layer_names=('lines', 'customers', 'energy_plants')):
    """action in the layers (layer and form) to visualize the heights (z values) or check their consistency"""
    addLayerAction(layer_names, 'height_check', """from districts.ida_ph import *
ShowHeightCheckDialog()""")

def setupZetaActions(layer_names=('lines', 'junctions')):
    """action in the layers (layer and form) to visualize the zeta values used in the network model"""
    addLayerAction(layer_names, 'zeta_values', """from districts.ida_ph import *
ShowZetaDialog()""")

def addLayerAction(layer_names, name_key, action_text):
    """python action (layer and feature scope, also in the form) in the loaded layers, only once per layer"""
    name = tr('@default', name_key)
    for layer_name in layer_names:
        layers = QgsProject.instance().mapLayersByName(tr('@default', layer_name))
        if not layers:
            continue
        layer = layers[0]
        # only once per layer (the layer setup may run again for a loaded layer)
        if any(a.name() == name for a in layer.actions().actions()):
            continue
        action = QgsAction(Qgis.AttributeActionType.GenericPython, name, action_text, None, capture=False,
                           shortTitle=name, actionScopes={'Feature', 'Layer'})
        layer.actions().addAction(action)

        form_config = layer.editFormConfig()
        rootContainer = form_config.invisibleRootContainer()
        rootContainer.addChildElement(QgsAttributeEditorAction(action, rootContainer))
        layer.setEditFormConfig(form_config)

def turboColor(t):
    """Turbo colormap (polynomial approximation), t in [0, 1]"""
    r = 0.13572138 + t * (4.61539260 + t * (-42.66032258 + t * (132.13108234 + t * (-152.94239396 + t * 59.28637943))))
    g = 0.09140261 + t * (2.19418839 + t * (4.84296658 + t * (-14.18503333 + t * (4.27729857 + t * 2.82956604))))
    b = 0.10667330 + t * (12.64194608 + t * (-60.58204836 + t * (110.36276771 + t * (-89.90310912 + t * 27.34824973))))
    return QColor.fromRgbF(*(min(max(c, 0.0), 1.0) for c in (r, g, b)))

def roundLikeExpression(x):
    """round(x) of the QGIS expressions (half away from zero, python rounds half to even)"""
    return int(math.copysign(math.floor(abs(x) + 0.5), x))

def diameterColors(diameters, ramp_name='Turbo', invert=False):
    """{d: QColor} of the distinct diameters, continuous on the ramp from the smallest to the largest (any unit)."""
    diameters = sorted(set(diameters))
    if not diameters:
        return {}
    ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)
    d_min, d_max = diameters[0], diameters[-1]
    colors = {}
    for d in diameters:
        t = (d - d_min) / (d_max - d_min) if d_max > d_min else 0.5
        t = 1.0 - t if invert else t
        colors[d] = ramp.color(t) if ramp else turboColor(t)
    return colors

def diameterLabel(d_mm):
    return 'd_i = {:g} mm'.format(round(d_mm, 1))

def stylePipeDiameter(cur, sequence=1, only_used=True, show_labels=False, ramp_name='Turbo', invert_ramp=False, width=0.75, compare_version=None,
                      version=None):
    """Categorizes the lines by the inner diameter of the pipe with the given sequence in the pipe bundle.
    The colors follow the color ramp continuously between the smallest and the largest diameter.
    With compare_version (the parent version of version, the loaded one) the lines are categorized by the difference
    of the inner diameter to their partner line in that version, matched by geometry (version_comparison; ids change
    when the topology is rebuilt): + larger, - smaller than in compare_version; the color ramp is centered at 0."""
    layer = QgsProject.instance().mapLayersByName(tr('@default', 'lines'))[0]

    cur.execute("""SELECT bp.pipe_bundle_type_id, p.innerpipediameter::float8 AS d FROM public.bundle_pipes bp
    JOIN public.pipes p ON p.id = bp.pipe_id WHERE bp.sequence = %s AND p.innerpipediameter IS NOT NULL;""", (int(sequence),))
    d_by_bundle = {int(row['pipe_bundle_type_id']): float(row['d']) for row in cur.fetchall()}

    if only_used:
        used = {int(v) for v in layer.uniqueValues(layer.fields().indexOf('pipe_bundle_type_id')) if v is not None and str(v) != 'NULL'}
        d_by_bundle = {b: d for b, d in d_by_bundle.items() if b in used}
    if not d_by_bundle:
        return False
    diameters = sorted(set(d_by_bundle.values()))

    ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)

    def rampColor(t):
        if invert_ramp:
            t = 1.0 - t
        return ramp.color(t) if ramp else turboColor(t)

    # pipe_bundle_type_id -> inner diameter
    expr = "map_get(map({}), to_string(\"pipe_bundle_type_id\"))".format(
        ', '.join("'{}', {!r}".format(b, d) for b, d in d_by_bundle.items()))

    if compare_version:
        return stylePipeDiameterDifference(cur, layer, compare_version, sequence, d_by_bundle, expr, rampColor, show_labels, width, version)

    categories = []
    for d, color in diameterColors(diameters, ramp_name, invert_ramp).items():
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        symbol.setWidth(width)
        symbol.setColor(color)
        categories.append(QgsRendererCategory(d, symbol, diameterLabel(d * 1000)))

    # lines without pipe bundle or without pipe in this sequence
    symbol = QgsSymbol.defaultSymbol(layer.geometryType())
    symbol.setWidth(width)
    symbol.setColor(QColor('#bdbdbd'))
    categories.append(QgsRendererCategory('', symbol, '{} ({} {})'.format(tr('@default', 'no_pipe'), tr('@default', 'sequence'), sequence)))

    layer.setRenderer(QgsCategorizedSymbolRenderer(expr, categories))

    if show_labels:
        pal = QgsPalLayerSettings()
        pal.isExpression = True
        pal.fieldName = "format_number(({}) * 1000, 1)".format(expr)
        pal.placement = Qgis.LabelPlacement.Line
        layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(show_labels)

    layer.triggerRepaint()
    iface.layerTreeView().refreshLayerSymbology(layer.id())
    return True

def stylePipeDiameterDifference(cur, layer, compare_version, sequence, d_by_bundle, d_expr, rampColor, show_labels=False, width=0.75, version=None):
    """Categorizes the lines by the difference of the inner diameter (pipe with the given sequence) to their partner
    line in compare_version (longest overlap within the tolerance of version_comparison). d_by_bundle / d_expr: inner
    diameter [m] of the pipe bundles of the layer. Categories: difference in 0.1 mm (integer), 'no_pipe' (line without
    pipe in this sequence) and 'no_parent' (no partner in compare_version or without pipe there). Changed lines are
    drawn wider."""
    from .version_comparison import parentDiameterSql
    if version is None:
        version = QgsDataSourceUri(layer.source()).schema()
    cur.execute(parentDiameterSql(version, compare_version), (int(sequence),))
    d_parent = {int(row['id']): float(row['d']) for row in cur.fetchall()}

    # differences of the lines of the layer, calculated like in the expression of the renderer
    request = QgsFeatureRequest().setSubsetOfAttributes(['id', 'pipe_bundle_type_id'], layer.fields())
    differences = set()
    for f in layer.getFeatures(request):
        try:
            d, d_p = d_by_bundle.get(int(f['pipe_bundle_type_id'])), d_parent.get(int(f['id']))
        except (TypeError, ValueError):  # NULL
            continue
        if d is not None and d_p is not None:
            differences.add(roundLikeExpression((d - d_p) * 10000))

    parent_expr = "map_get(map({}), to_string(\"id\"))".format(
        ', '.join("'{}', {!r}".format(i, d) for i, d in d_parent.items())) if d_parent else 'NULL'
    diff_expr = "(@d - @d_parent) * 10000"
    variables = "with_variable('d', {}, with_variable('d_parent', {}, {{}}))".format(d_expr, parent_expr)
    expr = variables.format("CASE WHEN @d IS NULL THEN 'no_pipe' WHEN @d_parent IS NULL THEN 'no_parent' ELSE round({}) END".format(diff_expr))

    def category(value, color, label, w=width):
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        symbol.setWidth(w)
        symbol.setColor(color)
        return QgsRendererCategory(value, symbol, label)

    max_abs = max((abs(diff) for diff in differences), default=0)
    categories = []
    for diff in sorted(differences):
        if diff == 0:
            categories.append(category(0, QColor('#808080'), 'Δd_i = ±0 mm'))
        else:
            categories.append(category(diff, rampColor(0.5 + 0.5 * diff / max_abs), 'Δd_i = {:+g} mm'.format(diff / 10), width * 1.6))
    categories.append(category('no_parent', QColor('#000000'), '{} ({})'.format(tr('@default', 'no_pipe_in_parent_version'), compare_version)))
    categories.append(category('no_pipe', QColor('#bdbdbd'), '{} ({} {})'.format(tr('@default', 'no_pipe'), tr('@default', 'sequence'), sequence)))

    layer.setRenderer(QgsCategorizedSymbolRenderer(expr, categories))

    if show_labels:
        # only the changed lines, with sign
        pal = QgsPalLayerSettings()
        pal.isExpression = True
        pal.fieldName = variables.format("CASE WHEN round({d}) <> 0 THEN if(@d > @d_parent, '+', '') || format_number(round({d}) / 10.0, 1) END".format(d=diff_expr))
        pal.placement = Qgis.LabelPlacement.Line
        layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(show_labels)

    layer.triggerRepaint()
    iface.layerTreeView().refreshLayerSymbology(layer.id())
    return True

def extract_group_fields(layer, layersConfig, vlayerName):
    """
    Returns:
        {original_group_name: [field1, field2, ...]}
    """

    config = layer.editFormConfig()
    root = config.invisibleRootContainer()

    # translated tab name -> original tab name
    if vlayerName in layersConfig:
        tab_name_map = {
            tr('@default', tab): tab
            for tab in layersConfig[vlayerName]
        }
    else:
        tab_name_map = {}

    # keep the configured groups without fields (they have no tab in the form)
    result = {group: [] for group in layersConfig.get(vlayerName, {})}

    def walk(container, current_group="general"):

        if current_group not in result:
            result[current_group] = []

        for child in container.children():

            cls = child.__class__.__name__

            if cls == "QgsAttributeEditorField":
                result[current_group].append(child.name())

            elif cls == "QgsAttributeEditorContainer":

                # child.name() is the translated name
                translated_name = child.name()

                # Convert back to original name
                group_name = tab_name_map.get(
                    translated_name,
                    translated_name
                )

                walk(child, group_name)

    walk(root)

    for k in result:
        result[k] = sorted(set(result[k]))

    return result


def on_form_changed(config,plugin_dir,project_name,layer):
    """Store the form groups of the layer whose edit form config changed"""
    layersConfig=loadLayersConfig(config,plugin_dir,project_name)
    data = extract_group_fields(layer, layersConfig, layer.customProperty("original_layer_name"))
    dprint(data)
    layersConfig[layer.customProperty("original_layer_name")]=data
    dprint(layersConfig)
    writeLayersConfig(config,project_name,layersConfig)


# fields added to the form of projects whose layersConfig.txt was written before the field existed
FORM_FIELDS_ADDED = {'streets': {'physical_data': ['surface']},
                     # ground collector lines (change ground-collector-routes), at the end of the physical data
                     'lines': {'physical_data': ['n_loops', 't_mean_init']}}


def addMissingFormFields(layersConfig):
    """Adds the fields of FORM_FIELDS_ADDED that are in no tab of the layer; returns True if one was added."""
    added = False
    for layer_name, tabs in FORM_FIELDS_ADDED.items():
        if layer_name not in layersConfig:
            continue
        for tab, fields in tabs.items():
            # the ground collector fields were in the general tab of a development version, never released
            for other, names in layersConfig[layer_name].items():
                if other == 'general' and layer_name == 'lines' and tab != 'general':
                    for field in [f for f in names if f in fields]:
                        names.remove(field)
                        added = True
            present = {name for names in layersConfig[layer_name].values() for name in names if not isinstance(name, list)}
            for field in fields:
                if field not in present:
                    layersConfig[layer_name].setdefault(tab, []).append(field)
                    added = True
    return added


def mapValueStreetSurface(cur):
    """Dropdown of streets.surface: the surfaces of the trench costs, plus those already set on a street."""
    layers = QgsProject.instance().mapLayersByName(tr('@default', 'streets'))
    if not layers:
        return
    layer = layers[0]
    field_index = layer.fields().indexOf('surface')
    if field_index < 0:
        return
    used = [str(v) for v in layer.uniqueValues(field_index) if v is not None and str(v) not in ('', 'NULL')]
    val_map = [{tr_msg('(none: default surface of the scenario)'): NULL_VALUE_MAP}]
    val_map += [{tr_msg(surface): surface} for surface in trenchSurfaces(cur, used)]
    layer.setEditorWidgetSetup(field_index, QgsEditorWidgetSetup('ValueMap', {'map': val_map}))


def setupVersionForm(cur,plugin_dir,config):  
    """ setup form for version layers"""
    layersConfig=loadLayersConfig(config,plugin_dir,config['projectName'])
    if layersConfig and addMissingFormFields(layersConfig):
        writeLayersConfig(config,config['projectName'],layersConfig)
    dprint(layersConfig)
    for vlayerName in layersConfig:
        vlayer=QgsProject.instance().mapLayersByName(tr('@default',vlayerName))
        if vlayer:
            vlayer=vlayer[0] 
            fields=vlayer.fields()
            fc = vlayer.editFormConfig()
            fc.clearTabs()
            fc.setLayout(QgsEditFormConfig.TabLayout)

            for tab, attrNamesTab in layersConfig[vlayerName].items():
                c = QgsAttributeEditorContainer(tr('@default',tab), fc.invisibleRootContainer())
                # Instead of setIsGroupBox, we directly use the container for tabs
               
                for attrName in attrNamesTab:
                    if isinstance(attrName, list):
                        c1 = QgsAttributeEditorContainer("Modelparameter", c)  # Set parent as 'c'
                        # Adding child elements as part of a new container
                        for param_name in attrName:
                            field_idx = fields.indexOf(param_name)
                            c1.addChildElement(QgsAttributeEditorField(param_name, field_idx, c1))
                        c.addChildElement(c1)  # Add the container to the tab
                    else:
                        field_idx = fields.indexOf(attrName)
                        c.addChildElement(QgsAttributeEditorField(attrName, field_idx, c))
                fc.addTab(c)  # Add the tab to the form configuration
            
            vlayer.setEditFormConfig(fc)
    mapValueStreetSurface(cur)

def versionLayersAliasNames():
    """ alias names for version layers"""
    for vlayerName in ['lines','customers','energy_plants','junctions','buildings','streets']:
        layers=QgsProject.instance().mapLayersByName(tr('@default',vlayerName))
        if not layers:
            # e.g. an invalid PostgreSQL layer is not added to the project
            QgsMessageLog.logMessage("Layer '{}' is not loaded".format(tr('@default',vlayerName)), "Districts", MessageWarning)
            continue
        vlayer=layers[0]
        fields=vlayer.fields()
        for field in fields:
            field_idx = fields.indexOf(field.name())
            vlayer.setFieldAlias(field_idx,tr('@default',field.name()))                      
       
def removeLayer(layer_name):
    if QgsProject.instance().mapLayersByName(tr('@default',layer_name)):
        layer=QgsProject.instance().mapLayersByName(tr('@default',layer_name))[0]
        QgsProject.instance().removeMapLayer(layer)

def color_for_index(index, total_count):
    if total_count <= 0:
        total_count = 1
        
    # Perfectly space the hues across the 360-degree wheel
    hue = int((index * 360) / total_count) % 360
    
    # Maximize saturation and contrast
    saturation = 220
    value_brightness = 230

    return QColor.fromHsv(hue, saturation, value_brightness)
    
def loadBoreholesLayer(version,uri,config,plugin_dir,cur,username):
    vlayerName=(tr('@default','boreholes'))
    uri.setDataSource(version, 'boreholes', "geom")
    vlayer = QgsVectorLayer(uri.uri(False), vlayerName, "postgres")
    vlayer.setCustomProperty("original_layer_name", 'boreholes')
    QgsProject.instance().addMapLayer(vlayer)  
    # 1. Setup ValueRelation Widget
    target_layer = QgsProject.instance().mapLayersByName(tr('@default', 'energy_plants'))[0] # Added [0] index safely
    layer_config = {
        'AllowMulti': False,
        'AllowNull': True,
        'FilterExpression': '',
        'Key': 'id',
        'Layer': target_layer.id(),
        'NofColumns': 1,
        'OrderByValue': False,
        'UseCompleter': False,
        'Value': 'id'
    }
    widget_setup = QgsEditorWidgetSetup('ValueRelation', layer_config)
    
    # Target index directly from the layer structure
    plant_idx = int(vlayer.fields().indexOf('plant_id'))
    if plant_idx != -1:
        vlayer.setEditorWidgetSetup(plant_idx, widget_setup) 
    
    # 2. Setup CheckBox Widget (Fixed Reference)
    mir_idx = int(vlayer.fields().indexOf('mir'))
    if mir_idx != -1:
        cb_setup = QgsEditorWidgetSetup("CheckBox", {
            "CheckedState": "1",
            "UncheckedState": "0",
            "UsesThreeState": False
        })
        vlayer.setEditorWidgetSetup(mir_idx, cb_setup)

    # 3. Categorization & Symbology
    if config['versionName']:
        categories_list = sorted(getPlantIds(cur, config))  # Sort to keep colors deterministic
        total_plants = len(categories_list)
        field_name = "plant_id"
        categories = []

        # Use enumerate to get a unique, sequential index for every ID
        for index, value in enumerate(categories_list):
            symbol = QgsSymbol.defaultSymbol(vlayer.geometryType())
            
            # Get a guaranteed distinct color based on position
            color = color_for_index(index, total_plants)
            symbol.setColor(color)

            # Control base marker size based on "mir"
            base_layer = symbol.symbolLayer(0)
            base_layer.setDataDefinedProperty(
                QgsSymbolLayer.PropertySize,
                QgsProperty.fromExpression('CASE WHEN "mir" THEN 0 ELSE 2 END')
            )
            
            # Add star marker layer for "mir" elements
            star = QgsSimpleMarkerSymbolLayer.create({
                "name": "star",
                "color": color.name(),
                "size": "0"
            })
            star.setDataDefinedProperty(
                QgsSymbolLayer.PropertySize,
                QgsProperty.fromExpression('CASE WHEN "mir" THEN 4 ELSE 0 END')
            )
            symbol.appendSymbolLayer(star)

            categories.append(
                QgsRendererCategory(str(value), symbol, str(value))
            )

        renderer = QgsCategorizedSymbolRenderer(field_name, categories)
        vlayer.setRenderer(renderer)
        vlayer.editFormConfigChanged.connect(lambda layer=vlayer: on_form_changed(config,plugin_dir,config['projectName'],layer))

    vlayer.triggerRepaint()
    
def removeLayers():
    layers = QgsProject.instance().mapLayers().values()
    for layer in layers:
        if layer.name() in ['pipe_bundle_types','submodels',tr('@default','energy_plants'),tr('@default','customers'),'customer_templates','energy_plant_templates',
            'junction_types','junction_templates',tr('@default','junctions'),
            tr('@default','streets'), tr('@default','buildings'),'network','cosim',
            tr('@default','lines'),'line_types',tr('@default','boreholes'),'borehole_fields',
            'pipematerial','lines_results_supply_temperature','customer_results_load']:
            QgsProject.instance().removeMapLayer(layer)
    # 'show data on map' result layers (their temp.result_vis_* tables are dropped when the project/version is loaded)
    removeResultVisLayers()
    # height check layers (memory layers, snapshot of the old version)
    removeHeightCheckLayers()
    # zeta layers (memory layers, snapshot of the old version)
    removeZetaLayers()
    # iterations of the dynamic pipe sizing (memory layers of the old version)
    removeSizingLayers()
    # imported here: cost_optimization_layers pulls in the hydraulic balancing
    from .cost_optimization_layers import layerInsertionAtTop, removeCostLayers
    removeCostLayers()
    # statics model and results read the schema of the old version
    from .statics_layers import removeStaticsLayers
    from .statics_result_layers import removeStaticsResultLayers
    removeStaticsLayers()
    removeStaticsResultLayers()
    # the pipe potential reads the schema of the old version too
    from .pipe_potential_layers import removePipePotentialLayers
    removePipePotentialLayers()
    # the layers loaded next go to the top, not next to a layer the user had selected in a group
    layerInsertionAtTop()
    iface.mapCanvas().refresh()

        
def removeTempLayers():
    layers = QgsProject.instance().mapLayers().values()
    for layer in layers:
        if layer.name() in [tr('@default','customers')+' temp.',tr('@default','lines')+' temp.',tr('@default','lines')+' heating temp.',tr('@default','lines')+' cooling temp.',tr('@default','junctions')+' temp.',tr('@default','energy_plants')+' temp.']:
            QgsProject.instance().removeMapLayer(layer)

def showTempTables(uri,config,plugin_dir,signals,cur):
    """Show temp tables (lines,customers,junctions,energy_plants)"""
    dprint('show temp tables')
    removeTempLayers()
    layerTreeRoot = QgsProject.instance().layerTreeRoot()  
    for layer in ['lines','junctions','customers','energy_plants']:
        if QgsProject.instance().mapLayersByName(tr('@default',layer)):
            vlayer= QgsProject.instance().mapLayersByName(tr('@default',layer))[0]
            layerTreeRoot.findLayer(vlayer).setItemVisibilityChecked(False)
        else:
            signals.error.emit(tr_msg("No project tables loaded"))
            dprint("No project tables loaded")
            return False
    try:
        auth_cfg = QgsAuthMethodConfig()
        QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)

        loadProjectLayers('temp',uri,config,plugin_dir,cur,auth_cfg.config("username"))  
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )

def setLayersHidden(tableNames):
    for tableName in tableNames:
        layer=QgsProject.instance().mapLayersByName(tr('@default',tableName))
        if layer:
            layer=layer[0]
            ltv = iface.layerTreeView()
            node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
            # the view shows a proxy of the layer tree model (QGIS >= 3.18): an index of the source model hides
            # the wrong rows, inside a group even top-level rows (an empty layer panel)
            index = ltv.node2index(node) if hasattr(ltv, 'node2index') else ltv.layerTreeModel().node2index(node)
            if index.isValid():
                ltv.setRowHidden(index.row(), index.parent(), True)
        
def loadTopologyLayers(version,uri,config,username):
    #load tables without geometry and hide them in layers panel
    tableNames=['pipe_bundle_types','customer_templates','energy_plant_templates',
        'junction_types',
        'line_types']
    for tableName in tableNames:
        uri.setDataSource("public", tableName, "")
        layer = QgsVectorLayer(uri.uri(False), tableName, "postgres")
        QgsProject.instance().addMapLayer(layer)
    
    setLayersHidden(tableNames) 

        
def getListTypeDict():
    return {'energy_plants':['network'],'customers':['network'],'lines':[]} 
    
def getConstraintExpressionDict(networks_array):
    return {'energy_plants': {'network': f'array_all({networks_array}, "network") AND array_length( "network" ) > 0'},
            'customers': {'network': f'array_all({networks_array}, "network") AND array_length( "network" ) > 0'},
            'lines': {}} 

def getDefaultValueDict(network, energy_plant_template,customer_template,line_type):
    network_array='array({})'.format(network)
    return {'energy_plants': {'network': network_array,'template':energy_plant_template},
            'customers': {'network': network_array,'template':customer_template},
            'lines': {'network': network,'type':line_type}} 
    
class LayerMessages:
    """the messages QGIS logs while a layer is created: the PostgreSQL provider gives the reason of an invalid layer
    only there"""
    def __init__(self):
        self.texts=[]
        log=QgsApplication.messageLog()
        # QGIS 4 emits messageReceivedWithFormat instead of messageReceived(message, tag, level)
        self.signal=getattr(log,'messageReceivedWithFormat',log.messageReceived)

    def received(self,message,tag,*rest):
        self.texts.append('{}: {}'.format(tag,message))

    def __enter__(self):
        self.signal.connect(self.received)
        return self

    def __exit__(self,*exc):
        self.signal.disconnect(self.received)
        return False


def layerProblem(vlayer,messages=()):
    """why a layer is invalid, as far as QGIS tells"""
    texts=[vlayer.error().summary()]
    provider=vlayer.dataProvider()
    if provider is not None:
        texts.append(provider.error().summary())
    return '; '.join(t for t in texts+list(messages) if t) or 'no reason given by QGIS'

def loadProjectLayers(version,uri,config,plugin_dir,cur,username):
    dprint('load project layers')
    if version:
        for vlayerName in ['energy_plants','customers','lines','junctions']:  
            dprint(vlayerName)
            categories=featureLayerGroups(vlayerName,cur,config)
            dprint(categories)
            ids=featureLayerGroupIds(vlayerName,cur,config)
            dprint(ids)

            uri.setDataSource(version, vlayerName, "geom")
            with LayerMessages() as messages:
                if version =='temp':
                    vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName)+' temp.', "postgres")
                else:
                    vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName), "postgres")
            vlayer.setCustomProperty("original_layer_name", vlayerName)
            if not vlayer.isValid() and version!='temp':
                # QGIS adds no invalid layer: say why instead of failing later on the missing layer (a temp table may not exist)
                raise RuntimeError('layer {}.{} could not be loaded: {}'.format(version,vlayerName,layerProblem(vlayer,messages.texts)))
            QgsProject.instance().addMapLayer(vlayer)  
            if debug_enabled(): dprint(vlayerName[:-1])

            if vlayerName in ['customers','energy_plants']:     
                mapValueFeatureTemplate(vlayer,vlayerName[:-1],cur,config)
            else:
                mapValueFeatureType(vlayer,vlayerName[:-1],cur,config)


            categorized_renderer = QgsCategorizedSymbolRenderer()            
            cat_colmn_name='template' if vlayerName in ['energy_plants','customers'] else ('network' if vlayerName=='lines' else 'type')
            categorized_renderer.setClassAttribute(cat_colmn_name) 
            colors = [
                "#e31a1c",  # red
                "#1f78b4",  # blue
                "#000000",  # black
                "#33a02c",  # green
                "#ff7f00",  # orange
                "#6a3d9a"   # magenta/purple
            ]
            for category,id,color in zip(categories,ids, cycle(colors)):    
                symbol=QgsSymbol.defaultSymbol(vlayer.geometryType())
                if vlayerName in ['lines']:
                    symbol.setWidth(0.75) 
                    symbol.setColor(QColor(color)) 
                else:
                    if symbol is not None:
                        symbol.setSize(2)
                    svgStyle = {}
                    dir_icon=plugin_dir+'/icons/{}/'.format(vlayerName)
                    svg_fname=dir_icon+ str(categories[category])+'.svg'
                    if os.path.exists(svg_fname):
                        svgStyle['name'] = svg_fname
                    else:
                        svgStyle['name'] = dir_icon+vlayerName+'.svg'
                    svgStyle['outline'] = '#000000'
                    svgStyle['size'] = '8'
                    symbolLayer = QgsSvgMarkerSymbolLayer.create(svgStyle)
                    symbol = QgsSymbol.defaultSymbol(vlayer.geometryType()) 
                    symbol.changeSymbolLayer(0, symbolLayer)
                    
                cat = QgsRendererCategory(id, symbol, category)
                categorized_renderer.addCategory(cat)       
            vlayer.setRenderer(categorized_renderer)
            vlayer.editFormConfigChanged.connect(lambda layer=vlayer: on_form_changed(config,plugin_dir,config['projectName'],layer))
            
        #set map values
        mapValueLinesNetwork(cur,config)
                
        #set field widget type as list
        setEditorWidgetListType(getListTypeDict())
        updateNetworkDependingFields(cur,config)
    
def getDefaults(table,cur,config):
    """get the default values of a table """
    sql="""SELECT column_name, column_default
FROM information_schema.columns
WHERE (table_schema, table_name) = ('{}', '{}')
ORDER BY ordinal_position;""".format(config['versionName'],table) # nosec B608
    dprint(sql)
    cur.execute(sql)
    defaults=cur.fetchall()
    return defaults
    
def updateNetworkDependingFields(cur,config):
    dprint('--updateNetworkDependingFields--')
    networks=getNetworks(cur,config)
    networks_array_constraint='array({})'.format(','.join([i for i in networks]))
    network_default=[i['column_default'] for i in getDefaults('lines',cur,config) if i['column_name']=='network'][0]
    energy_plant_template=[i['column_default'] for i in getDefaults('energy_plants',cur,config) if i['column_name']=='template'][0]
    customer_template=[i['column_default'] for i in getDefaults('customers',cur,config) if i['column_name']=='template'][0]
    line_type=[i['column_default'] for i in getDefaults('lines',cur,config) if i['column_name']=='type'][0]
    try:
        constraint_expression_dict = getConstraintExpressionDict(networks_array_constraint)
        setFieldConstraints(constraint_expression_dict)
        setFieldDefaultValues(getDefaultValueDict(network_default, energy_plant_template,customer_template,line_type))
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
    
def featureLayerGroups(vlayerName,cur,config):
    try:
        colmn='template_name' if vlayerName in ['customers','energy_plants'] else ('id' if vlayerName=='lines' else 'type')
        table='{}_templates'.format(vlayerName[:-1]) if vlayerName in ['customers','energy_plants'] else ('"{}".network'.format(config['versionName']) if vlayerName=='lines' else 'junction_types')
        sql="""SELECT {} FROM {} ORDER BY id;""".format(colmn,table) # nosec B608
        cur.execute(sql)
        if vlayerName in ['customers','energy_plants','junctions']:
            return {tr('@default',i[colmn]):i[colmn] for i in cur.fetchall()}
        else:
            return {tr('@default','network')+': '+str(i[colmn]) : i[colmn] for i in cur.fetchall()}
    except Exception:
        return {}
    
def featureLayerGroupIds(vlayerName,cur,config):
    try:
        colmn='template' if vlayerName in ['customers','energy_plants'] else 'id'
        table='{}_templates'.format(vlayerName[:-1]) if vlayerName in ['customers','energy_plants'] else ('"{}".network'.format(config['versionName']) if vlayerName=='lines' else 'junction_types')
        sql="""SELECT {} FROM {} ORDER BY id;""".format(colmn,table) # nosec B608
        dprint(sql)
        cur.execute(sql)
        return [i[colmn] for i in cur.fetchall()]    
    except Exception:
        return []
        
def loadFeatureLayer(version,config,plugin_dir,vlayerName,cur):
    dprint('load feature layer')
    dprint(vlayerName)
    removeLayer(vlayerName)
    categories=featureLayerGroups(vlayerName,cur,config)
    ids=featureLayerGroupIds(vlayerName,cur,config)
    
    uri = QgsDataSourceUri()
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)

    uri.setConnection(config['host'], config['port'], config['projectName'], None, None)
    connInfo = uri.connectionInfo()
    QgsCredentials.instance().put( connInfo, auth_cfg.config("username"), auth_cfg.config("password"))  
    uri.setDataSource(version, vlayerName, "geom")
 
    if version =='temp':
        vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName)+'_temp', "postgres")
    else:
        vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName), "postgres")
    QgsProject.instance().addMapLayer(vlayer)  

    if vlayerName in ['customers','energy_plants']:     
        mapValueFeatureTemplate(vlayer,vlayerName[:-1],cur,config)
    else:
        mapValueFeatureType(vlayer,vlayerName[:-1],cur,config)
    
    categorized_renderer = QgsCategorizedSymbolRenderer()            
    cat_colmn_name='template' if vlayerName in ['energy_plants','customers'] else 'type'
    categorized_renderer.setClassAttribute(cat_colmn_name) 
    colors = [
        "#e31a1c",  # red
        "#1f78b4",  # blue
        "#000000",  # black
        "#33a02c",  # green
        "#ff7f00",  # orange
        "#6a3d9a"   # magenta/purple
    ]
    for category,id,color in zip(categories,ids,colors):      
        symbol=QgsSymbol.defaultSymbol(vlayer.geometryType())
        if vlayerName in ['lines']:
            symbol.setWidth(0.75) 
            symbol.setColor(QColor(color)) 
        else:
            if symbol is not None:
                symbol.setSize(2)
            svgStyle = {}
            dir_icon=plugin_dir+'/icons/{}/'.format(vlayerName)
            svg_fname=dir_icon+ category+'.svg'
            if os.path.exists(svg_fname):
                svgStyle['name'] = svg_fname
            else:
                svgStyle['name'] = dir_icon+vlayerName+'.svg'
            svgStyle['outline'] = '#000000'
            svgStyle['size'] = '8'
            symbolLayer = QgsSvgMarkerSymbolLayer.create(svgStyle)
            symbol = QgsSymbol.defaultSymbol(vlayer.geometryType()) 
            symbol.changeSymbolLayer(0, symbolLayer)
            
        cat = QgsRendererCategory(id, symbol, category)
        categorized_renderer.addCategory(cat)       
    vlayer.setRenderer(categorized_renderer)
    vlayer.editFormConfigChanged.connect(lambda layer=vlayer: on_form_changed(config,plugin_dir,config['projectName'],layer))
        
    #set map values
    if vlayerName=='lines':
        mapValueLinesNetwork(cur,config)
            
    #set field widget type as list
    setEditorWidgetListType(getListTypeDict())
    updateNetworkDependingFields(cur,config)
        