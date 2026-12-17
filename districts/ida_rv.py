from qgis.utils import iface
from qgis.PyQt.QtCore import Qt,QThreadPool
from qgis.PyQt.QtWidgets import QListWidgetItem,QFileDialog

import math
import os
import numpy as np
from qgis.PyQt.QtWidgets import QTableWidgetItem
from .load_results import WorkerLoadResults
from .measurement_import import newWorker, problemText
from .path_report import WorkerPathReport
from .utility_functions.compat import MessageInfo
from .utility_functions.dialog import checkState, closeDialog, qt_item_flag, uncheckState
from .utility_functions.files import (
    loadModellingSettings, loadNetworkSimData, loadProjectConfig, loadSimulatedOutputs,
)
from .utility_functions.measurement_prn import (
    aliasProblems, normaliseName, prnFiles, readHeader, selectableNames,
)
from .utility_functions.plots import matplotlibBalancePlots, matplotlibPowerPlots
from .utility_functions.show_on_map import WorkerShowOnMap
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import getDatetimeFromString, is_number
from .utility_functions.workers import show_error_message, startWorkers

from datetime import datetime
from .utility_functions.debug_log import dprint, debug_enabled

def getSourceVars(source):
    """the variables of the first .prn file of a source (the import checks that every file has the selected ones)"""
    files=prnFiles(source)
    return selectableNames(readHeader(files[0])) if files else []
        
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
        if not prnFiles(source):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("There is no .prn file in {}!").format(source), level=MessageInfo)
            return
        for counter,var in enumerate(getSourceVars(source)):
            dlg.tableVars.insertRow(counter)

            chkBoxItem=QTableWidgetItem(var)
            chkBoxItem.setFlags(qt_item_flag("ItemIsUserCheckable") | qt_item_flag("ItemIsEnabled"))
            chkBoxItem.setCheckState(uncheckState())  

            dlg.tableVars.setItem(counter,0,chkBoxItem)
            dlg.tableVars.setItem(counter, 1, QTableWidgetItem(''))
            dlg.tableVars.setItem(counter, 2, QTableWidgetItem(''))
            dlg.tableVars.setItem(counter, 3, QTableWidgetItem(''))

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

def featureType(dlg):
    return 'customers' if dlg.rbtn_customers.isChecked() else ('energy_plants' if dlg.rbtn_plants.isChecked() else 'lines')

def cellText(dlg,row,column):
    item=dlg.tableVars.item(row,column)
    return item.text() if item else ''

def importSettings(dlg):
    """(settings, problems): the dialog as plain values for the worker, and the problems found without reading a file"""
    feature_type=featureType(dlg)
    variables=[{'name':cellText(dlg,i,0),
                'alias':normaliseName(cellText(dlg,i,1)) or cellText(dlg,i,0),
                'min':limitValue(cellText(dlg,i,2)),
                'max':limitValue(cellText(dlg,i,3))}
               for i in range(dlg.tableVars.rowCount()) if dlg.tableVars.item(i,0).checkState() == checkState()]
    problems=[]
    if not variables:
        problems.append(tr_msg("Please select at least one variable!"))
    dt_s=None
    if dlg.checkbox_timestep.checkState() == checkState():
        dt_s=limitValue(dlg.interpolation_dt.text())
        if dt_s is None or dt_s<=0:
            problems.append(tr_msg("Please enter a positive interpolation time!"))
    problems+=[problemText(key,{'name':name}) for key,name in aliasProblems([v['alias'] for v in variables],feature_type)]
    settings={'source':dlg.lineEditSourceName.text().strip(),
              'feature_type':feature_type,
              'variables':variables,
              'dt_s':dt_s,
              'delete_all':dlg.delete_existing_data.checkState() == checkState(),
              'delete_ids':dlg.delete_existingID_data.checkState() == checkState()}
    return settings,problems

def importMeasurementData(dlg,config,plugin_dir):
    """checks the dialog and starts the import worker; True if it was started"""
    if not config.get('versionName'):
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_version_loaded'), level=MessageInfo)
        return False
    settings,problems=importSettings(dlg)
    if problems:
        dlg.show_problems(problems)
        return False
    # read in the main thread: the worker reads no plugin files
    settings['base_time']=datetime(getDatetimeFromString(loadNetworkSimData(plugin_dir,config)['calc_time_from']).year, 1, 1)
    settings['srid']=loadProjectConfig(config)['srid']
    worker=newWorker(config,settings)
    if not worker:
        return False
    worker.signals.progress.connect(dlg.update_progress)
    worker.signals.status.connect(dlg.update_status)
    worker.signals.finished.connect(dlg.update_finished)
    worker.signals.error.connect(show_error_message)
    dlg.worker_import=worker
    dlg.start_import()
    startWorkers([worker],dlg.btn_import)
    return True
                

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
        
        