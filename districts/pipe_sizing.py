from qgis.PyQt.QtCore import QObject, pyqtSlot, pyqtSignal,QRunnable
from qgis.utils import iface
from qgis.PyQt.QtWidgets import QListWidgetItem
from qgis.PyQt import QtCore
from qgis.PyQt.QtCore import Qt,QThreadPool
from qgis.core import Qgis, QgsMessageLog, QgsVectorLayer, QgsDataSourceUri, QgsSymbol, QgsRendererCategory, QgsCategorizedSymbolRenderer, QgsAuthMethodConfig
 
from qgis.core import QgsApplication, QgsEditorWidgetSetup, QgsProject
from .utility_functions.compat import MessageCritical, MessageInfo, MessageWarning
from .utility_functions.db import dbColumnIsNumeric, dbConnect, dropDBTriggers, getMaxId, getPipeBundleTypesDB, getTableAttr, insertDBTriggers
from .utility_functions.ground_collectors import notCollector
from .utility_functions.layer_visualization import removeTempLayers, setLayersHidden
from .utility_functions.protected_lines import networkLineIds, notProtectedCondition, saveProtectedLines
from .utility_functions.topology import saveTempTables
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import checkListNumbers, isFloat, isNumber, refreshMap
from .utility_functions.workers import APISignals, runInMainThread
from .utility_functions.zeta import updateJunctionZeta
from .GenerateNetworkTopology import WorkerGenerateNetworkTopology 

import json
import os

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
import numpy as np
import math
from scipy.optimize import fsolve,leastsq
import psycopg2.extras
import traceback
from .utility_functions.debug_log import dprint, debug_enabled

 
def loadPipes(config,cur,dlg):
    # no carrier of a twin pipe: the sizing builds new bundles with single pipe positions, a twin needs its casing geometry
    sql="""SELECT id, name, innerpipediameter FROM pipes WHERE casing_construction_id IS NULL ORDER BY innerpipediameter;"""
    cur.execute(sql)
    for pipe in cur.fetchall():
        name = str(pipe['id'])+':'+pipe['name']

        dlg.pipes_list.append(name)
        dlg.pipes[name]= [pipe['id'],float(pipe['innerpipediameter'])]

def solvePipeSize(z,dp,epsilon,rho,Re,mdot):
    f = z[0]
    di= z[1]
    vel= z[2]

    F = np.empty((3))
    F[0] = 1.14+2*math.log(di/epsilon,10)-2*math.log(1+9.3/((Re) * epsilon/di*f**0.5),10) - 1/f**0.5
    F[1] = (8*f/(math.pi**2*rho*dp))**0.2*(mdot)**0.4 - di #per m pipe
    F[2] = 4* mdot / (math.pi*di**2*rho) - vel  

    return F
    
def setEnergyColLines(cur,version,network,energy_columns,main_plant_id):
    """Update the number of customers and the peak power of each line, which are supplied by the main plant"""
    # two circuits may share a load column; a repeated column makes the SQL ambiguous
    energy_columns=list(dict.fromkeys(energy_columns))
    dprint(energy_columns)
    sql='\n'.join(["""DO $$
BEGIN
   IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                  WHERE table_schema = 'temp' 
                    AND table_name = 'lines' 
                    AND column_name = '{}') THEN
      ALTER TABLE temp.lines ADD COLUMN "{}" numeric;
   END IF;
END $$;""".format(i,i) for i in energy_columns+['no_customer']]) # nosec B608
    dprint(sql)
    cur.execute(sql)
    
    sql="""UPDATE temp.lines l 
    SET no_customer=a.no_customer{}
    FROM (
        SELECT l.id AS lid,{} count(c.id) AS no_customer
            FROM pgr_dijkstra(
                'SELECT id,source, target, length_m*costs_eur7m AS cost FROM temp.streets_help',
                (SELECT sth_v.id FROM temp.streets_help_vertices_pgr sth_v, temp.energy_plants ep WHERE {} = ANY(ep.network) AND ep.id={} AND ST_dWithIn(sth_v.the_geom,ep.geom,0.01)), 
                (SELECT ARRAY_AGG(sth_v.id) FROM temp.streets_help_vertices_pgr sth_v, temp.customers c WHERE {} = ANY(c.network) AND ST_dWithIn(sth_v.the_geom,c.geom,0.01)),
                directed := false) di,
                temp.customers c, temp.streets_help_vertices_pgr sth_v,temp.streets_help sth, temp.lines l
            WHERE ST_dWithIn(sth_v.the_geom,c.geom,0.01) AND sth_v.id=di.end_vid AND edge>0 AND sth.id=di.edge AND sth.id=l.id
            GROUP BY lid) a
    WHERE a.lid=l.id;""".format(''.join([',\n        "{}"=a."{}"'.format(i,i) for i in energy_columns]),''.join(['sum(c."{}") AS "{}", '.format(i,i) for i in energy_columns]),network,main_plant_id,network) # nosec B608
    dprint(sql)
    cur.execute(sql)    

