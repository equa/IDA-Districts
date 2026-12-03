from qgis.utils import iface
from qgis.PyQt.QtCore import Qt,QThreadPool
from qgis.PyQt.QtWidgets import QListWidgetItem,QFileDialog

import math
import os
import numpy as np
from qgis.PyQt.QtWidgets import QTableWidgetItem
from .load_results import WorkerLoadResults
from .path_report import WorkerPathReport
from .utility_functions.compat import MessageInfo
from .utility_functions.db import StringIteratorIO, checkTableNameExists, clean_csv_value, getMaxIdSchema
from .utility_functions.dialog import checkState, closeDialog, qt_item_flag, uncheckState
from .utility_functions.files import (
    loadModellingSettings, loadNetworkSimData, loadProjectConfig, loadSimulatedOutputs, readFileToList,
)
from .utility_functions.plots import matplotlibBalancePlots, matplotlibPowerPlots
from .utility_functions.show_on_map import WorkerShowOnMap
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import getDatetimeFromString, isNumber, is_number
from .utility_functions.workers import show_error_message, startWorkers

from datetime import datetime, timedelta
from .utility_functions.debug_log import dprint, debug_enabled

def getSourceVars(source):
    if os.path.isfile(source):
        vars=readFileToList(source)[0].split()
        dprint(vars)
    elif os.path.exists(source):
        if debug_enabled(): dprint(os.listdir(source))
        vars=readFileToList(source+'/'+os.listdir(source)[0])[0].split()
        dprint(vars)
    return [var.lower() for var in vars if var not in ['#time','#','time','order']]
        
def dataSourceDialog(dlg,title,open_type):
    if open_type=='file':
        source, _ = QFileDialog.getOpenFileName(
            dlg, title,'', '*.prn')
    else:
        source = QFileDialog.getExistingDirectory(
            None, title)
    dprint(source)
    
    if source:
        dlg.lineEditSourceName.setText(source)
        dlg.tableVars.setRowCount(0)
        if os.path.isdir(source):
            source=[source+'/'+i for i in os.listdir(source)][0]
        vars=getSourceVars(source)
        dlg.checked_vars={i: False for i in vars}
        for counter,var in enumerate(vars):
            dlg.tableVars.insertRow(counter)

            chkBoxItem=QTableWidgetItem(var)
            chkBoxItem.setFlags(qt_item_flag("ItemIsUserCheckable") | qt_item_flag("ItemIsEnabled"))
            chkBoxItem.setCheckState(uncheckState())  

            dlg.tableVars.setItem(counter,0,chkBoxItem)
            dlg.tableVars.setItem(counter, 1, QTableWidgetItem(''))
            dlg.tableVars.setItem(counter, 2, QTableWidgetItem(''))
            dlg.tableVars.setItem(counter, 3, QTableWidgetItem(''))
    
def checkImportData(dlg,source,cur,config,feature_type):
    #check file names
    if os.path.isfile(source):
        files=[source]   
    elif os.path.exists(source):
        files=[source+'/'+i for i in os.listdir(source)]
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please select a file or directory!"), level=MessageInfo)
        return False
    
    ids=[]
    for file in files:
        id = os.path.splitext(os.path.basename(file))[0]
        extension = os.path.splitext(os.path.basename(file))[1]
        if not isNumber(id):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The file name ({}) must be an ID, which refers to the {} layer!").format(id,tr('@default',feature_type)), level=MessageInfo)
            return False
        elif extension not in ['.prn','.PRN']:
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The source file ({}) must be an .prn file!").format(file), level=MessageInfo)
            return False  
        
        #check if id exists in feature layer
        sql="""SELECT id FROM "{}".{} WHERE id={};""".format(config['versionName'],feature_type,id) # nosec B608
        cur.execute(sql)
        result=cur.fetchone()
        if not result:
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The ID ({}) is not present in the feature layer ({})!").format(id,tr('@default',feature_type)), level=MessageInfo)
            return False  
    
    
    #check if at leat var is selected
    if len([i for i in range(dlg.tableVars.rowCount()) if dlg.tableVars.item(i,0).checkState() == checkState()])==0:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please select at least one variable!"), level=MessageInfo)
        return False         
        
    return True

def limitValue(text):
    """a min/max limit of the dialog, or None without one; decimals and negative values count"""
    text=text.strip().replace(',','.')
    try:
        value=float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None

def clampValue(value,min_value,max_value):
    if min_value is not None:
        value=max(value,min_value)
    if max_value is not None:
        value=min(value,max_value)
    return value

