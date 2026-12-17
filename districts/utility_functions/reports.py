from qgis.core import QgsMessageLog, QgsLayerTreeNode, QgsLayerTreeGroup, QgsLegendStyle, QgsLayoutItemScaleBar, QgsLayoutItemLegend, QgsLayerTree, QgsRectangle, QgsLayoutItemMap, QgsRasterLayer, QgsVectorLayer, QgsAttributeEditorAction, QgsAction, QgsProject, Qgis, QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemLabel, QgsLayoutPoint, QgsLayoutItemPolygon, QgsLayoutExporter
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import QFont, QColor, QPolygonF

from qgis.core import (
    QgsLayoutItemTextTable,
    QgsLayoutTableColumn,
    QgsLayoutFrame,
    QgsLayoutSize,
    QgsUnitTypes,
    QgsTextFormat,
    QgsLayoutItemPicture
)

from qgis.utils import iface
from .compat import MessageCritical
from .db import getNetworks, getPipeInfo
from .files import PLANT_KPI_SIGN, districtsModelerTempDir, loadKpiConvention, loadModellingSettings, loadProjectConfig, loadSimulatedOutputs
from .network_economics import evaluateVersion
from .version_kpis import networkKpis
from .show_on_map import renderMapPlot, showOnMapMemoryLayer
from .energy_use import CARRIER_LABELS
from .translations import tr, tr_msg

import tempfile
import os 
import math 
import traceback
from datetime import datetime
from .debug_log import dprint, debug_enabled


def textFormat(font, color=None):
    """QgsTextFormat with the family, style and point size of font (setFont/setFontColor are deprecated since QGIS 3.40)."""
    text_format = QgsTextFormat()
    text_format.setFont(font)
    # the size of the QFont is ignored by QgsTextFormat
    text_format.setSize(font.pointSizeF())
    text_format.setSizeUnit(Qgis.RenderUnit.Points)
    text_format.setColor(color if color is not None else QColor("black"))
    return text_format


def setLegendFontSizes(legend):
    """Point sizes of the layer, group and title texts of a layout legend."""
    for style_type, size in ((QgsLegendStyle.SymbolLabel, 8), (QgsLegendStyle.Group, 9), (QgsLegendStyle.Title, 10)):
        style = legend.style(style_type)
        text_format = style.textFormat()
        text_format.setSize(size)
        text_format.setSizeUnit(Qgis.RenderUnit.Points)
        style.setTextFormat(text_format)
        legend.setStyle(style_type, style)


def styleScaleBar(scale):
    """Arial 15 black text and black boxes of a scale bar."""
    scale.setTextFormat(textFormat(QFont("Arial", 15)))
    fill = scale.fillSymbol().clone()
    fill.setColor(QColor("Black"))
    scale.setFillSymbol(fill)


def getKPIUnit(name):
    if name.startswith("tsup") or name.startswith("tret"):
        return '°C'
    elif name.startswith("qsup") or name.startswith("qamb") or name.startswith("qcoll"):
        if "spec" in name:
            return 'kWh/m2 ERA'
        elif "linedensity" in name:
            return 'kWh/m trench'
        elif "density" in name:
            return 'kWh/m2 plot'
        else:
            return 'kWh'
    elif name=='eff_width':
        return 'm'
    elif name=='volume':
        return 'm3'
    else:
        return ''
    
def fillScenarioCombo(cur,combo):
    """economic scenarios of the project (name, data = id); none in projects without the scenario tables"""
    combo.clear()
    # a failing query would abort the transaction of the shared cursor
    cur.execute("SELECT to_regclass('public.economic_scenarios') IS NOT NULL AS ok;")
    if not cur.fetchone()['ok']:
        return
    cur.execute("SELECT id, name FROM public.economic_scenarios ORDER BY id;")
    for row in cur.fetchall():
        combo.addItem(row['name'],row['id'])
    # the project's active scenario (economic-scenario-ui D2)
    from .economic_data import activeScenario
    index=combo.findData(activeScenario(cur))
    if index>=0:
        combo.setCurrentIndex(index)


def _money(value):
    return '{:,.0f} €'.format(value).replace(',',"'")




def energyRows(basis,npv=None):
    """rows of the energy basis (plant-energy-costs D7): the basis of the NPV, energy and costs per plant and carrier,
    the customers per carrier, carriers without a price"""
    if not basis:
        return [[tr_msg('Basis of the net present value'),tr_msg('price curves of the pipe losses (no energy-use results)')]]
    boundary=tr_msg('whole system') if basis['boundary']=='system' else tr_msg('network operator')
    if basis.get('fallback'):
        # a counted carrier without a price: the pipe losses are priced with the curves (cost-sensitivity D10)
        rows=[[tr_msg('Basis of the net present value'),tr_msg('price curves of the pipe losses: no price for {} in the scenario; the energy use below for information').format(
            ', '.join(tr_msg(CARRIER_LABELS.get(c,c)) for c in basis['fallback']))]]
    else:
        rows=[[tr_msg('Basis of the net present value'),tr_msg('energy use of the plants and customers (system boundary: {})').format(boundary)]]
    customers={}
    for feature,fid,carrier,kwh,eur in basis['costs']['features']:
        if feature=='customer':
            k0,e0=customers.get(carrier,(0.0,0.0))
            customers[carrier]=(k0+kwh,e0+eur)
        else:
            owner=tr_msg('Ground collector line') if feature=='collector' else tr_msg('Plant')
            rows.append(['{} {}: {}'.format(owner,fid,tr_msg(CARRIER_LABELS.get(carrier,carrier))),'{:,.0f} kWh, {}'.format(kwh,_money(eur)).replace(',',"'")])
    for carrier,(kwh,eur) in sorted(customers.items()):
        label='{}: {}'.format(tr_msg('Customers'),tr_msg(CARRIER_LABELS.get(carrier,carrier)))
        if basis['boundary']!='system':
            label+=' ({})'.format(tr_msg('information'))
        rows.append([label,'{:,.0f} kWh, {}'.format(kwh,_money(eur)).replace(',',"'")])
    delivered=basis['costs'].get('delivered') or {}
    total=delivered.get('heat',0.0)+delivered.get('cold',0.0)
    if total:
        rows.append([tr_msg('Delivered to the customers per year'),'{:,.0f} kWh {}, {:,.0f} kWh {}'.format(
            delivered.get('heat',0.0),tr_msg('heat'),delivered.get('cold',0.0),tr_msg('cold')).replace(',',"'")])
        if npv is not None:
            rows.append([tr_msg('NPV per MWh delivered per year'),_money(npv/(total/1000))])
    if basis['costs']['no_price']:
        rows.append([tr_msg('Carriers in use without a price (valued with 0)'),', '.join(tr_msg(CARRIER_LABELS.get(c,c)) for c in basis['costs']['no_price'])])
    return rows


def plantKpiNotes(kpis,plant_kpi_sign):
    """notes under the KPI table when it holds plant supply KPIs: the sign convention, and a warning for a build
    from before the convention (its plant heat is in Qsup_cold_ep)"""
    names={name for d in kpis for name in d}
    if not names & {'qsup_heat_ep','qsup_cold_ep','qsup_ep'}:
        return []
    notes=[tr_msg('Energy plants: heat fed into the network counts as heating, heat taken out of the network as cooling.')]
    if plant_kpi_sign<PLANT_KPI_SIGN:
        notes.append(tr_msg('The plant KPIs of this version were simulated with the old sign convention (heat fed into the network as negative cooling); build and simulate the network again.'))
    return notes