def getPipeDiameter(cur,id):
    sql="SELECT innerpipediameter FROM pipes WHERE id={};".format(id) # nosec B608
    cur.execute(sql)
    return float(cur.fetchone()['innerpipediameter'])

class WorkerPipeSizing(QRunnable):
    """Worker thread
    Inherits from QRunnable to handle worker thread setup, signals and wrap-up."""
    def __init__(self,*args,**kwargs):
        super().__init__()
        self.args=args
        dprint(args)
        self.signals=APISignals()
        self.cur=kwargs['cur']
        self.config=kwargs['config']
        self.dlg=kwargs['dlg']
        self.network=kwargs['network']
        self.plugin_dir=kwargs['plugin_dir']
        self.dp=kwargs['dp']
        self.epsilon=kwargs['epsilon']
        self.rho=kwargs['rho']
        self.cp=kwargs['cp']
        self.kin_viscosity=kwargs['kin_viscosity']
        self.ambient=kwargs['ambient']
        self.pipe_bundles=kwargs['pipe_bundles']
        self.protected=kwargs.get('protected') or []

    @pyqtSlot()
    def run(self):
        try:
            dprint('***Start Worker pipe sizing***')
            self.signals.progress.emit(1)
            energy_columns=[self.dlg.table_circuits.cellWidget(i, 5).currentText() for i in range(self.dlg.table_circuits.rowCount())]
            # protected lines keep the pipe bundle they have (copied into temp.lines, also through the topology)
            not_protected=notProtectedCondition('l',self.config['versionName'],self.protected)
            if self.dlg.rbtn_customers.isChecked():
                setEnergyColLines(self.cur,self.config['versionName'],self.network,energy_columns,self.dlg.combo_main_plants.currentText())
                self.signals.progress.emit(2)
                sql="""SELECT l.id,{} l.no_customer FROM temp.lines l WHERE  l.network = {} AND {} AND {} ORDER BY l.id;""".format(''.join(['l."{}", '.format(i) for i in energy_columns]),self.network,notCollector('l'),not_protected) # nosec B608
            else:
                sql="""SELECT l.id,{} {} AS no_customer FROM temp.lines l WHERE l.network = {} AND {} AND {} ORDER BY l.id;""".format( # nosec B608
                    ''.join(['l."{}", '.format(i) for i in energy_columns]),'l.'+self.dlg.combo_simultaneity.currentText() if self.dlg.checkBoxSimultaneity.isChecked() and self.dlg.rbtn_lines.isChecked() else 1,self.network,notCollector('l'),not_protected) # nosec B608

            self.signals.progress.emit(3)
            self.cur.execute(sql)
            lines=self.cur.fetchall()
            sql_lines=""
            new_pipe_bundles=[]
            self.signals.progress.emit(4)
            pipe_boundary_dict={} #{seq: [[col_name,dT,T]]}
            seq_pipes_dict={}
            for i in range(self.dlg.table_circuits.rowCount()):
                try:
                    pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,0).currentText()]=pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,0).currentText()]+[[self.dlg.table_circuits.cellWidget(i,5).currentText(),abs(float(self.dlg.table_circuits.item(i,1).text())-float(self.dlg.table_circuits.item(i,4).text())),float(self.dlg.table_circuits.item(i,1).text())]]
                except Exception:
                    pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,0).currentText()]=[[self.dlg.table_circuits.cellWidget(i,5).currentText(),abs(float(self.dlg.table_circuits.item(i,1).text())-float(self.dlg.table_circuits.item(i,4).text())),float(self.dlg.table_circuits.item(i,1).text())]]
                try:
                    pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,3).currentText()]=pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,3).currentText()]+[[self.dlg.table_circuits.cellWidget(i,5).currentText(),abs(float(self.dlg.table_circuits.item(i,1).text())-float(self.dlg.table_circuits.item(i,4).text())),float(self.dlg.table_circuits.item(i,4).text())]]
                except Exception:
                    pipe_boundary_dict[self.dlg.table_circuits.cellWidget(i,3).currentText()]=[[self.dlg.table_circuits.cellWidget(i,5).currentText(),abs(float(self.dlg.table_circuits.item(i,1).text())-float(self.dlg.table_circuits.item(i,4).text())),float(self.dlg.table_circuits.item(i,4).text())]]
            pipe_boundary_dict=dict(sorted(pipe_boundary_dict.items()))
            dprint(pipe_boundary_dict)
            
            for i in range(self.dlg.table_sequences.rowCount()):
                #get checked pipes from list
                dropDown=self.dlg.table_sequences.cellWidget(i,1)
                pipes=[int(dropDown.itemText(i).split(':')[0].split('(')[0]) for i in range(dropDown.count()) if dropDown.itemText(i) != tr('@default','check_all_items') and dropDown.itemChecked(i)]
                dprint(pipes)
                seq_pipes_dict[int(self.dlg.table_sequences.item(i,0).text())]=[[id,getPipeDiameter(self.cur,id)] for id in pipes]
            dprint(seq_pipes_dict)
            seq_pipes_dict = {
                k: sorted(v, key=lambda x: x[1])
                for k, v in seq_pipes_dict.items()
            }
            dprint(seq_pipes_dict)
            
            self.signals.progress.emit(5)        
            for counter,line in enumerate(lines,1):
                if debug_enabled(): dprint('line id: '+str(line['id']))
                dprint(line)
                pipe_bundle=[]
                Re=100000
                if self.dlg.checkBoxSimultaneity.isChecked() and line['no_customer']:
                        simulaneity=0.55*1.01**((float(line['no_customer'])-1)*-1)+0.45
                else:
                    simulaneity=1
                dprint(simulaneity)
                zGuess = np.array([0.02,0.075,2])

                i=1
                for pipe_boundary in pipe_boundary_dict:
                    try:
                        dprint(pipe_boundary)
                        if debug_enabled(): dprint([simulaneity*float(line[i[0]])/(self.cp*i[1]) for i in pipe_boundary_dict[pipe_boundary]])
                        mdot_pipe=sum([simulaneity*float(line[i[0]])/(self.cp*i[1]) for i in pipe_boundary_dict[pipe_boundary]])
                        dprint(mdot_pipe)

                        if not self.kin_viscosity:
                            self.kin_viscosity=sum([1/((0.1*(273.15+i[2])**2-34.335*(273.15+i[2])+2472)*self.rho) for i in pipe_boundary_dict[pipe_boundary]])/len(pipe_boundary_dict[pipe_boundary])
                            dprint(self.kin_viscosity)
                        Re_old=0
                        while abs(Re-Re_old)>100:
                            z = fsolve(lambda zGuess: solvePipeSize(zGuess,self.dp,self.epsilon,self.rho,Re,mdot_pipe),zGuess) #z[0]--> f; z[1]--> di; z[2]--> vel 
                            Re_old=Re
                            Re=z[2]*z[1]/self.kin_viscosity
                            zGuess = np.array([z[0],z[1],z[2]])
                            
                        dprint(z)
                        #take next bigger inner pipe diamater of DB (pipes)
                        pipe=[pipe for pipe in seq_pipes_dict[int(pipe_boundary)] if  pipe[1] > z[1]]
                        if pipe:
                            pipe_bundle.append([i,pipe[0][0],int(self.ambient)])
                        else:
                            self.signals.error.emit(tr_msg("No proper pipe available for line ID = {} with inner diameter: ").format(line['id'])+str(z[1]))
                            self.signals.finished.emit('failed')
                            return False
                        i+=1
                    except Exception:
                        self.signals.error.emit(tr_msg("Load value is not set for line ID = {} and is therefore omitted in sizing process.").format(line['id']))
                dprint(pipe_bundle)  
                
                #check if pipe bundle type already exists in DB otherwise add to DB
                bundle_type_id,new_pipe_bundles=addMissingPipeBundleType(self.cur,self.pipe_bundles,pipe_bundle,new_pipe_bundles)
                
                #assign selected pipe bundle type to line
                sql_lines+="UPDATE temp.lines SET pipe_bundle_type_id = {} WHERE id={};\n".format(bundle_type_id, line['id']) # nosec B608
                #if counter % 25 == 0:
                self.signals.progress.emit(int(5+counter/len(lines)*85))
                
            self.signals.progress.emit(90)
            dprint(sql_lines)
            if sql_lines:
                self.cur.execute(sql_lines)
            
            #show table temp.lines
            self.signals.progress.emit(95)
            runInMainThread(showLinesTempTable,'temp',self.config,self.plugin_dir)
            
            self.dlg.new_pipe_bundles=new_pipe_bundles
            self.signals.progress.emit(100)
        except Exception:
            QgsMessageLog.logMessage(
                traceback.format_exc(),
                "Districts",
                MessageCritical
            )
        self.signals.finished.emit('finished')
 