def interpolationHours(start_h,end_h,dt_s):
    """time axis [h] of the interpolated measurement data: steps of dt_s seconds (the unit of the dialog, as in
    load results) on full multiples of the step, covering start_h..end_h"""
    dt=dt_s/3600
    return np.arange(start_h-start_h%dt, end_h-end_h%dt+dt, dt)

def importMeasurementData(dlg,config,cur,plugin_dir,conn):
    if not config.get('versionName'):
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_version_loaded'), level=MessageInfo)
        return False
    source=dlg.lineEditSourceName.text()
    feature_type='customers' if dlg.rbtn_customers.isChecked() else ('energy_plants' if dlg.rbtn_plants.isChecked() else 'lines')
    if not checkImportData(dlg,source,cur,config,feature_type):
        return False
        
    var_dict=[{'var':dlg.tableVars.item(i,0).text(),
                'colmn':i+2,
                'alias':(dlg.tableVars.item(i,1).text() if dlg.tableVars.item(i,1).text() else dlg.tableVars.item(i,0).text()),
                'min': limitValue(dlg.tableVars.item(i,2).text()),
                'max': limitValue(dlg.tableVars.item(i,3).text())} 
                for i in range(dlg.tableVars.rowCount()) if dlg.tableVars.item(i,0).checkState() == checkState()]
    dprint(var_dict)
    
    srid=loadProjectConfig(config)['srid']
    if os.path.isfile(source):
        files=[source]
    elif os.path.exists(source):
        files=[source+'/'+i for i in os.listdir(source)]
    
    for counter,file in enumerate(files):
        filedata=readFileToList(file)
        dprint(filedata)
            
        for var in var_dict:
            dprint(var)
            id=file.split('/')[-1].split('.')[0]
            dprint(id)
            table_name=feature_type[:-1]+'_m_'+var['alias']
            dprint(table_name)
            if debug_enabled(): dprint(checkTableNameExists(cur,config,table_name))
            if not checkTableNameExists(cur,config,table_name):
                sql="""CREATE TABLE IF NOT EXISTS "{}".{}
(
    id serial,
    fid INTEGER,
    time timestamp,
    geom geometry({},{}),
    "${}" numeric,
    CONSTRAINT {}_pkey PRIMARY KEY (id));""".format(config['versionName'],table_name,'LineStringZ' if feature_type=='lines' else 'PointZ', srid,var['alias'],table_name) # nosec B608
                dprint(sql)
                cur.execute(sql)
            elif dlg.delete_existing_data.checkState() == checkState() and counter==0:
                sql="""TRUNCATE "{}".{};""".format(config['versionName'],table_name) # nosec B608
                cur.execute(sql)
            elif dlg.delete_existingID_data.checkState() == checkState():
                sql="""DELETE FROM "{}".{} WHERE fid={};""".format(config['versionName'],table_name,id) # nosec B608
                cur.execute(sql)
                
        vars_data={var['colmn']:[] for var in var_dict}
        dprint(vars_data)
        
        # Base datetime: Jan 1 of the simulated year
        base_time = datetime(getDatetimeFromString(loadNetworkSimData(plugin_dir,config)['calc_time_from']).year, 1, 1)
        for i,line in enumerate(filedata):
            if i>0:
                data=line.strip().split()
                for colmn,max_value,min_value in [[i['colmn'],i['max'],i['min']] for i in var_dict]:
                    time=base_time+timedelta(hours=float(data[0]))
                    vars_data[colmn].append([time,clampValue(float(data[colmn]),min_value,max_value)])
                    

        vars_data_np={i:np.array(vars_data[i]) for i in vars_data} 
        dprint(vars_data_np)
        start_time_m=vars_data_np[[i for i in vars_data_np][0]][0][0]
        end_time_m=vars_data_np[[i for i in vars_data_np][0]][-1][0]


        if dlg.checkbox_timestep.checkState() == checkState():
            if debug_enabled(): dprint(dlg.interpolation_dt.text())

            if is_number(dlg.interpolation_dt.text()) and float(dlg.interpolation_dt.text()) > 0:
                if vars_data_np:

                    first_key = list(vars_data_np.keys())[0]

                    # Convert source time to hours since base_time
                    src_time_dict = {}

                    for k in vars_data_np:
                        src_time_dict[k] = np.array([
                            (t[0] - base_time).total_seconds() / 3600
                            for t in vars_data_np[k]
                        ])

                    time_hours = interpolationHours(src_time_dict[first_key][0], src_time_dict[first_key][-1],
                                                    float(dlg.interpolation_dt.text()))

                else:
                    iface.messageBar().pushMessage(
                        tr_msg("Info"), tr_msg("Please select a variable!"), level=MessageInfo
                    )
                    return
            else:
                iface.messageBar().pushMessage(
                    tr_msg("Info"), tr_msg("Please enter a positive interpolation time!"), level=MessageInfo
                )
                return


        # ----------------------------
        # PROCESS EACH VARIABLE
        # ----------------------------

        for var in var_dict:

            key = var['colmn']
            table_name = feature_type[:-1] + '_m_' + var['alias']

            if dlg.checkbox_timestep.checkState() == checkState():

                src_time = src_time_dict[key]
                src_values = np.array([v[1] for v in vars_data_np[key]], dtype=float)

                var_interp = np.interp(time_hours, src_time, src_values)

                time_out = np.datetime64(base_time) + (time_hours * 3600).astype('timedelta64[s]')

            else:
                time_out = np.array([t[0] for t in vars_data_np[key]])
                var_interp = np.array([t[1] for t in vars_data_np[key]], dtype=float)

            dprint(time_out)
            dprint(var_interp)

            sql = 'SELECT geom FROM "{}".{} WHERE id={};'.format(config['versionName'], feature_type, id)# nosec B608
            cur.execute(sql)
            fid_geom = cur.fetchone()

            if fid_geom:
                fid_geom = fid_geom['geom']
            else:
                fid_geom = None

            copy_string_iterator_mData(
                conn,
                var_interp,
                getMaxIdSchema(cur, table_name, config['versionName']) + 1,
                id,
                time_out,
                fid_geom,
                table_name,
                dlg,
                config
            )    
    closeDialog(dlg)
        