def collectorRows(kpis):
    """[label, value] rows of the Ground collectors section from version_kpis.collectorKpis"""
    reasons={'a full-year run is needed': tr_msg('a full-year run is needed'),'no collector results': tr_msg('no collector results')}
    def text(entry):
        if entry['value'] is None:
            return '– ({})'.format(reasons.get(entry['reason'],entry['reason']))
        return '{:,} {}'.format(entry['value'],entry['unit']).replace(',',"'")
    rows=[]
    for key in sorted(kpis,key=lambda k: (k=='total',k)):
        k=kpis[key]
        rows.append([tr_msg('Total') if key=='total' else key,tr_msg('{} lines').format(k['lines'])])
        for name,label in (('trench_length','Trench length'),('loop_length','Loop length'),('heat_extracted','Heat extracted'),
                           ('heat_per_trench_m','Heat extracted per trench meter'),('t_out_min','Lowest outlet temperature'),
                           ('ice_fraction_max','Largest ice fraction')):
            rows.append(['    '+tr_msg(label),text(k[name])])
    return rows


def economicsRows(evaluation):
    """[label, value] rows of the Economics section from evaluateVersion"""
    scenario=(evaluation.get('scenario') or {}).get('scenario') or {}
    rows=[[tr_msg('Scenario'),'{}{}'.format(scenario.get('name',''),' – '+tr_msg('example values in use') if evaluation.get('example') or scenario.get('example') else '')]]
    if evaluation.get('missing'):
        return rows+[[tr_msg('Results needed'),', '.join(tr_msg(name) for name in evaluation['missing'])]]
    if 'short' in evaluation:
        return rows+[[tr_msg('Results needed'),tr_msg('the results cover {:.0f} days; results covering a full year are needed').format(evaluation['short'])]]
    items=evaluation['items']
    pipes=sum(i['cost'] for key,i in items.items() if key[0]=='pipe')
    trench=sum(i['cost'] for key,i in items.items() if key[0]=='trench')
    energy,costs,npv=evaluation['energy'],evaluation['costs'],evaluation['npv']
    split=npv['split']
    rows+=[[tr_msg('Investment pipes'),_money(pipes)],
           [tr_msg('Investment trench'),_money(trench)]]
    for key,item in sorted(items.items()):
        if key[0]=='collector':
            rows.append([tr_msg('Investment ground collector {} ({:,.0f} m trench, {:,.0f} m loop)').format(item['name'],item['length'],item['loop_m']).replace(',',"'"),
                         _money(item['cost'])])
    # the equipment of plants and substations per entry of the component list (component-costs D8)
    from .economic_data import COMPONENT_LABELS
    from .component_costs import componentNotes
    for c in evaluation.get('components') or []:
        if c['investment']:
            rows.append([tr_msg('Investment {} ({}, {} features)').format(tr_msg(COMPONENT_LABELS.get(c['type'],c['type'])),c['name'],c['features']),
                         _money(c['investment'])])
    for kind,name,detail in componentNotes(evaluation.get('components') or []):
        text={'no_size':tr_msg('{} features without size'),'no_costs':tr_msg('type {} without costs'),'outside':tr_msg('{} sizes outside the validity range')}[kind]
        rows.append([tr_msg('Component {}').format(name),text.format(detail if kind!='no_costs' else tr_msg(COMPONENT_LABELS.get(detail,detail)))])
    rows+=[[tr_msg('Investment pumps ({:.1f} kW peak)').format(evaluation['pump_kw']),_money(evaluation['pump_item']['cost'])],
           [tr_msg('Pump energy per year'),'{:,.0f} kWh, {}'.format(energy['pump_kwh'],_money(costs['pump_energy'])).replace(',',"'")],
           [tr_msg('Heat losses per year'),'{:,.0f} kWh, {}'.format(energy['heat_kwh'],_money(costs['heat_losses'])).replace(',',"'")],
           [tr_msg('Cold losses per year'),'{:,.0f} kWh, {}'.format(energy['cold_kwh'],_money(costs['cold_losses'])).replace(',',"'")],
           [tr_msg('Period, interest'),'{} a, {} %'.format(scenario.get('period_a'),scenario.get('interest_pct'))]]
    rows+=energyRows(evaluation.get('energy_basis'),npv['npv'])
    if evaluation.get('periods'):
        periods=evaluation['periods']
        rows.append([tr_msg('Representative periods'),tr_msg('weeks from {}; {:.0%} of the year more than 1 K away; run {}').format(
            ', '.join(periods['weeks']),periods.get('coverage') or 0,periods.get('run_time',''))])
    for key,label in (('investment','NPV investment and replacements'),('pump_energy','NPV pump energy'),('heat_losses','NPV heat losses'),
                      ('cold_losses','NPV cold losses'),('plant_energy','NPV energy of the plants'),('customer_energy','NPV energy of the customers'),
                      ('maintenance','NPV maintenance'),('residual','NPV residual value')):
        if split.get(key) or key not in ('plant_energy','customer_energy'):
            rows.append([tr_msg(label),_money(split.get(key,0.0))])
    rows+=[[tr_msg('Net present value'),_money(npv['npv'])],[tr_msg('Annuity'),_money(npv['annuity'])+'/a']]
    if evaluation['no_costs']:
        rows.append([tr_msg('Pipes in use without costs'),', '.join(evaluation['no_costs'])])
    if evaluation.get('no_trench'):
        default=scenario.get('default_surface') or 'paved'
        rows.append([tr_msg('Surfaces without trench costs (valued as {})').format(tr_msg(default)),', '.join(tr_msg(s) for s in evaluation['no_trench'])])
    if evaluation['loss_check']:
        lids=sorted(evaluation['loss_check'])
        rows.append([tr_msg('Lines whose calculated heat loss deviates more than 15 % from the simulated one'),
                     ', '.join(str(lid) for lid in lids[:20])+(' …' if len(lids)>20 else '')])
    return rows


def addTablePage(layout,title,rows,font_header,font_table,font_table_label):
    """a new page with a title and a two-column text table; returns the page number"""
    page=QgsLayoutItemPage(layout)
    page.setPageSize('A4',QgsLayoutItemPage.Orientation.Portrait)
    layout.pageCollection().addPage(page)
    current_page=layout.pageCollection().pageCount()
    label=QgsLayoutItemLabel(layout)
    label.setText(title)
    label.setTextFormat(textFormat(font_header))
    label.attemptMove(QgsLayoutPoint(20,15,QgsUnitTypes.LayoutMillimeters),page=current_page-1)
    label.attemptResize(QgsLayoutSize(170,15),True)
    layout.addLayoutItem(label)
    table=QgsLayoutItemTextTable(layout)
    layout.addMultiFrame(table)
    cols=[]
    for heading,width in (('',95),('',75)):
        col=QgsLayoutTableColumn()
        col.setHeading(heading)
        col.setWidth(width)
        cols.append(col)
    table.setColumns(cols)
    table.setGridStrokeWidth(0.000001)
    table.setGridColor(QColor("White"))
    table.setContentTextFormat(textFormat(font_table))
    table.setHeaderTextFormat(textFormat(font_table_label))
    table.setContents(rows)
    frame=QgsLayoutFrame(layout,table)
    frame.setId("table economics")
    layout.addLayoutItem(frame)
    table.addFrame(frame)
    table.refreshAttributes()
    frame.attemptResize(QgsLayoutSize(170,max(10,table.totalHeight()+1.5),QgsUnitTypes.LayoutMillimeters))
    frame.attemptMove(QgsLayoutPoint(20,35,QgsUnitTypes.LayoutMillimeters),page=current_page-1)
    return current_page