def checkPipeSizingInput(dlg):
    #check number of liquid circuits > 0
    #check for each circuit
        #check return sequence != supply sequence
        #check Tsup number
        #check Tret number
        #check Tsup != Tret
        #check if at least 1 pipe is selected
    table_circuits=dlg.table_circuits
    rowcount_circuits=table_circuits.rowCount()
    if rowcount_circuits==0:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please add at least one liquid circuit!"), level=MessageInfo)
        return False
    for row in range(rowcount_circuits):
        if table_circuits.cellWidget(row,0).currentText()==table_circuits.cellWidget(row,3).currentText():
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Return must be differ from supply!"), level=MessageInfo)
            return False
        if not isNumber(table_circuits.item(row,1).text()):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter a number as supply temperature!"), level=MessageInfo)
            return False
        if not isNumber(table_circuits.item(row,4).text()):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter a number as return temperature!"), level=MessageInfo)
            return False
        if table_circuits.item(row,1).text() == table_circuits.item(row,4).text():
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Supply temperature must be differ from return temperature!"), level=MessageInfo)
            return False
            
    table_sequences=dlg.table_sequences
    rowcount_sequences=table_sequences.rowCount()        
    for row in range(rowcount_sequences):
        checkedItems=table_sequences.cellWidget(row,1).getCheckItems()
        if len(checkedItems)==0:
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please select at least one pipe!"), level=MessageInfo)
            return False
    return True
    