def copy_string_iterator_mData(connection, mdata, id_max,fid,time,geom,table_name,dlg,config) -> None:
    with connection.cursor() as cursor:
        mdata_string_iterator = StringIteratorIO((
            '|'.join(map(clean_csv_value, (
                id,
                fid,
                data[0],
                geom,
                data[1]
            ))) + '\n'
            for id,data in enumerate(zip(time,mdata),id_max)
        ))
        cursor.copy_expert("""COPY "{}".{} FROM STDIN WITH (FORMAT csv, DELIMITER '|')""".format(config['versionName'],table_name),mdata_string_iterator)
                

def showOnMap(dlg,main,networkReportDlg=None):
    fd_meterPerNode=float(loadModellingSettings(main.plugin_dir,main.config)['fd_meterPerNode'])
    if int(dlg.lineSegVis.text())==0:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The line segment length for visualization should be greater than 0."), level=MessageInfo)
        return False
    main.worker_showOnMap = WorkerShowOnMap(networkReportDlg=networkReportDlg,dlg_main=main.dlg,config=main.config,plugin_dir=main.plugin_dir,dlg=dlg,vars=None,feature=dlg.feature,layer_name=dlg.layer_name.text(),
        lineSegVis=int(dlg.lineSegVis.text()),simData=dlg.rbtn_simData.isChecked(),enable=True)
            
    main.worker_showOnMap.signals.error.connect(show_error_message)
    main.worker_showOnMap.signals.progress.connect(dlg.update_progress)
    main.worker_showOnMap.signals.status.connect(dlg.update_status)  
    main.worker_showOnMap.signals.finished.connect(dlg.update_finished)
    startWorkers([main.worker_showOnMap],dlg.btn_showOnMap)
        
def getType(dlg):
    if dlg.rbtn_customer.isChecked():
        type='customer'
    elif dlg.rbtn_energy_plant.isChecked():
        type='energy_plant'
    else:
        type=False
    return type

def getFeatureIds(dlg,cur,config):
    networks=[dlg.combo_networks.itemText(i) for i in range(dlg.combo_networks.count()) if dlg.combo_networks.itemChecked(i)]
    type=getType(dlg)
    if networks and type:
        sql="""SELECT id FROM "{}".{}s{} ORDER BY id;""".format(config['versionName'],type,' WHERE network && ARRAY['+','.join(networks)+']')# nosec B608
        cur.execute(sql)
        return [str(i['id']) for i in cur.fetchall()]
    else:
        return []
            
def loadFeatureIds(dlg,cur,config):
    dlg.listWidget_ids.clear()
    ids=getFeatureIds(dlg,cur,config)
    dprint(ids)
    dlg.listWidget_ids.addItems(ids)
        