def networkReport(dlg,plugin_dir,cur,config,main_dlg):
    dprint('---------Network report--------')
    # Get current project
    project = QgsProject.instance()
    manager = project.layoutManager()    
    srid=loadProjectConfig(config)['srid']
    
    # Remove existing layout with the same name
    layouts_list = manager.printLayouts()
    for layout in layouts_list:
        if layout.name() == "Network Report":  # Replace with your layout name
            manager.removeLayout(layout)

    # Create new print layout
    layout = QgsPrintLayout(project)        
    layout.setName("Network Report")  # Replace with your layout name
    y_layout = 155
    manager.addLayout(layout)

    # Add new page
    page = QgsLayoutItemPage(layout)
    page.setPageSize('A4', QgsLayoutItemPage.Portrait)
    layout.pageCollection().addPage(page)
    current_page = 1
    page_height = 297

    # -----------Header-----------------
    #fonts
    font_header_label = QFont("Arial", 18)
    font_header_label.setBold(True)  # Correct way to make it bold
    font_header = QFont("Arial", 18)
    font_header.setItalic(True)  # Correct way to make it bold
    font_table_label = QFont("Arial", 10)
    font_table_label.setBold(True)
    font_table = QFont("Arial", 10)

    # Add header project label
    label_project = QgsLayoutItemLabel(layout)
    label_project.setText(tr("@default","project")+": ")
    label_project.setTextFormat(textFormat(font_header_label))
    label_project.adjustSizeToText()
    label_project.attemptMove(QgsLayoutPoint(20, 10, QgsUnitTypes.LayoutMillimeters))
    label_project.attemptResize(QgsLayoutSize(140, 15), True)

    project_ = QgsLayoutItemLabel(layout)
    project_.setText(config['projectName'])
    project_.setTextFormat(textFormat(font_header, QColor("gray")))
    project_.adjustSizeToText()
    project_.attemptMove(QgsLayoutPoint(60, 10, QgsUnitTypes.LayoutMillimeters))
    project_.attemptResize(QgsLayoutSize(140, 15), True)


    # Add header project label
    label_version = QgsLayoutItemLabel(layout)
    label_version.setText(tr("@default","version")+": ")
    label_version.setTextFormat(textFormat(font_header_label))
    label_version.adjustSizeToText()
    label_version.attemptMove(QgsLayoutPoint(20, 18, QgsUnitTypes.LayoutMillimeters))
    label_version.attemptResize(QgsLayoutSize(140, 15), True)

    version = QgsLayoutItemLabel(layout)
    version.setText(config['versionName'])
    version.setTextFormat(textFormat(font_header, QColor("gray")))
    version.adjustSizeToText()
    version.attemptMove(QgsLayoutPoint(60, 18, QgsUnitTypes.LayoutMillimeters))
    version.attemptResize(QgsLayoutSize(140, 15), True)

    layout.addLayoutItem(label_project)
    layout.addLayoutItem(project_)
    layout.addLayoutItem(label_version)
    layout.addLayoutItem(version)

    logo_path=plugin_dir+"/icons/IDA_Districts_Icon_QGIS.png"
    if os.path.exists(logo_path):
        logo=QgsLayoutItemPicture(layout)
        logo.setMode(QgsLayoutItemPicture.FormatRaster)
        logo.setPicturePath(logo_path)
        logo.attemptMove(QgsLayoutPoint(160, 5, QgsUnitTypes.LayoutMillimeters))
        logo.attemptResize(QgsLayoutSize(*[250,250], QgsUnitTypes.LayoutPixels))
        layout.addLayoutItem(logo)

    # Polygon example
    polygon = QPolygonF()
    polygon.append(QPointF(20, 25))
    polygon.append(QPointF(190, 25))

    layoutItemPolygon = QgsLayoutItemPolygon(polygon, layout)
    layout.addLayoutItem(layoutItemPolygon)
    
    # --------------map layers-------------------
    feature_layer = project.mapLayersByName(tr('@default','customers'))[0]
    feats = []
    for substation_feature in feature_layer.getFeatures():
        feats.append(substation_feature)
    dprint(feats)
    #memory layer for customers
    layer_customer_mem = QgsVectorLayer("Point?crs=epsg:"+str(srid), tr("@default",'customer'), "memory")
    data_pr = layer_customer_mem.dataProvider()
    data_pr.addAttributes(feature_layer.fields())
    layer_customer_mem.updateFields()
    data_pr.addFeatures(feats)
    layer_customer_mem.setRenderer(feature_layer.renderer().clone())
    project.addMapLayer(layer_customer_mem)
    

    # Move Layer to top
    root = project.layerTreeRoot()
    myalayer = root.findLayer(layer_customer_mem.id())
    myClone = myalayer.clone()
    parent = myalayer.parent()
    parent.insertChildNode(0, myClone)
    parent.removeChildNode(myalayer)
    
    osm_layers = project.mapLayersByName('OpenStreetMap')
    if osm_layers:
        layer_osm = osm_layers[0]
        dprint("OSM layer already exists")
        osm_existed=True
    else:
        # Add OSM XYZ Tile layer
        osm_existed=False
        url = "type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        layer_osm = QgsRasterLayer(url, "OpenStreetMap", "wms")  # "wms" works for XYZ in QGIS 3.40
        if not layer_osm.isValid():
            pass
            dprint("Failed to load OSM layer")
        else:
            project.addMapLayer(layer_osm)
            dprint("OSM layer added")
    
    
    feature_layer = project.mapLayersByName(tr('@default','energy_plants'))[0]
    feats = []
    for feature in feature_layer.getFeatures():
        feats.append(feature)
    dprint(feats)
    #memory layer for energy plants
    layer_ep_mem = QgsVectorLayer("Point?crs=epsg:"+str(srid), tr("@default",'energy_plant'), "memory")
    data_pr = layer_ep_mem.dataProvider()
    data_pr.addAttributes(feature_layer.fields())
    layer_ep_mem.updateFields()
    data_pr.addFeatures(feats)
    layer_ep_mem.setRenderer(feature_layer.renderer().clone())
    project.addMapLayer(layer_ep_mem)
    
    feature_layer = project.mapLayersByName(tr('@default','lines'))[0]
    feats = []
    for feature in feature_layer.getFeatures():
        feats.append(feature)
    dprint(feats)

    #memory layer for lines
    layer_network_mem = QgsVectorLayer("LineString?crs=epsg:"+str(srid), tr("@default",'line'), "memory")
    data_pr = layer_network_mem.dataProvider()
    data_pr.addAttributes(feature_layer.fields())
    layer_network_mem.updateFields()
    data_pr.addFeatures(feats)
    layer_network_mem.setRenderer(feature_layer.renderer().clone())
    project.addMapLayer(layer_network_mem)
    network_extent = layer_network_mem.extent()

    # ------------map-------------
    #Map
    map=QgsLayoutItemMap(layout)
    map.setRect(10,10,10,10)

    #Set Map Extent
    #defines map extent using map coordinates
    #get coordinates

    boundary_ext=network_extent.width()/5
    rectangle = QgsRectangle(
    network_extent.xMinimum()-boundary_ext,
    network_extent.yMinimum()-boundary_ext,
    network_extent.xMaximum() + network_extent.width() / 3 + boundary_ext,
    network_extent.yMaximum()+boundary_ext
)
    map.setExtent(rectangle)
    
    map.attemptMove(QgsLayoutPoint(20,30,QgsUnitTypes.LayoutMillimeters))
    map.attemptResize(QgsLayoutSize(170,120, QgsUnitTypes.LayoutMillimeters))
    layout.addLayoutItem(map)

    # legend
    root = QgsLayerTree()
    root.addLayer(layer_customer_mem)
    root.addLayer(layer_ep_mem)
    root.addLayer(layer_network_mem)
    root.addLayer(layer_osm)


    # Legenden-Objekt erstellen und hinzufügen (wie bisher)
    legend = QgsLayoutItemLegend(layout)
    legend.model().setRootGroup(root)
    legend.setLinkedMap(map)
    layout.addLayoutItem(legend)
    
    setLegendFontSizes(legend)
    
    legend.setSymbolWidth(5)   # mm
    legend.setSymbolHeight(1)  # mm
    legend.setLinkedMap(map)
    layout.addLayoutItem(legend)

    # position and size
    legend.setResizeToContents(False)
    legend.attemptResize(QgsLayoutSize(50, 110, QgsUnitTypes.LayoutMillimeters))
    legend.attemptMove(QgsLayoutPoint(138, 35, QgsUnitTypes.LayoutMillimeters))

    #Add scale bar    
    scale=QgsLayoutItemScaleBar(layout)
    scale.setStyle('Single Box')
    scale.setBackgroundEnabled(True)
    styleScaleBar(scale)
    scale.applyDefaultSize(QgsUnitTypes.DistanceMeters)
    scale.setMapUnitsPerScaleBarUnit(1)
    scale.setNumberOfSegments(2)
    scale.setUnitsPerSegment(50)
    scale.setUnitLabel("m")
    scale.setLinkedMap(map)
    layout.addLayoutItem(scale)
    scale.attemptMove(QgsLayoutPoint(22,135,QgsUnitTypes.LayoutMillimeters))
    scale.attemptResize(QgsLayoutSize(50,8, QgsUnitTypes.LayoutMillimeters))

    #north arrow 
    north=QgsLayoutItemPicture(layout)
    north.setMode(QgsLayoutItemPicture.FormatSVG)
    north.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    north.attemptMove(QgsLayoutPoint(25, 35, QgsUnitTypes.LayoutMillimeters))
    north.attemptResize(QgsLayoutSize(*[150,150], QgsUnitTypes.LayoutPixels))
    layout.addLayoutItem(north)

    map.setLayers([layer_customer_mem,layer_ep_mem,layer_network_mem,layer_osm])
    
    networks=getNetworks(cur,config)
    label_networks={}
    table_networks={}
    frame_networks={}

    for network in networks:
        dprint(network)    
        # Create a new page
        new_page = QgsLayoutItemPage(layout)

        # Optional: set size and orientation (default is A4 Portrait)
        new_page.setPageSize('A4', QgsLayoutItemPage.Orientation.Portrait)
        layout.pageCollection().addPage(new_page)
        y_layout=15
        current_page = layout.pageCollection().pageCount()
        
        # Add title network
        label_networks[network] = QgsLayoutItemLabel(layout)
        label_networks[network].setText(tr("@default","network")+': '+network)
        label_networks[network].setTextFormat(textFormat(font_header_label))
        label_networks[network].adjustSizeToText()
        label_networks[network].attemptMove(
            QgsLayoutPoint(20, y_layout),
            page=current_page - 1
        )
        label_networks[network].attemptResize(QgsLayoutSize(140, 15), True)
        layout.addLayoutItem(label_networks[network])
        y_layout+=10
    
        #------------kpi table--------------
        if dlg.checkBox_kpi.isChecked():
            dprint('------------kpi table--------------')

            # --- 1. prepare data ---
            try:
                kpis=networkKpis(cur,config,network,loadSimulatedOutputs(config),network_extent.width()*network_extent.height())
                dprint(kpis)

                num_entries = len(kpis)

                # define layout-mode: 4 columns if more than 4 entries
                columns_count = 4 if num_entries > 4 else 2
                table_data = []

                if columns_count == 4:
                    # calc line counter for 2-block-layout
                    rows_needed = math.ceil(num_entries / 2)
                    for i in range(rows_needed):
                        row = []
                        # left block
                        if debug_enabled(): dprint(kpis[i])
                        (name_l, val_l), = kpis[i].items()         
                        row.extend([tr("@default",name_l), "{:.3g}".format(val_l),getKPIUnit(name_l)])
                        
                        # right block
                        idx_right = i + rows_needed
                        if idx_right < num_entries:
                            (name_r, val_r), = kpis[idx_right].items()
                            row.extend([tr("@default",name_r), "{:.3g}".format(val_r),getKPIUnit(name_r)])
                        else:
                            row.extend(["", ""]) # Padding
                        table_data.append(row)
                else:
                    # 2-column layout
                    table_data = [[tr("@default",key), "{:.3g}".format(value),getKPIUnit(key)] for d in kpis for key, value in d.items()]
                dprint(table_data)

                # --- 2. initalize table  ---
                table = QgsLayoutItemTextTable(layout)
                layout.addMultiFrame(table)

                # --- 3. define coulumn (HEADER) ---
                header_labels = [(tr("@default","kpi"),45), (tr("@default","value"),15),(tr("@default","unit"),21)] * (columns_count // 2)
                cols = []
                for label,width in header_labels:
                    col = QgsLayoutTableColumn()
                    col.setHeading(label)
                    col.setWidth(width if columns_count == 4 else width+10) 
                    cols.append(col)
                table.setColumns(cols)

                # --- 4. STYLING ---
                table.setGridStrokeWidth(0.000001) 
                table.setGridColor(QColor("White"))

                # Content Text Format
                content_text_format = QgsTextFormat()
                content_text_format.setFont(font_table) 
                content_text_format.setColor(QColor("Black"))
                table.setContentTextFormat(content_text_format)

                # Header Text Format
                header_text_format = QgsTextFormat()
                header_text_format.setFont(font_table_label)
                header_text_format.setColor(QColor("Black"))
                table.setHeaderTextFormat(header_text_format)

                # write data to table
                table.setContents(table_data)

                # --- 5. Generate FRAME  & registration ---
                frame = QgsLayoutFrame(layout, table)
                frame.setId("AttributTabelle")
                layout.addLayoutItem(frame)
                table.addFrame(frame)

                # --- 6. geomatry & position ---
                table.refreshAttributes()
                width = 170 if columns_count == 4 else 100

                frame.attemptResize(QgsLayoutSize(width, max(10, table.totalHeight()), QgsUnitTypes.LayoutMillimeters))
                frame.attemptMove(QgsLayoutPoint(20, y_layout, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
                y_layout +=table.totalHeight() + 5

                for note in plantKpiNotes(kpis,loadKpiConvention(config)):
                    label_note=QgsLayoutItemLabel(layout)
                    label_note.setText(note)
                    label_note.setTextFormat(textFormat(font_table))
                    label_note.attemptMove(QgsLayoutPoint(20, y_layout, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
                    label_note.attemptResize(QgsLayoutSize(170, 10, QgsUnitTypes.LayoutMillimeters),True)
                    layout.addLayoutItem(label_note)
                    y_layout+=10

            except Exception:
                QgsMessageLog.logMessage(
                    traceback.format_exc(),
                    "Districts",
                    MessageCritical
                )
    
        #-------------pipes table---------
        if dlg.checkBox_pipeTable.isChecked():
        
            pipe_info=getPipeInfo(cur,config,networks=[network])
            dprint(pipe_info)
            table_data=[[i['name'],"{:.3g}".format(i['innerpipediameter']),"{:.3g}".format(i['length']),"{:.3g}".format(i['costs']) if i['costs'] is not None else ''] for i in pipe_info]
            table_data.append(['∑','',"{:.3g}".format(sum([i['length'] for i in pipe_info])),"{:.3g}".format(sum([i['costs'] for i in pipe_info if i['costs'] is not None]))])    

            # --- initalize table  ---
            table_networks[network] = QgsLayoutItemTextTable(layout)
            layout.addMultiFrame(table_networks[network])

            # --- define coulumn (HEADER) ---
            header_labels = [(tr("@default","pipe"),45), (tr("@default","innerdiameter"),40),(tr("@default","length"),25),(tr("@default","costs"),25)]
            cols = []
            for label,width in header_labels:
                col = QgsLayoutTableColumn()
                col.setHeading(label)
                col.setWidth(width) 
                cols.append(col)
            table_networks[network] .setColumns(cols)

            # --- STYLING ---
            table_networks[network] .setGridStrokeWidth(0.000001) 
            table_networks[network] .setGridColor(QColor("White"))

            # Content Text Format
            content_text_format = QgsTextFormat()
            content_text_format.setFont(font_table) 
            content_text_format.setColor(QColor("Black"))
            table_networks[network] .setContentTextFormat(content_text_format)

            # Header Text Format
            header_text_format = QgsTextFormat()
            header_text_format.setFont(font_table_label)
            header_text_format.setColor(QColor("Black"))
            table_networks[network] .setHeaderTextFormat(header_text_format)

            # write data to table
            table_networks[network] .setContents(table_data)

            # --- Generate FRAME  & registration ---
            frame_networks[network] = QgsLayoutFrame(layout, table_networks[network])
            frame_networks[network].setId("table network "+network)
            
            layout.addLayoutItem(frame_networks[network])
            table_networks[network] .addFrame(frame_networks[network])

            # --- 6. geomatry & position ---
            table_networks[network] .refreshAttributes()
            width = 170

            y_layout+=8
            frame_networks[network].attemptResize(QgsLayoutSize(width, max(10, table_networks[network] .totalHeight() + 1.5), QgsUnitTypes.LayoutMillimeters))
            frame_networks[network].attemptMove(QgsLayoutPoint(20, y_layout, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
            
    if getattr(dlg,'checkBox_economics',None) is not None and dlg.checkBox_economics.isChecked():
        try:
            evaluation=evaluateVersion(cur,config,dlg.combo_scenario.currentData(),loadModellingSettings(plugin_dir,config),
                profile_dir=os.path.join(config['pathProjects']+config['projectName'],'prices'))
            current_page=addTablePage(layout,tr_msg('Economics'),economicsRows(evaluation),font_header_label,font_table,font_table_label)
        except Exception:
            QgsMessageLog.logMessage(traceback.format_exc(),"Districts",MessageCritical)
            iface.messageBar().pushMessage(tr_msg("Error"),tr_msg('The economic evaluation failed (see the message log Districts).'),level=MessageCritical)

    from .version_kpis import collectorKpis
    collectors=collectorKpis(cur,config)
    if collectors:
        current_page=addTablePage(layout,tr_msg('Ground collectors'),collectorRows(collectors),font_header_label,font_table,font_table_label)

    #plot images
    map_layers=[]
    if dlg.data:
        # Create a new page
        new_page = QgsLayoutItemPage(layout)

        # Optional: set size and orientation (default is A4 Portrait)
        new_page.setPageSize('A4', QgsLayoutItemPage.Orientation.Portrait)
        layout.pageCollection().addPage(new_page)
        y_layout=25
        current_page = layout.pageCollection().pageCount()

        
        # Add title
        label_map_plots = QgsLayoutItemLabel(layout)
        label_map_plots.setText(tr("@default","map_plots"))
        label_map_plots.setTextFormat(textFormat(font_header_label))
        label_map_plots.adjustSizeToText()
        label_map_plots.attemptMove(QgsLayoutPoint(20,y_layout - 10, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
        label_map_plots.attemptResize(QgsLayoutSize(140, 15), True)
        layout.addLayoutItem(label_map_plots)

        maps={}
        legends={}
        roots={}
        north={}
        scales={}
        page_image_counter=0
        for counter,plot in enumerate(dlg.data):
            if counter%2==0 and counter!=0:
                # Create a new page
                new_page = QgsLayoutItemPage(layout)

                # Optional: set size and orientation (default is A4 Portrait)
                new_page.setPageSize('A4', QgsLayoutItemPage.Orientation.Portrait)
                layout.pageCollection().addPage(new_page)
                y_layout=35
                current_page = layout.pageCollection().pageCount()
                page_image_counter=0
            elif counter==0:
                pass
            else:
                page_image_counter+=1
            dprint(plot)
            plot_layer=showOnMapMemoryLayer(plot['data'],config,plugin_dir,plot['feature'],plot['name'])
            renderMapPlot(plot_layer,plot['data'],cur,config,first_time_var=plot['first_time_var'],color_classes=plot['color_classes'],colormode=plot['colormode'],
                colorramp=plot['colorramp'],feature=plot['feature'],varRotation=plot['varRotation'],size_symbolMin=plot['size_symbolMin'],size_symbolMax=plot['size_symbolMax'],
                rotation_symbolMin=plot['rotation_symbolMin'],rotation_symbolMax=plot['rotation_symbolMax'],networkReportDlg=True)
                
            # 1) Ensure no edit session is open
            if plot_layer.isEditable():
                try:
                    plot_layer.commitChanges()
                    dprint("Committed pending edits.")
                except Exception as e:
                    dprint("Commit error:", e)
                    plot_layer.rollBack()

            map_layers=[plot_layer]
            if plot['feature'] == 'line':
                map_layers.append(layer_customer_mem)
                map_layers.append(layer_ep_mem)
            elif plot['feature'] == 'customer':
                map_layers.append(layer_network_mem)
                map_layers.append(layer_ep_mem)            
            elif plot['feature'] == 'energy_plant':
                map_layers.append(layer_customer_mem)
                map_layers.append(layer_network_mem)
            map_layers.append(layer_osm)
            dprint(map_layers)
                

            # ------------map-------------
            #Map
            maps[counter]=QgsLayoutItemMap(layout)
            maps[counter].setRect(10,10,10,10)

            #Set Map Extent
            #defines map extent using map coordinates
            #get coordinates

            boundary_ext=network_extent.width()/5
            rectangle = QgsRectangle(
            network_extent.xMinimum()-boundary_ext,
            network_extent.yMinimum()-boundary_ext,
            network_extent.xMaximum() + network_extent.width() / 3 + boundary_ext,
            network_extent.yMaximum()+boundary_ext
        )
            maps[counter].setExtent(rectangle)
            
            maps[counter].attemptMove(QgsLayoutPoint(20,y_layout + page_image_counter*130,QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
            maps[counter].attemptResize(QgsLayoutSize(170,120, QgsUnitTypes.LayoutMillimeters))
            layout.addLayoutItem(maps[counter])

            # legend
            roots[counter] = QgsLayerTree()
            for layer in map_layers:
                roots[counter].addLayer(layer)
                
            # Legenden-Objekt erstellen und hinzufügen (wie bisher)
            legends[counter] = QgsLayoutItemLegend(layout)
            legends[counter].model().setRootGroup(roots[counter])
            legends[counter].setLinkedMap(maps[counter])
            layout.addLayoutItem(legends[counter])
            
            setLegendFontSizes(legends[counter])
            
            legends[counter].setSymbolWidth(5)   # mm
            legends[counter].setSymbolHeight(1)  # mm
            
            # position and size
            legends[counter].setResizeToContents(False)
            legends[counter].attemptResize(QgsLayoutSize(50, 110, QgsUnitTypes.LayoutMillimeters))
            legends[counter].attemptMove(QgsLayoutPoint(138,  40 +page_image_counter*130, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
            

            #Add scale bar    
            scales[counter]=QgsLayoutItemScaleBar(layout)
            scales[counter].setStyle('Single Box')
            scales[counter].setBackgroundEnabled(True)
            styleScaleBar(scales[counter])
            scales[counter].applyDefaultSize(QgsUnitTypes.DistanceMeters)
            scales[counter].setMapUnitsPerScaleBarUnit(1)
            scales[counter].setNumberOfSegments(2)
            scales[counter].setUnitsPerSegment(50)
            scales[counter].setUnitLabel("m")
            scales[counter].setLinkedMap(map)
            layout.addLayoutItem(scales[counter])
            scales[counter].attemptMove(QgsLayoutPoint(22,y_layout+105+page_image_counter*130,QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
            scales[counter].attemptResize(QgsLayoutSize(50,8, QgsUnitTypes.LayoutMillimeters))

            #north arrow 
            north[counter]=QgsLayoutItemPicture(layout)
            north[counter].setMode(QgsLayoutItemPicture.FormatSVG)
            north[counter].setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
            north[counter].attemptMove(QgsLayoutPoint(25, y_layout+10+page_image_counter*130, QgsUnitTypes.LayoutMillimeters),page=current_page - 1)
            north[counter].attemptResize(QgsLayoutSize(*[150,150], QgsUnitTypes.LayoutPixels))
            layout.addLayoutItem(north[counter])

            dprint(map_layers)
            maps[counter].setLayers(map_layers)
    
    #pdf
    export_path=districtsModelerTempDir()
    dprint(export_path)
    if os.path.exists(export_path):
        # one file per run: an open PDF viewer locks the file, and an earlier report stays readable
        export_path+='network_report_{}_{}_{}.pdf'.format(config['projectName'],config['versionName'],datetime.now().strftime('%Y%m%d_%H%M%S'))
        dprint(export_path)
        export = QgsLayoutExporter(layout)
        export.exportToPdf(export_path, QgsLayoutExporter.PdfExportSettings())

        os.startfile(export_path)  # nosec B606
        
    
    #Redo changes
    project.removeMapLayer(layer_customer_mem)
    project.removeMapLayer(layer_ep_mem)
    project.removeMapLayer(layer_network_mem)
    #for layer in map_layers:
    #    project.removeMapLayer(layer)
    if not osm_existed:
        try:
            project.removeMapLayer(layer_osm)
        except Exception:
            QgsMessageLog.logMessage(
                traceback.format_exc(),
                "Districts",
                MessageCritical
            )
    iface.mapCanvas().refresh()

def setupCustomerDataSheet(config,plugin_dir,projectConfig):
    """Setup of the customer data sheet (RMB project) including button which generates a print layout and exports a pdf"""
    
    feature_layer=QgsProject.instance().mapLayersByName(tr('@default','customers'))[0] 
    dprint(feature_layer)
    
    action_text="""from qgis.PyQt.QtGui import QFont, QColor, QPolygonF
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.core import *
from qgis.utils import iface
from qgis.core import QgsApplication

from qgis.core import (
    QgsLayoutItemTextTable,
    QgsLayoutTableColumn,
    QgsLayoutFrame,
    QgsLayoutSize,
    QgsLayoutPoint,
    QgsUnitTypes,
    QgsTextFormat,
    QgsLayoutItemPicture
)

from districts.utility_functions.plots import *
from districts.utility_functions.db import *
from districts.utility_functions.files import *
from districts.utility_functions.translations import *
from districts.utility_functions.reports import textFormat, styleScaleBar


import subprocess
import math
import tempfile
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT


# Get current project
project = QgsProject.instance()
plugin_dir = os.path.join(QgsApplication.qgisSettingsDirPath(), "python", "plugins", "districts")
manager = project.layoutManager()       
projectName="{}"
versionName="{}"
srid={}
config={}

# Remove existing layout with the same name
layouts_list = manager.printLayouts()
for layout in layouts_list:
    if layout.name() == "CustomerDataSheet":  # Replace with your layout name
        manager.removeLayout(layout)

# Create new print layout
layout = QgsPrintLayout(project)        
layout.setName("CustomerDataSheet")  # Replace with your layout name
manager.addLayout(layout)

# Add new page
page = QgsLayoutItemPage(layout)
page.setPageSize('A4', QgsLayoutItemPage.Portrait)
layout.pageCollection().addPage(page)

# -----------Header-----------------
#fonts
font_header_label = QFont("Arial", 18)
font_header_label.setBold(True)  # Correct way to make it bold
font_header = QFont("Arial", 18)
font_header.setItalic(True)  # Correct way to make it bold
font_table_label = QFont("Arial", 10)
font_table_label.setBold(True)
font_table = QFont("Arial", 10)

# Add header project label
label_project = QgsLayoutItemLabel(layout)
label_project.setText(tr('@default',"project")+': ')
label_project.setTextFormat(textFormat(font_header_label))
label_project.adjustSizeToText()
label_project.attemptMove(QgsLayoutPoint(20, 10, QgsUnitTypes.LayoutMillimeters))
label_project.attemptResize(QgsLayoutSize(140, 15), True)

project_ = QgsLayoutItemLabel(layout)
project_.setText(projectName)
project_.setTextFormat(textFormat(font_header, QColor("gray")))
project_.adjustSizeToText()
project_.attemptMove(QgsLayoutPoint(60, 10, QgsUnitTypes.LayoutMillimeters))
project_.attemptResize(QgsLayoutSize(140, 15), True)


# Add header project label
label_version = QgsLayoutItemLabel(layout)
label_version.setText("Version: ")
label_version.setTextFormat(textFormat(font_header_label))
label_version.adjustSizeToText()
label_version.attemptMove(QgsLayoutPoint(20, 18, QgsUnitTypes.LayoutMillimeters))
label_version.attemptResize(QgsLayoutSize(140, 15), True)

version = QgsLayoutItemLabel(layout)
version.setText(versionName)
version.setTextFormat(textFormat(font_header, QColor("gray")))
version.adjustSizeToText()
version.attemptMove(QgsLayoutPoint(60, 18, QgsUnitTypes.LayoutMillimeters))
version.attemptResize(QgsLayoutSize(140, 15), True)

layout.addLayoutItem(label_project)
layout.addLayoutItem(project_)
layout.addLayoutItem(label_version)
layout.addLayoutItem(version)

logo_path=plugin_dir+"/icons/IDA_Districts_Icon_QGIS.png"
if os.path.exists(logo_path):
    logo=QgsLayoutItemPicture(layout)
    logo.setMode(QgsLayoutItemPicture.FormatRaster)
    logo.setPicturePath(logo_path)
    logo.attemptMove(QgsLayoutPoint(160, 5, QgsUnitTypes.LayoutMillimeters))
    logo.attemptResize(QgsLayoutSize(*[250,250], QgsUnitTypes.LayoutPixels))
    layout.addLayoutItem(logo)

# Polygon example
polygon = QPolygonF()
polygon.append(QPointF(20, 25))
polygon.append(QPointF(190, 25))

layoutItemPolygon = QgsLayoutItemPolygon(polygon, layout)
layout.addLayoutItem(layoutItemPolygon)

# --------------map layers-------------------
#load buildings layer
buildings_layer=QgsProject.instance().mapLayersByName(tr('@default','buildings'))[0]
feats = []
for building_feature in buildings_layer.getFeatures():
    if QgsGeometry.fromWkt( 'POINT( [% $x %] [% $y %])' ).within(building_feature.geometry()):
        feats.append(building_feature)

layer_buildings_mem = QgsVectorLayer("Polygon?crs=epsg:"+str(srid), tr('@default',"buildings"), "memory")
layer_buildings_data = layer_buildings_mem.dataProvider()
attr = buildings_layer.dataProvider().fields().toList()
layer_buildings_data.addAttributes(attr)
layer_buildings_mem.updateFields()
layer_buildings_data.addFeatures(feats)
project.addMapLayer(layer_buildings_mem)
root = project.layerTreeRoot()
# Move Layer
myalayer = root.findLayer(layer_buildings_mem.id())
myClone = myalayer.clone()
parent = myalayer.parent()
parent.insertChildNode(0, myClone)
parent.removeChildNode(myalayer)
#change fill color
single_symbol_renderer = layer_buildings_mem.renderer()
symbol = single_symbol_renderer.symbol()
symbol.setColor(QColor("Red"))
# more efficient than refreshing the whole canvas, which requires a redraw of ALL layers
layer_buildings_mem.triggerRepaint()
# update legend for layer
qgis.utils.iface.layerTreeView().refreshLayerSymbology(layer_buildings_mem.id())

feature_layer = project.mapLayersByName(tr('@default','customers'))[0]
feats = []
for substation_feature in feature_layer.getFeatures():
    if QgsGeometry.fromWkt( 'POINT( [% $x %] [% $y %])' ).within(substation_feature.geometry()):
        feats.append(substation_feature)
#Memory Layer erstellen und befüllen
layer_customer_mem = QgsVectorLayer("Point?crs=epsg:"+str(srid), "substation", "memory")
data_pr = layer_customer_mem.dataProvider()
data_pr.addAttributes(feature_layer.fields())
layer_customer_mem.updateFields()
data_pr.addFeatures(feats)
layer_customer_mem.setRenderer(feature_layer.renderer().clone())
project.addMapLayer(layer_customer_mem)
root = project.layerTreeRoot()

# Move Layer to top
myalayer = root.findLayer(layer_customer_mem.id())
myClone = myalayer.clone()
parent = myalayer.parent()
parent.insertChildNode(0, myClone)
parent.removeChildNode(myalayer)

osm_layers = project.mapLayersByName('OpenStreetMap')
if osm_layers:
    layer_osm = osm_layers[0]
    osm_existed=True
else:
    # Add OSM XYZ Tile layer
    osm_existed=False
    url = "type=xyz&url=https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png"
    layer_osm = QgsRasterLayer(url, "OpenStreetMap", "wms")  # "wms" works for XYZ in QGIS 3.40
    if not layer_osm.isValid():
        pass
    else:
        project.addMapLayer(layer_osm)

def first_layer(name):
    layers = project.mapLayersByName(name)
    return layers[0] if layers else None

# a layer removed from the map (or an OSM layer that could not be loaded) is left out of map and legend
layer_network = first_layer(tr('@default','lines'))
layer_ep = first_layer(tr('@default','energy_plants'))
map_layers = [l for l in (layer_customer_mem, layer_ep, layer_network, layer_buildings_mem, layer_osm)
              if l is not None and l.isValid() and project.mapLayer(l.id())]

# ------------map-------------
#Map
map=QgsLayoutItemMap(layout)
map.setRect(10,10,10,10)

#Set Map Extent
#defines map extent using map coordinates
#get coordinates
map_width=500 #m
map_height=250 #m
rectangle = QgsRectangle([% $x %]-map_width/3, [% $y %]+map_height/2, [% $x %]+map_width*2/3, [% $y %]-map_height/2)
map.setExtent(rectangle)

map.attemptMove(QgsLayoutPoint(20,30,QgsUnitTypes.LayoutMillimeters))
map.attemptResize(QgsLayoutSize(170,120, QgsUnitTypes.LayoutMillimeters))
layout.addLayoutItem(map)

# legend
root = QgsLayerTree()
for map_layer in map_layers:
    root.addLayer(map_layer)

# Legenden-Objekt erstellen und hinzufügen (wie bisher)
legend = QgsLayoutItemLegend(layout)
legend.model().setRootGroup(root)
legend.setLinkedMap(map)
layout.addLayoutItem(legend)

# position and size
legend.setResizeToContents(False)
legend.attemptResize(QgsLayoutSize(50, 110, QgsUnitTypes.LayoutMillimeters))
legend.attemptMove(QgsLayoutPoint(138, 35, QgsUnitTypes.LayoutMillimeters))

#Add scale bar    
scale=QgsLayoutItemScaleBar(layout)
scale.setStyle('Single Box')
scale.setBackgroundEnabled(True)
styleScaleBar(scale)
scale.applyDefaultSize(QgsUnitTypes.DistanceMeters)
scale.setMapUnitsPerScaleBarUnit(1)
scale.setNumberOfSegments(2)
scale.setUnitsPerSegment(50)
scale.setUnitLabel("m")
scale.setLinkedMap(map)
layout.addLayoutItem(scale)
scale.attemptMove(QgsLayoutPoint(22,135,QgsUnitTypes.LayoutMillimeters))
scale.attemptResize(QgsLayoutSize(50,8, QgsUnitTypes.LayoutMillimeters))

#north arrow 
north=QgsLayoutItemPicture(layout)
north.setMode(QgsLayoutItemPicture.FormatSVG)
north.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
north.attemptMove(QgsLayoutPoint(25, 35, QgsUnitTypes.LayoutMillimeters))
north.attemptResize(QgsLayoutSize(*[150,150], QgsUnitTypes.LayoutPixels))
layout.addLayoutItem(north)

map.setLayers(map_layers)
  
#title.setText(str(round([% $x %],1)) + " , " + str(round([% $y %],1)) + " SRID: 4326")  # Replace SRID if needed

#------------attribute table--------------
# --- 1. DATEN VORBEREITEN ---
layer = layer_customer_mem
fields = layer.fields()
feat = next(layer.getFeatures())

# Geometrie-Daten extrahieren (entspricht [% $x %] etc.)
geom = feat.geometry()
point = geom.asPoint()
pos_str = f"{{round(point.x(), 1)}} , {{round(point.y(), 1)}}"
srid_str = str(layer.crs().postgisSrid())

# Alle anzuzeigenden Daten in einer Liste sammeln (Tupel aus Name, Wert)
display_list = []
for field in fields:
    display_list.append((field.name(), str(feat[field.name()])))

# Position und SRID hinzufügen
display_list.append(("Position", pos_str))
display_list.append(("SRID", srid_str))

num_entries = len(display_list)

# Bestimme Layout-Modus: 4 Spalten wenn mehr als 4 Einträge
columns_count = 4 if num_entries > 4 else 2
table_data = []

if columns_count == 4:
    # Berechne Zeilenanzahl für 2-Block-Layout
    rows_needed = math.ceil(num_entries / 2)
    for i in range(rows_needed):
        row = []
        # Linker Block
        name_l, val_l = display_list[i]
        row.extend([name_l, val_l])
        
        # Rechter Block
        idx_right = i + rows_needed
        if idx_right < num_entries:
            name_r, val_r = display_list[idx_right]
            row.extend([name_r, val_r])
        else:
            row.extend(["", ""]) # Padding
        table_data.append(row)
else:
    # Einfaches 2-Spalten Layout
    for name, val in display_list:
        table_data.append([name, val])

# --- 2. TABELLE INITIALISIEREN ---
table = QgsLayoutItemTextTable(layout)
layout.addMultiFrame(table)

# --- 3. SPALTEN (HEADER) DEFINIEREN ---
header_labels = ["Attribut", "Wert"] * (columns_count // 2)
cols = []
for label in header_labels:
    col = QgsLayoutTableColumn()
    col.setHeading(label)
    col.setWidth(40 if columns_count == 4 else 50) 
    cols.append(col)
table.setColumns(cols)

# --- 4. STYLING ---
table.setGridStrokeWidth(0.000001) 
table.setGridColor(QColor("White"))

# Content Text Format
content_text_format = QgsTextFormat()
content_text_format.setFont(font_table) 
content_text_format.setColor(QColor("Black"))
table.setContentTextFormat(content_text_format)

# Header Text Format
header_text_format = QgsTextFormat()
header_text_format.setFont(font_table_label)
header_text_format.setColor(QColor("Black"))
table.setHeaderTextFormat(header_text_format)

# Daten in die Tabelle schreiben
table.setContents(table_data)

# --- 5. FRAME ERSTELLEN & REGISTRIEREN ---
frame = QgsLayoutFrame(layout, table)
frame.setId("AttributTabelle")
layout.addLayoutItem(frame)
table.addFrame(frame)

# --- 6. GEOMETRIE & POSITIONIERUNG ---
table.refreshAttributes()
needed_table_height = table.totalHeight() + 1.5
width = 170 if columns_count == 4 else 100

frame.attemptResize(QgsLayoutSize(width, max(10, needed_table_height), QgsUnitTypes.LayoutMillimeters))
frame.attemptMove(QgsLayoutPoint(20, 155, QgsUnitTypes.LayoutMillimeters))

# --- 7. FINALE OPTIMIERUNG ---
frame.setZValue(999) 
layout.setSelectedItem(frame)
layout.refresh()

#----simulation_results diagram-----------
# DB connection only for the plots: closed again, otherwise it stays open in the action namespace of QGIS
conn=dbConnect(config,True)
try:
    cur=conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
    filenames=matplotlibPowerPlots(plugin_dir,config,cur,[%id%],feature_type='customer',show_plot=False,save_plot=True)
except:
    filenames=[]
finally:
    if conn:
        conn.close()
if filenames:
    # Polygon example
    polygon = QPolygonF()
    polygon.append(QPointF(20, needed_table_height+155))
    polygon.append(QPointF(190, needed_table_height+155))

    layoutItemPolygon = QgsLayoutItemPolygon(polygon, layout)
    layout.addLayoutItem(layoutItemPolygon)# Polygon example
    
    # Add title simulation results
    label_simulation_results = QgsLayoutItemLabel(layout)
    label_simulation_results.setText(tr('@default',"simulation_results"))
    label_simulation_results.setTextFormat(textFormat(font_header_label))
    label_simulation_results.adjustSizeToText()
    label_simulation_results.attemptMove(QgsLayoutPoint(20, needed_table_height+157, QgsUnitTypes.LayoutMillimeters))
    label_simulation_results.attemptResize(QgsLayoutSize(140, 15), True)
    layout.addLayoutItem(label_simulation_results)

layoutItemPolygon = QgsLayoutItemPolygon(polygon, layout)
layout.addLayoutItem(layoutItemPolygon)
max_picture_width=170  # content width between the 20mm and 190mm margins
page_height=297
page_margin=20
current_page=0
current_y=needed_table_height+165
for filename in filenames:
    if os.path.exists(filename):
        #Create a layout picture item
        picture = QgsLayoutItemPicture(layout)
        # Set the image file path
        picture.setPicturePath(filename)
        svg_width_mm, svg_height_mm = get_svg_size(filename)

        # Scale SVG to the content width, keeping its aspect ratio
        if svg_width_mm and svg_height_mm:
            picture_width = max_picture_width
            picture_height = svg_height_mm * picture_width / svg_width_mm
        else:
            # fallback size
            picture_width = 80
            picture_height = 50

        if current_y+picture_height > page_height-page_margin:
            # Create a new page and continue at its top
            new_page = QgsLayoutItemPage(layout)
            new_page.setPageSize('A4', QgsLayoutItemPage.Orientation.Portrait)
            layout.pageCollection().addPage(new_page)
            current_page += 1
            current_y = page_margin

        picture.attemptResize(QgsLayoutSize(picture_width, picture_height))
        picture.attemptMove(QgsLayoutPoint(20, current_y), page=current_page)  # position in mm
        current_y += picture_height+5

        #Add picture to layout
        layout.addLayoutItem(picture)

export_path=districtsModelerTempDir()
if os.path.exists(export_path):
    export_path+='customer_'+str([%id%])+'_report.pdf'
    export = QgsLayoutExporter(layout)
    export.exportToPdf(export_path, QgsLayoutExporter.PdfExportSettings())

    subprocess.Popen([export_path],shell=True)
    
#Redo changes
project.removeMapLayer(layer_customer_mem)
project.removeMapLayer(layer_buildings_mem)
if not osm_existed:
    project.removeMapLayer(layer_osm)

iface.mapCanvas().refresh()
""".format(config['projectName'],config['versionName'],projectConfig['srid'],config) # nosec B608

    dprint(action_text)

    helpAction = QgsAction(Qgis.AttributeActionType.GenericPython, tr('@default','customer_data_sheet'), action_text, None, capture=False, shortTitle=tr('@default','customer_data_sheet'), actionScopes={'Feature'})
    feature_layer.actions().addAction(helpAction)

    form_config = feature_layer.editFormConfig()

    rootContainer = form_config.invisibleRootContainer()
    dprint(rootContainer)
    editorAction = QgsAttributeEditorAction(helpAction, rootContainer)
    rootContainer.addChildElement(editorAction)

    feature_layer.setEditFormConfig(form_config)