SIZING_STATE_FILE = 'pipe_sizing.json'


def sizingStatePath(config):
    return os.path.join(config['pathProjects'] + config['projectName'], 'versions', config['versionName'], SIZING_STATE_FILE)


def loadSizingState(config):
    """the circuits remembered for the version (OpenSpec ai-modelling-jobs J7), None without"""
    try:
        with open(sizingStatePath(config), encoding='utf-8') as f:
            state = json.load(f)
        return state if state.get('circuits') else None
    except (OSError, ValueError, AttributeError):
        return None


def saveSizingState(config, dlg):
    path = sizingStatePath(config)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(dlg.sizingState(), f, indent=1)
    except OSError as e:
        dprint('pipe sizing state not saved: {}'.format(e))


def restoreSizingState(config, dlg):
    state = loadSizingState(config)
    if state:
        dlg.applySizingState(state)


def startPipeSizing(config,dlg,plugin_dir):
    """Start pipe sizing"""
    dprint('Start pipe sizing')
    if not checkPipeSizingInput(dlg):
        return
    saveSizingState(config, dlg)
    conn=dbConnect(config,True)
    if conn:
        cur=conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
        
        #get networks
        network=dlg.combo_network_models.currentText()                    
        dprint(network)
        
        #get pipe bundle in DB
        pipe_bundles=getPipeBundleTypesDB(cur)
        dprint(pipe_bundles)
        
        dp=dlg.dp.text()
        epsilon=dlg.epsilon.text()
        rho=dlg.rho.text()
        cp=dlg.cp.text()
        ambient=dlg.ambient.text()
        
        if checkListNumbers([dp,epsilon,rho,cp,ambient]) and (dbColumnIsNumeric(cur,config['versionName'],'lines',dlg.combo_simultaneity.currentText()) if dlg.checkBoxSimultaneity.isChecked() and dlg.rbtn_lines.isChecked() else True) and all([isNumber(dlg.table_circuits.item(i,1).text()) and isNumber(dlg.table_circuits.item(i,4).text()) for i in range(dlg.table_circuits.rowCount())]):
            dp=float(dp) #pipe
            epsilon=float(epsilon)
            rho=float(rho)
            cp=float(cp)
        else:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Please check your inputs! Only values are valid."), level=MessageCritical)
            return False
            
        for i in range(dlg.table_circuits.rowCount()): 
            if dlg.table_circuits.cellWidget(i,0).currentText()==dlg.table_circuits.cellWidget(i,3).currentText():
                iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Supply and return pipe could not be the same: sequence={}!").format(i+1), level=MessageCritical)
                return False
            
        kin_viscosity=0
        if dlg.kin_viscosity.text():
            kin_viscosity=dlg.kin_viscosity.text()
            if isFloat(kin_viscosity):
                kin_viscosity=float(kin_viscosity)
            else:
                iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("The kinematic viscosity is not a number."), level=MessageCritical)

        protected, invalid = dlg.protected_lines.entries()
        if invalid:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg('Protected lines: not a line ID: {}').format(', '.join(invalid)), level=MessageCritical)
            return False
        try:
            saveProtectedLines(config, protected)
        except OSError as e:
            iface.messageBar().pushMessage(tr_msg("Warning"), tr_msg('The protected lines could not be saved: ') + str(e), level=MessageWarning)
        # the list is shared by all networks of the version
        foreign = [lid for lid in protected if lid not in networkLineIds(cur, config, network)]
        if foreign:
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg('Protected lines not in network {}, not protected in this run: {}').format(
                network, ', '.join(str(lid) for lid in foreign)), level=MessageInfo)
        dlg.sized_protected=[lid for lid in protected if lid not in foreign]

        #write pipes into temp.lines table
        sql="""DROP TABLE IF EXISTS temp.lines;
CREATE TABLE temp.lines (
    like "{}".lines
    including defaults
    including constraints
    including indexes
);
INSERT INTO temp.lines SELECT * FROM "{}".lines ORDER BY id;""".format(config['versionName'],config['versionName']) # nosec B608
        dprint(sql)
        cur.execute(sql)

        #remember sized network and mode for saving the results
        dlg.sized_network=network
        dlg.sized_with_topology=dlg.rbtn_customers.isChecked()
        dlg.sized_calc_junction_zeta=dlg.check_calc_junction_zeta.isChecked()
        dlg.sized_junction_zeta_values=dlg.junction_zeta.values()

        dlg.process_running=True
        if dlg.rbtn_customers.isChecked():
            #create topology: add peak power columns (and) number of customers if consider simulaneity
            if not dlg.execute([network]):
                dlg.process_running=False
                return False
            dlg.worker.signals.finished.connect(lambda: dlg.doSizing(cur,config,dlg,network,plugin_dir,dp,epsilon,rho,cp,kin_viscosity,ambient,pipe_bundles))
        else:
            dlg.doSizing(cur,config,dlg,network,plugin_dir,dp,epsilon,rho,cp,kin_viscosity,ambient,pipe_bundles)  