def addSelectedIDs(dlg):
    """Adds all selected lines to list dlg.listWidget_ids"""
    dprint('add selected lines')
    layer = iface.activeLayer()
    if layer:
        if debug_enabled(): dprint(layer.name())
        if (layer.name()==tr('@default','lines') and dlg.rbtn_lineIds.isChecked() or layer.name()==tr('@default','customers') and dlg.rbtn_customer.isChecked()
                or layer.name()==tr('@default','energy_plants') and dlg.rbtn_energy_plant.isChecked()):
            features = layer.selectedFeatures()
            dprint(features)
            for f in features:
                if debug_enabled(): dprint(f['id'])
                item = QListWidgetItem(str(f['id']))
                item.setFlags(item.flags() | qt_item_flag("ItemIsEditable"))
                dlg.listWidget_ids.addItem(item)

def addID(dlg):
    """Add id to list dlg.listWidget_ids"""
    dprint('add id')
    item = QListWidgetItem('')
    item.setFlags(item.flags() | qt_item_flag("ItemIsEditable"))
    dlg.listWidget_ids.addItem(item)
            
def deleteIDs(dlg):
    listItems=dlg.listWidget_ids.selectedItems()
    if not listItems: return        
    for item in listItems:
        dlg.listWidget_ids.takeItem(dlg.listWidget_ids.row(item))
            
def loadResults(dlg,main):
    submodels=[dlg.combo_submodels.itemText(i) for i in range(dlg.combo_submodels.count()) if dlg.combo_submodels.itemText(i) != tr('@default','check_all_items') and dlg.combo_submodels.itemChecked(i)]
    
    simulatedOutputs=loadSimulatedOutputs(main.config)
    if not simulatedOutputs:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The project version is not yet simulated!"), level=MessageInfo)
        return False
        
    if dlg.checkbox_timestep.checkState() == checkState():
        if not is_number(dlg.interpolation_dt.text()):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter a numerical interpolation time!"), level=MessageInfo)
            return False
        
    if submodels:
        main.worker_loadResults = WorkerLoadResults(config=main.config,plugin_dir=main.plugin_dir,dlg=dlg,submodels=submodels,simulatedOutputs=simulatedOutputs)
        main.worker_loadResults.signals.error.connect(show_error_message)
        main.worker_loadResults.signals.progress.connect(dlg.update_progress)
        main.worker_loadResults.signals.finished.connect(dlg.update_finished)
        startWorkers([main.worker_loadResults],dlg.btn_loadResults)
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please select one or more submodels!"), level=MessageInfo)
  
def runPathReports(dlg,main):
    main.worker_pathReport = WorkerPathReport(config=main.config,plugin_dir=main.plugin_dir,dlg=dlg)
            
    main.worker_pathReport.signals.error.connect(show_error_message)
    main.worker_pathReport.signals.progress.connect(dlg.update_progress)  
    main.worker_pathReport.signals.finished.connect(dlg.update_finished)
    startWorkers([main.worker_pathReport],dlg.btn_ok)
                    
def plotLoadProfiles(dlg,plugin_dir,config,cur):
    simulatedOutputs=loadSimulatedOutputs(config)
    
    if dlg.rbtn_customer.isChecked() or dlg.rbtn_energy_plant.isChecked():
        if simulatedOutputs['power_c']:
            selected_items=dlg.listWidget_ids.selectedItems()
            if selected_items:
                for item in dlg.listWidget_ids.selectedItems():
                    id=item.text()
                    dprint(id)
                    matplotlibPowerPlots(plugin_dir,config,cur,id,feature_type='customer' if dlg.rbtn_customer.isChecked() else 'energy_plant',show_plot=True,save_plot=False,sync_temporalControler=dlg.sync_temporalControler.isChecked())
            else:
                iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please select an item in the list!!"), level=MessageInfo)    
        else:
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The customer`s load is not yet simulated in the current project version!"), level=MessageInfo)
        
    networks=[dlg.combo_networks.itemText(i) for i in range(dlg.combo_networks.count()) if dlg.combo_networks.itemChecked(i)]               
    if simulatedOutputs['heatbalance_system']:
        if dlg.rbtn_heatbalance.isChecked():
            if networks:
                matplotlibBalancePlots(plugin_dir,config,cur,networks,balance_type='heatbalance',show_plot=True,save_plot=False,sync_temporalControler=dlg.sync_temporalControler.isChecked())
            else:
                iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("No network is selected!"), level=MessageInfo)
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The heat balance is not yet simulated in the current project version!"), level=MessageInfo)
    if simulatedOutputs['massbalance_system']:
        if dlg.rbtn_massbalance.isChecked():
            if networks:
                matplotlibBalancePlots(plugin_dir,config,cur,networks,balance_type='massbalance',show_plot=True,save_plot=False,sync_temporalControler=dlg.sync_temporalControler.isChecked())
            else:
                iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("No network is selected!"), level=MessageInfo)
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The mass balance is not yet simulated in the current project version!"), level=MessageInfo)
        
        