def showLinesTempTable(version,config,plugin_dir):
    removeTempLayers()
    
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)
    username=auth_cfg.config('username')
    password=auth_cfg.config('password')
    #deactivate version.lines
    layerTreeRoot = QgsProject.instance().layerTreeRoot()  
    if QgsProject.instance().mapLayersByName(tr('@default','lines')):
        vlayer= QgsProject.instance().mapLayersByName(tr('@default','lines'))[0]
        layerTreeRoot.findLayer(vlayer).setItemVisibilityChecked(False)
    
    #render temp.lines
    uri = QgsDataSourceUri()
    uri.setConnection(config['host'], config['port'], config['projectName'], username, password)    
    vlayerName='lines'
    categories=[tr('@default','unkown'),tr('@default','service_pipe'),tr('@default','distribution_pipe'),tr('@default','transmission_pipe'),tr('@default','station_pipe'),tr('@default','customer_pipe')]
    ids=['0','1','2','3','5','6']

    uri.setDataSource(version, vlayerName, "geom")
    if version =='temp':
        vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName)+' temp.', "postgres")
    else:
        vlayer = QgsVectorLayer(uri.uri(False), tr('@default',vlayerName), "postgres")
    QgsProject.instance().addMapLayer(vlayer)  
    if debug_enabled(): dprint(vlayerName[:-1] + '_types')
    target_layer = QgsProject.instance().mapLayersByName(vlayerName[:-1] + '_types')
    if target_layer:
        target_layer=target_layer[0]
    else:
        uri.setDataSource("public", 'line_types', "")
        target_layer = QgsVectorLayer(uri.uri(False), 'line_types', "postgres")
        QgsProject.instance().addMapLayer(target_layer)
        setLayersHidden(['line_types']) 
    config = {'AllowMulti': False,
              'AllowNull': True,
              'FilterExpression': '',
              'Key': 'id',
              'Layer': target_layer.id(),
              'NofColumns': 1,
              'OrderByValue': False,
              'UseCompleter': False,
              'Value': 'type'}
    widget_setup = QgsEditorWidgetSetup('ValueRelation',config)
    fields=vlayer.fields()
    field_idx = fields.indexOf('type')
    vlayer.setEditorWidgetSetup(field_idx, widget_setup)   

    categorized_renderer = QgsCategorizedSymbolRenderer()            
    categorized_renderer.setClassAttribute('type') 
    for category,id in zip(categories,ids):      
        dprint(vlayerName)
        dprint(vlayer)
        symbol=QgsSymbol.defaultSymbol(vlayer.geometryType())
        symbol.setWidth(0.75) 
            
        cat = QgsRendererCategory(id, symbol, category)
        categorized_renderer.addCategory(cat)       
    vlayer.setRenderer(categorized_renderer)
    
def addMissingPipeBundleType(cur,pipe_bundles,conn_type_pipes,new_pipe_bundles):
    dprint(pipe_bundles)
    
    if debug_enabled(): dprint([True for i in pipe_bundles if pipe_bundles[i]==conn_type_pipes])
    bundle_type_id=[i for i in pipe_bundles if pipe_bundles[i]==conn_type_pipes]
    if bundle_type_id:
        bundle_type_id=bundle_type_id[0]
    else:
        dprint('*****--*****Add bundle*****---****')
        bundle_type_id=getMaxId(cur,'pipe_bundle_types')+1
        bundle_pipes_max_id=getMaxId(cur,'bundle_pipes')+1
        pipe_bundles[bundle_type_id]=conn_type_pipes

        #Add to pipe bundle types
        sql="""INSERT INTO pipe_bundle_types (id,description) VALUES ({},'pipes: {}');\n""".format(bundle_type_id,','.join(str(i[1]) for i in conn_type_pipes)) # nosec B608
        new_pipe_bundles.append(bundle_type_id)
        
        #Add to bundle_pipes
        for pipe in conn_type_pipes:
            x=0.5*((2*pipe[0]-1-pipe[0])/2)
            sql+="""INSERT INTO bundle_pipes (id,pipe_bundle_type_id,sequence,pipe_id,x,y,ambient) VALUES ({},{},{},{},{},{},{});\n""".format(# nosec B608
                bundle_pipes_max_id,bundle_type_id,pipe[0],pipe[1],x,1,pipe[2]) # nosec B608
            bundle_pipes_max_id+=1
        dprint(sql)
        cur.execute(sql)
    return bundle_type_id, new_pipe_bundles
    
def savePipeSizingResults(config,conn,dlg):
    """save pipe sizing results"""
    dprint('save pipe sizing results')
    cur=conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)

    
    network=getattr(dlg,'sized_network',dlg.combo_network_models.currentText())
    with_topology=getattr(dlg,'sized_with_topology',dlg.rbtn_customers.isChecked())

    #remove added load columns in temp.lines
    if with_topology:
        energy_columns=[dlg.table_circuits.cellWidget(i, 5).currentText() for i in range(dlg.table_circuits.rowCount())]+['no_customer']
        table_columns=getTableAttr(cur,config,'line')
        energy_columns = [col for col in energy_columns if col not in table_columns]
        dprint(energy_columns)
        sql='\n'.join(["""DO $$
BEGIN
   IF EXISTS (SELECT 1 FROM information_schema.columns 
                  WHERE table_schema = 'temp' 
                    AND table_name = 'lines' 
                    AND column_name = '{}') THEN
      ALTER TABLE temp.lines DROP COLUMN "{}";
   END IF;
END $$;""".format(i,i) for i in energy_columns]) # nosec B608
        dprint(sql)
        cur.execute(sql)
        #topology was regenerated for the sized network only -> replace only this network, keep all others
        saveTempTables(cur,config,[network])
    else:
        #temp.lines is a copy of all lines -> only write back the sized pipe bundles (other temp tables are not part of the sizing)
        sql="""UPDATE "{}".lines l SET pipe_bundle_type_id=t.pipe_bundle_type_id FROM temp.lines t WHERE t.id=l.id AND t.network={};""".format(config['versionName'],network) # nosec B608
        dropDBTriggers(cur,config) #child versions are not updated
        cur.execute(sql)
        insertDBTriggers(cur,config)
        removeTempLayers()

    #zeta values of the junctions with the sized pipe diameters
    if getattr(dlg,'sized_calc_junction_zeta',dlg.check_calc_junction_zeta.isChecked()):
        dropDBTriggers(cur,config) #child versions are not updated
        updateJunctionZeta(cur,config['versionName'],network,
                           getattr(dlg,'sized_junction_zeta_values',None) or dlg.junction_zeta.values())
        insertDBTriggers(cur,config)

    dlg.new_pipe_bundles=[]
    
    removeTempLayers()
    
    layerTreeRoot = QgsProject.instance().layerTreeRoot()  
    iface.mapCanvas().snappingUtils().setIndexingStrategy(iface.mapCanvas().snappingUtils().IndexingStrategy.IndexExtent)
    vlayer= QgsProject.instance().mapLayersByName(tr('@default','lines'))
    if vlayer:
        vlayer=vlayer[0]
        layerTreeRoot.findLayer(vlayer).setItemVisibilityChecked(True)
        vlayer.emitDataChanged()
    refreshMap()
    
    
def rejectPipeSizingResults(config,conn,dlg):
    """reject pipe sizing results"""
    dprint('reject pipe sizing results')
    removeTempLayers()
    
    cur=conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
    layerTreeRoot = QgsProject.instance().layerTreeRoot()  
    if QgsProject.instance().mapLayersByName(tr('@default','lines')):
        vlayer= QgsProject.instance().mapLayersByName(tr('@default','lines'))[0]
        layerTreeRoot.findLayer(vlayer).setItemVisibilityChecked(True)
    
    #remove new pipe bundles from DB
    dprint(dlg.new_pipe_bundles)
    sql=""
    for bundle_id in dlg.new_pipe_bundles:
        sql+="""DELETE FROM bundle_pipes WHERE pipe_bundle_type_id={};""".format(bundle_id) # nosec B608
        sql+="""DELETE FROM pipe_bundle_types WHERE id={};""".format(bundle_id) # nosec B608
    if sql:    
        cur.execute(sql)
    
                