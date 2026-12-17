from qgis.PyQt.QtWidgets import QTableWidgetItem, QComboBox, QCheckBox
from qgis.PyQt.QtCore import Qt, QThreadPool
from qgis.core import Qgis, QgsMessageLog
from qgis.utils import iface

import os
import shutil
import zipfile
from pathlib import Path
from .update_boundaries import updateTemplateBoundaryValues
from .utility_functions.compat import MessageCritical, MessageInfo
from .utility_functions.db import (
    MATERIAL_MECHANICAL_COLUMNS, PIPE_SERIES_COLUMNS, PIPE_TWIN_COLUMNS, delIfNotInDBIds, deleteOrphanSubRows, ensureMaterialMechanicalColumns, ensurePipeSeriesTables, ensurePipeTwinColumns, getClimateData,
    getDropDownItems, getMaxId, getMaxTableValue, materialInsertSql, materialMechanicalSelect, pipeSeriesNames, pipeTwinSelect, rowCountDB, setSeqIdToMax,
)
from .utility_functions.economic_data import BUNDLE_COST_COLUMNS, SURFACES
from .utility_functions.dialog import (
    TableDialog, addTableRowTrace, checkIDADistrictsInstallation, closeDialog, copyTableRow,
    deleteTableRowTrace, getMaxTableId, get_item_flag, qt_item_flag,
)
from .utility_functions.files import (
    copyFile, copyFileReplaceStr, createDir, districtsModelerTempDir, loadModellingSettings,
    moveFileReplaceStr, readFileToString, writeModellingSettings, writeToFile,
)
from .utility_functions.climate_macro import climateColumns, writeClimateMacro
from .utility_functions.ground_collectors import exportCollectors, importCollectors
from .ida_ph import loadVersionLayers
from .utility_functions.layer_visualization import setupFeatureLayerDialog
from .utility_functions.sensor_signals import copyTemplateSensors, templatesensorSignals
from .utility_functions.topology import getConnsValues, getTemplatesByConnBundleType, getTemplatesByConnType
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import (
    checkSpecialCharacters, copy_tree_filter_extensions_and_folders, extract_zip_long_path, getTypeIdByName, isFloat,
    isNumber, long_path, rmtree_long_path, strToDict,
)
from .utility_functions.workers import WorkerOpenModelCmd, show_error_message
from .utility_functions.templateFiles import ExchangeConntypeFiles,WriteTemplateFiles, RenameTemplateFiles
from .utility_functions.invoke import CopyTemplateFiles

import traceback
import re
import pandas as pd
import numpy as np
from .utility_functions.debug_log import dprint, debug_enabled

def sqlInsertQuery(dlg,table,row,db_table):
    return """INSERT INTO {} ({}) VALUES ({});""".format(  # nosec B608
                db_table, # nosec B608
                ','.join(dlg.table_columns[table][2:]), # nosec B608
                ','.join([table.item(row,col).data(Qt.ItemDataRole.UserRole).replace('None','NULL')  # nosec B608
                            if isNumber(table.item(row,col).data(Qt.ItemDataRole.UserRole)) or table.item(row,col).data(Qt.ItemDataRole.UserRole) in ('True','False','None') else  # nosec B608
                        f"'{table.item(row,col).data(Qt.ItemDataRole.UserRole)}'"  # nosec B608
                            for col in range(2,table.columnCount())])) # nosec B608

def withoutBundleCostColumns(statement):
    """INSERT of a pipe bundle exported from an older project without invest_costs and operation_costs (removed)."""
    m=re.match(r"\s*INSERT INTO pipe_bundle_types \(([^)]*)\) VALUES \((.*)\);\s*$",statement,re.S)
    if not m:
        return statement
    columns=[c.strip() for c in m.group(1).split(',')]
    if not set(columns)&set(BUNDLE_COST_COLUMNS):
        return statement
    rest,values=m.group(2),[]
    for n in range(len(columns)):
        if n==len(columns)-1:
            values.append(rest.strip())
            break
        # a quoted value may contain commas (quotes doubled)
        v=re.match(r"\s*('(?:[^']|'')*'|[^,]*)\s*,(.*)$",rest,re.S)
        if v is None:
            return statement
        values.append(v.group(1).strip())
        rest=v.group(2)
    kept=[(c,val) for c,val in zip(columns,values) if c not in BUNDLE_COST_COLUMNS]
    return "INSERT INTO pipe_bundle_types ({}) VALUES ({});".format(','.join(c for c,_ in kept),','.join(val for _,val in kept)) # nosec B608

def pipeInsertSql(i):
    """INSERT of a pipe of the resource export; the ids of its construction and of the casing of a twin pipe are placeholders
    replaced by the ids of the imported constructions."""
    casing=i.get('casing_construction_id')
    bend=i.get('min_bend_radius_m')
    return "INSERT INTO pipes (name,innerpipediameter,piperoughnessfactor,pipe_construction_id,costs,description,series,casing_construction_id,min_bend_radius_m) VALUES ('{}',{},{},$pipe_construction_id$,{},'{}',{},{},{});".format( # nosec B608
        i['pipe_name'] if i['pipe_name'] else '',i['innerpipediameter'],i['piperoughnessfactor'],i['costs'] if i['costs'] else 'NULL',i['pipe_description'] if i['pipe_description'] else '',
        "'{}'".format(i['series'].replace("'","''")) if i.get('series') else 'NULL','NULL' if casing is None else '$casing_construction_id:{}$'.format(casing),
        'NULL' if bend is None else bend)

def _sqlValue(value):
    if value is None:
        return 'NULL'
    if isinstance(value,str):
        return "'{}'".format(value.replace("'","''"))
    return str(value)

def exportPipeSeries(cur,export_dict):
    """The series of the exported pipes with their pressure ratings: export_dict['pipe_series'] {name: INSERT},
    export_dict['pipe_series_pressure_ratings'] {name: [INSERT with $series_id$]} (nothing from a project without series)."""
    export_dict.setdefault('pipe_series',{})
    export_dict.setdefault('pipe_series_pressure_ratings',{})
    if not export_dict['pipes']:
        return
    cur.execute("""SELECT count(*) AS n FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('pipe_series','pipe_series_pressure_ratings');""")
    if cur.fetchone()['n']<2:
        return
    cur.execute("""SELECT s.id, {} FROM public.pipe_series s WHERE s.name IN (SELECT p.series FROM public.pipes p WHERE p.id IN ({})) ORDER BY s.id;""".format( # nosec B608
        ','.join('s.'+col for col in PIPE_SERIES_COLUMNS),','.join(str(int(i)) for i in export_dict['pipes'])))
    for row in cur.fetchall():
        export_dict['pipe_series'][row['name']]="INSERT INTO pipe_series ({}) VALUES ({});".format(','.join(PIPE_SERIES_COLUMNS),','.join(_sqlValue(row[col]) for col in PIPE_SERIES_COLUMNS)) # nosec B608
        cur.execute("""SELECT years, temperature_c, pressure_bar FROM public.pipe_series_pressure_ratings WHERE series_id = %s ORDER BY years, temperature_c;""",(row['id'],))
        export_dict['pipe_series_pressure_ratings'][row['name']]=["INSERT INTO pipe_series_pressure_ratings (series_id,years,temperature_c,pressure_bar) VALUES ($series_id$,{},{},{});".format( # nosec B608
            _sqlValue(r['years']),_sqlValue(r['temperature_c']),_sqlValue(r['pressure_bar'])) for r in cur.fetchall()]

def pipeSeriesImportSql(cur,import_dict):
    """SQL creating the imported series the project does not have, with their ratings; a series of the same name is kept
    unchanged. Exports of older versions have no series."""
    ensurePipeSeriesTables(cur)
    # the table dialogs insert explicit ids without advancing the sequences
    setSeqIdToMax('pipe_series_id_seq','pipe_series','id',cur)
    setSeqIdToMax('pipe_series_pressure_ratings_id_seq','pipe_series_pressure_ratings','id',cur)
    existing=set(pipeSeriesNames(cur).values())
    sql=''
    for name,insert in import_dict.get('pipe_series',{}).items():
        if name in existing:
            continue
        sql+=insert
        series_id="(SELECT id FROM public.pipe_series WHERE name = {})".format(_sqlValue(name))
        sql+=''.join(i.replace('$series_id$',series_id) for i in import_dict.get('pipe_series_pressure_ratings',{}).get(name,[]))
    return sql

def exportCasingConstructions(cur,export_dict,rows):
    """The casing constructions of the twin pipes in rows are exported with their layers and materials."""
    ids={str(i['casing_construction_id']) for i in rows if i.get('casing_construction_id') is not None}-set(export_dict['pipe_constructions'].keys())
    if not ids:
        return
    cur.execute("""SELECT c.id AS pipe_construction_id, c.name AS construction_name, l.materialid, l.thickness, l.sequence,
    m.name AS material_name, m.thermal_conductivity_w7mkelvin, m.specific_heat_j7kgkelvin, m.density_kg7m3, {}
    FROM pipe_constructions c, pipe_layers l, materials m
    WHERE c.id IN ({}) AND l.pipe_construction_id=c.id AND m.id=l.materialid
    ORDER BY c.id, l.sequence;""".format(materialMechanicalSelect(cur),','.join(sorted(ids)))) # nosec B608
    for i in cur.fetchall():
        cid=str(i['pipe_construction_id'])
        export_dict['pipe_constructions'].setdefault(cid,"INSERT INTO pipe_constructions (name) VALUES ('{}');".format(i['construction_name'] if i['construction_name'] else '')) # nosec B608
        export_dict['pipe_layers'].setdefault(cid,{})[str(i['materialid'])]='INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['sequence']) # nosec B608
        export_dict['materials'].setdefault(str(i['materialid']),materialInsertSql(i,'material_name'))

def importResources(dlg,main,import_all=False):
    dprint('importResources')
    
    if dlg.rbtn_file.isChecked():
        file=dlg.lineEditFileName.text()
        dprint(file)
        
        if zipfile.is_zipfile(file):
            dprint("Valid ZIP file")
            name = Path(file).stem
            #unzip
            temp_folder=districtsModelerTempDir()
            src_dir=temp_folder
            if os.path.exists(temp_folder+name):
                rmtree_long_path(temp_folder+name)
            createDir(temp_folder,name)
            temp_folder+=name+'\\'
            
            extract_zip_long_path(file, temp_folder)
    else:
        temp_folder=exportResources(dlg,dlg.cur,dlg.config,dlg.comboBox_db.currentText(),export_all=import_all,import_fromDB=True)
        
    if not os.path.exists(temp_folder):
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("File to import the data!"), level=Qgis.Error) 
        return
        
    dprint(temp_folder)
    import_dict=strToDict(readFileToString(temp_folder+'export_dict.txt',skipFirstLine=False))
    dprint(import_dict)
    
    db_import=""
    
    dict_keys={}
    for table in ['connections','connection_types','conn_bundle_types','materials','pipe_constructions','pipe_bundle_types']:
        if import_dict[table]:
            seq_id=setSeqIdToMax(table+'_id_seq',table,'id',main.cur)
            statements=import_dict[table].values()
            if table=='pipe_bundle_types':
                statements=[withoutBundleCostColumns(i) for i in statements]
            db_import+=''.join(statements)
            dict_keys[table]={i: counter+seq_id for counter,i in enumerate(import_dict[table],1)}
        
    #connection_type_connections
    setSeqIdToMax('connection_type_connections_id_seq','connection_type_connections','id',main.cur)
    for connection_type_key, connection_type_value in import_dict['connection_type_connections'].items():
        for connections_key, connections_value in connection_type_value.items():
            db_import+=connections_value.replace('$connection_type_id$',str(dict_keys['connection_types'][connection_type_key])).replace('$connection_id$',str(dict_keys['connections'][connections_key]))

    #bundle_type_conns
    setSeqIdToMax('bundle_type_conns_id_seq','bundle_type_conns','id',main.cur)
    for bundle_type_key, bundle_type_value in import_dict['bundle_type_conns'].items():
        for connection_type_key, connection_type_value in bundle_type_value.items():
            db_import+=connection_type_value.replace('$conn_bundle_type_id$',str(dict_keys['conn_bundle_types'][bundle_type_key])).replace('$conn_type_id$',str(dict_keys['connection_types'][connection_type_key]))

    #pipe_layers
    setSeqIdToMax('pipe_layers_id_seq','pipe_layers','id',main.cur)
    for pipe_construction_key, pipe_construction_value in import_dict['pipe_layers'].items():
        for material_key, material_value in pipe_construction_value.items():
            db_import+=material_value.replace('$pipe_construction_id$',str(dict_keys['pipe_constructions'][pipe_construction_key])).replace('$materialid$',str(dict_keys['materials'][material_key]))
            
    
    #pipes
    pipes_max_id=setSeqIdToMax('pipes_id_seq','pipes','id',main.cur)
    for pipe_key, pipe_value in import_dict['pipes'].items():
        for construction_key, construction_value in pipe_value.items():
            db_import+=re.sub(r'\$casing_construction_id:(\d+)\$',lambda m: str(dict_keys['pipe_constructions'][m.group(1)]), #casing of a twin pipe
                construction_value.replace('$pipe_construction_id$',str(dict_keys['pipe_constructions'][construction_key])))
            dict_keys['pipes']={i: pipes_max_id for i in import_dict['pipes']}
            pipes_max_id+=1
    
    #bundle_pipes
    setSeqIdToMax('bundle_pipes_id_seq','bundle_pipes','id',main.cur)
    for pipe_bundle_key, pipe_bundle_value in import_dict['bundle_pipes'].items():
        for pipe_seq_key, pipe_seq_value in pipe_bundle_value.items():
            db_import+=pipe_seq_value[1].replace('$pipe_bundle_type_id$',str(dict_keys['pipe_bundle_types'][pipe_bundle_key])).replace('$pipe_id$',str(dict_keys['pipes'][pipe_seq_value[0]]))

    #templates
    for template_type in ['customer_templates','energy_plant_templates']:
        setSeqIdToMax(template_type+'_id_seq',template_type,'id',main.cur)
        template_max_id=(getMaxTableValue(main.cur,'public',template_type,'template') or 0)+1  # None: no templates yet
        for template_key, template_value in import_dict[template_type].items():
            for bundle_type_key, bundle_type_value in template_value.items():
                dprint(bundle_type_key)
                db_import+=bundle_type_value[1].replace('$template$',str(template_max_id)).replace('$conn_bundle_type$',str(dict_keys['conn_bundle_types'][bundle_type_key]))
                
                template_name=bundle_type_value[0]
                target_name=str(template_max_id)+'_'+'_'.join(template_name.split('_')[1:])
                
                connValues_old=bundle_type_value[2]
                
                connNames={"{}_{}_{}_{}".format(conn['conn_bundle_type_id'],conn['conn_type_seq'],conn['conn_type_id'],conn['conn_seq']): 
                        "{}_{}_{}_{}".format(dict_keys['conn_bundle_types'][str(conn['conn_bundle_type_id'])],conn['conn_type_seq'],dict_keys['connection_types'][str(conn['conn_type_id'])],conn['conn_seq']) 
                    for conn in connValues_old}

                source_file=temp_folder+template_type+'\\'+template_name
                target_folder = main.config['pathProjects']+main.config['projectName']+"\\"+template_type+"\\"
                target_file=target_folder+target_name
                list_oldString=[template_name]+list(connNames.keys())
                list_newString=[target_name]+list(connNames.values())
                copyFileReplaceStr(source_file+'.idc',target_folder,target_file+'.idc',list_oldString,list_newString,doubleQuotes=False)
                copyFileReplaceStr(source_file+'.idm',target_folder,target_file+'.idm',list_oldString,list_newString,doubleQuotes=False)
                    
                new_path=main.config['pathProjects']+main.config['projectName']+"\\"+template_type+"\\"+target_name                    
                copy_tree_filter_extensions_and_folders(temp_folder+template_type+'\\'+template_name , new_path)
                for ext in ['.idm','.idc']:
                    moveFileReplaceStr(new_path+'\\'+template_name+ext,new_path,new_path+'\\'+target_name+ext,list_oldString,list_newString,doubleQuotes=False)
         
                template_max_id+=1

    ensureMaterialMechanicalColumns(main.cur)  # materials of a newer project have the mechanical properties
    ensurePipeTwinColumns(main.cur)  # pipes of a newer project have the series and the twin pipe casing
    db_import+=pipeSeriesImportSql(main.cur,import_dict)  # creates the series tables and the bend radius too
    dprint(db_import)
    if db_import:
        main.cur.execute(db_import)
    # after the pipes: a collector takes its loop pipe by name
    no_pipe=importCollectors(main.cur,import_dict.get('ground_collectors')) if import_dict.get('ground_collectors') else []
    if no_pipe:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg('Collector types without their loop pipe in this project: {}').format(', '.join(no_pipe)), level=MessageInfo)
    if db_import or import_dict.get('ground_collectors'):
        main.dlg.statusMessage.setText(tr_msg('Resources are imported successfully!'))
        main.dlg.progress.setValue(100)
    else:
        main.dlg.statusMessage.setText(tr_msg('No import data available!'))
        main.dlg.progress.setValue(0)
    closeDialog(dlg)
    
                            
def exportResources(dlg,cur,config,projectName,export_all=False,close_dialog=False,import_fromDB=False):   
    if not import_fromDB and not os.path.exists(dlg.lineEdit_pathExport.text()):
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("File not exists!"), level=MessageInfo) 
        return
    
    if not import_fromDB and not dlg.lineEdit_filename.text():
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter a file name!"), level=MessageInfo) 
        return
        
    #connections, materials, customer_templates, energy_plant_templates
    export_dict={'connections' : {}, 'connection_type_connections' : {}, 'connection_types' : {}, 'bundle_type_conns' : {}, 'conn_bundle_types' : {}, 
        'materials' : {}, 'pipe_layers' : {}, 'pipe_constructions' : {}, 'pipes' : {}, 'pipe_bundle_types' : {}, 'bundle_pipes' : {}, 
        'customer_templates' : {},'energy_plant_templates' : {}}
    for table,db_table in dlg.tables.items():
        for row in range(table.rowCount()):
            if table.cellWidget(row,0).isChecked() or export_all:
                export_dict[db_table][table.item(row,1).data(Qt.ItemDataRole.UserRole)] = sqlInsertQuery(dlg,table,row,db_table)
                
    #connection types
    for row in range(dlg.tableWidget_connection_types.rowCount()):
        if dlg.tableWidget_connection_types.cellWidget(row,0).isChecked() or export_all:
            export_dict['connection_types'][dlg.tableWidget_connection_types.item(row,1).data(Qt.ItemDataRole.UserRole)]=sqlInsertQuery(dlg,dlg.tableWidget_connection_types,row,'connection_types')
            
    if export_dict['connection_types']:
        sql="""SELECT * 
    FROM connection_type_connections ct_conns, connections conns
    WHERE ct_conns.connection_type_id IN ({}) AND ct_conns.connection_id=conns.id 
    ORDER BY ct_conns.connection_type_id,sequence;""".format(','.join(export_dict['connection_types'].keys())) # nosec B608
        cur.execute(sql)
        result=cur.fetchall()
        
        #check for missing connections
        missing={str(i['connection_id']) : "INSERT INTO connections (type,p_ctrl,temp,p,mdot,description) VALUES ({},{},{},{},{},'{}');".format(i['type'],i['p_ctrl'],i['temp'],'NULL' if i['p'] is None else i['p'],'NULL' if i['mdot'] is None else i['mdot'],i['description'] if i['description'] else '') for i in result if str(i['connection_id']) not in export_dict['connections'].keys()} # nosec B608
        export_dict['connections'] = export_dict['connections'] | missing
        
        #check for connection_type_connections
        for i in result:
            if str(i['connection_type_id']) in export_dict['connection_type_connections']:
                export_dict['connection_type_connections'][str(i['connection_type_id'])][str(i['connection_id'])] = 'INSERT INTO connection_type_connections (connection_type_id,sequence,connection_id) VALUES ($connection_type_id$,{},$connection_id$);'.format(i['sequence']) # nosec B608
            else:
                export_dict['connection_type_connections'][str(i['connection_type_id'])]={str(i['connection_id']) : 'INSERT INTO connection_type_connections (connection_type_id,sequence,connection_id) VALUES ($connection_type_id$,{},$connection_id$);'.format(i['sequence'])} # nosec B608
            
    #connection bundle type
    template_conn_bundle_types=[dlg.tableWidget_customer_templates.item(row,3).data(Qt.ItemDataRole.UserRole) for row in range(dlg.tableWidget_customer_templates.rowCount()) if dlg.tableWidget_customer_templates.cellWidget(row,0).isChecked()]
    template_conn_bundle_types+=[dlg.tableWidget_energy_plant_templates.item(row,3).data(Qt.ItemDataRole.UserRole) for row in range(dlg.tableWidget_energy_plant_templates.rowCount()) if dlg.tableWidget_energy_plant_templates.cellWidget(row,0).isChecked()]
    for row in range(dlg.tableWidget_connection_bundles.rowCount()):
        if dlg.tableWidget_connection_bundles.cellWidget(row,0).isChecked() or export_all or dlg.tableWidget_connection_bundles.item(row,1).data(Qt.ItemDataRole.UserRole) in template_conn_bundle_types:
            export_dict['conn_bundle_types'][dlg.tableWidget_connection_bundles.item(row,1).data(Qt.ItemDataRole.UserRole)]=sqlInsertQuery(dlg,dlg.tableWidget_connection_bundles,row,'conn_bundle_types')
            
    if export_dict['conn_bundle_types']:
        sql="""SELECT b_types.id, b_t_conns.sequence AS b_t_conns_seq, b_t_conns.conn_type_id, b_t_conns.description AS b_t_conns_description, c_type.description AS c_type_description,
        ct_conns.sequence AS ct_conns_sequence, conns.id AS conn_id,
        type, p_ctrl, temp, p, mdot, conns.description AS conn_description
    FROM connection_type_connections ct_conns, connections conns, conn_bundle_types b_types, bundle_type_conns b_t_conns, connection_types c_type
    WHERE b_types.id IN ({}) AND c_type.id=ct_conns.connection_type_id AND ct_conns.connection_id=conns.id AND b_t_conns.conn_bundle_type_id=b_types.id AND b_t_conns.conn_type_id=ct_conns.connection_type_id
    ORDER BY b_types.id,ct_conns.connection_type_id,b_t_conns.sequence,ct_conns.sequence;""".format(','.join(export_dict['conn_bundle_types'].keys())) # nosec B608
        cur.execute(sql)
        result=cur.fetchall()
        
        #check for bundle_type_conns
        for i in result:
            if str(i['id']) in export_dict['bundle_type_conns']:
                export_dict['bundle_type_conns'][str(i['id'])][str(i['conn_type_id'])] = 'INSERT INTO bundle_type_conns (conn_bundle_type_id,sequence,conn_type_id) VALUES ($conn_bundle_type_id$,{},$conn_type_id$);'.format(i['b_t_conns_seq']) # nosec B608
            else:
                export_dict['bundle_type_conns'][str(i['id'])]={str(i['conn_type_id']) : 'INSERT INTO bundle_type_conns (conn_bundle_type_id,sequence,conn_type_id) VALUES ($conn_bundle_type_id$,{},$conn_type_id$);'.format(i['b_t_conns_seq'])} # nosec B608
        
        #check for missing connections
        missing={str(i['conn_id']) : "INSERT INTO connections (type,p_ctrl,temp,p,mdot,description) VALUES ({},{},{},{},{},'{}');".format(i['type'],i['p_ctrl'],i['temp'],'NULL' if i['p'] is None else i['p'],'NULL' if i['mdot'] is None else i['mdot'],i['conn_description'] if i['conn_description'] else '') for i in result if str(i['conn_id']) not in export_dict['connections'].keys()} # nosec B608
        export_dict['connections'] = export_dict['connections'] | missing
      
        #check for missing connection types
        for i in result:
            if str(i['conn_type_id']) not in export_dict['connection_types'].keys():
                if str(i['conn_type_id']) in export_dict['connection_type_connections']:
                    export_dict['connection_type_connections'][str(i['conn_type_id'])][str(i['conn_id'])] = 'INSERT INTO connection_type_connections (connection_type_id,sequence,connection_id) VALUES ($connection_type_id$,{},$connection_id$);'.format(i['ct_conns_sequence']) # nosec B608
                else:
                    export_dict['connection_type_connections'][str(i['conn_type_id'])]={str(i['conn_id']) : 'INSERT INTO connection_type_connections (connection_type_id,sequence,connection_id) VALUES ($connection_type_id$,{},$connection_id$);'.format(i['ct_conns_sequence'])} # nosec B608
        
        missing={str(i['conn_type_id']) : "INSERT INTO connection_types (description) VALUES ('{}');".format(i['c_type_description'] if i['c_type_description'] else '') for i in result if str(i['conn_type_id']) not in export_dict['connection_types'].keys()} # nosec B608
        export_dict['connection_types'] = export_dict['connection_types'] | missing
        
    #constructions
    for row in range(dlg.tableWidget_constructions.rowCount()):
        if dlg.tableWidget_constructions.cellWidget(row,0).isChecked() or export_all:
            export_dict['pipe_constructions'][dlg.tableWidget_constructions.item(row,1).data(Qt.ItemDataRole.UserRole)]=sqlInsertQuery(dlg,dlg.tableWidget_constructions,row,'pipe_constructions')
            
    if export_dict['pipe_constructions']:
        sql="""SELECT * 
    FROM pipe_layers l, materials m
    WHERE l.pipe_construction_id IN ({}) AND l.materialid=m.id 
    ORDER BY l.pipe_construction_id,sequence;""".format(','.join(export_dict['pipe_constructions'].keys())) # nosec B608
        cur.execute(sql)
        result=cur.fetchall()
        
        #check for missing materials
        missing={str(i['materialid']) : materialInsertSql(i,'name') for i in result if str(i['materialid']) not in export_dict['materials'].keys()} # nosec B608
        export_dict['materials'] = export_dict['materials'] | missing
        
        #check for pipe_layers
        for i in result:
            if str(i['pipe_construction_id']) in export_dict['pipe_layers']:
                export_dict['pipe_layers'][str(i['pipe_construction_id'])][str(i['materialid'])] = 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['sequence']) # nosec B608
            else:
                export_dict['pipe_layers'][str(i['pipe_construction_id'])]={str(i['materialid']) : 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['sequence'])} # nosec B608
        
    #pipes
    pipe_ids=[dlg.tableWidget_pipes.item(i,1).data(Qt.ItemDataRole.UserRole) for i in range(dlg.tableWidget_pipes.rowCount()) if dlg.tableWidget_pipes.cellWidget(i,0).isChecked()]
    if pipe_ids:
        sql="""SELECT p.id, p.name AS pipe_name, p.innerpipediameter, p.piperoughnessfactor, p.pipe_construction_id, p.costs, p.description AS pipe_description, {},
    l.materialid, l.thickness, l.sequence, 
    m.name AS material_name, m.thermal_conductivity_w7mkelvin, m.specific_heat_j7kgkelvin, m.density_kg7m3, {},
    c.name AS construction_name
    FROM pipes p, pipe_layers l, materials m, pipe_constructions c
    WHERE p.id IN ({}) AND l.pipe_construction_id=p.pipe_construction_id AND l.materialid=m.id AND c.id=p.pipe_construction_id
    ORDER BY p.id, l.sequence;""".format(pipeTwinSelect(cur),materialMechanicalSelect(cur),','.join(pipe_ids)) # nosec B608
        cur.execute(sql)
        result=cur.fetchall()
        
        #check for pipes
        for i in result:
            if str(i['id']) in export_dict['pipes']:
                export_dict['pipes'][str(i['id'])][str(i['pipe_construction_id'])] = pipeInsertSql(i) # nosec B608
            else:
                export_dict['pipes'][str(i['id'])]={str(i['pipe_construction_id']) : pipeInsertSql(i)} # nosec B608

        #check for missing materials
        missing={str(i['materialid']) : materialInsertSql(i,'material_name') for i in result if str(i['materialid']) not in export_dict['materials'].keys()} # nosec B608
        export_dict['materials'] = export_dict['materials'] | missing
      
        #check for missing pipe_layers
        for i in result:
            if str(i['pipe_construction_id']) not in export_dict['pipe_constructions'].keys():
                if str(i['pipe_construction_id']) in export_dict['pipe_layers']:
                    export_dict['pipe_layers'][str(i['pipe_construction_id'])][str(i['materialid'])] = 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['sequence']) # nosec B608
                else:
                    export_dict['pipe_layers'][str(i['pipe_construction_id'])]={str(i['materialid']) : 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['sequence'])} # nosec B608
        
        missing={str(i['pipe_construction_id']) : "INSERT INTO pipe_constructions (name) VALUES ('{}');".format(i['construction_name'] if i['construction_name'] else '') for i in result if str(i['pipe_construction_id']) not in export_dict['pipe_constructions'].keys()} # nosec B608
        export_dict['pipe_constructions'] = export_dict['pipe_constructions'] | missing
        exportCasingConstructions(cur,export_dict,result)

    #pipe bundles
    for row in range(dlg.tableWidget_pipe_bundles.rowCount()):
        if dlg.tableWidget_pipe_bundles.cellWidget(row,0).isChecked() or export_all:
            export_dict['pipe_bundle_types'][dlg.tableWidget_pipe_bundles.item(row,1).data(Qt.ItemDataRole.UserRole)]=sqlInsertQuery(dlg,dlg.tableWidget_pipe_bundles,row,'pipe_bundle_types')
            
    if export_dict['pipe_bundle_types']:
        sql="""SELECT p_bundles.id, p_bundles.description, bp.sequence AS pipe_seq, x, y ,ambient ,
    p.id AS pipe_id, p.name AS pipe_name, p.innerpipediameter, p.piperoughnessfactor, p.pipe_construction_id, p.costs, p.description AS pipe_description, {},
    l.materialid, l.thickness, l.sequence AS layer_seq, 
    m.name AS material_name, m.thermal_conductivity_w7mkelvin, m.specific_heat_j7kgkelvin, m.density_kg7m3, {},
    c.name AS construction_name
    FROM pipes p, pipe_layers l, materials m, pipe_constructions c, bundle_pipes bp, pipe_bundle_types p_bundles
    WHERE p_bundles.id IN ({}) AND l.pipe_construction_id=p.pipe_construction_id AND l.materialid=m.id AND c.id=p.pipe_construction_id AND bp.pipe_bundle_type_id=p_bundles.id AND p.id=bp.pipe_id
    ORDER BY p_bundles.id, bp.sequence, l.sequence;""".format(pipeTwinSelect(cur),materialMechanicalSelect(cur),','.join(export_dict['pipe_bundle_types'].keys())) # nosec B608
        cur.execute(sql)
        result=cur.fetchall()
        
        #check for missing pipes
        for i in result:
            if str(i['pipe_id']) in export_dict['pipes']:
                export_dict['pipes'][str(i['pipe_id'])][str(i['pipe_construction_id'])] = pipeInsertSql(i) # nosec B608
            else:
                export_dict['pipes'][str(i['pipe_id'])]={str(i['pipe_construction_id']) : pipeInsertSql(i)} # nosec B608

        #check for bundle_pipes
        for i in result:
            if str(i['id']) in export_dict['bundle_pipes']:
                export_dict['bundle_pipes'][str(i['id'])][str(i['pipe_seq'])] = [str(i['pipe_id']),'INSERT INTO bundle_pipes (pipe_bundle_type_id,sequence,pipe_id,x,y,ambient) VALUES ($pipe_bundle_type_id$,{},$pipe_id$,{},{},{});'.format(i['pipe_seq'],i['x'],i['y'],i['ambient'])] # nosec B608
            else:
                export_dict['bundle_pipes'][str(i['id'])]={str(i['pipe_seq']) : [str(i['pipe_id']),'INSERT INTO bundle_pipes (pipe_bundle_type_id,sequence,pipe_id,x,y,ambient) VALUES ($pipe_bundle_type_id$,{},$pipe_id$,{},{},{});'.format(i['pipe_seq'],i['x'],i['y'],i['ambient'])]} # nosec B608

        #check for missing materials
        missing={str(i['materialid']) : materialInsertSql(i,'material_name') for i in result if str(i['materialid']) not in export_dict['materials'].keys()} # nosec B608
        export_dict['materials'] = export_dict['materials'] | missing
      
        #check for missing pipe_layers
        for i in result:
            if str(i['pipe_construction_id']) not in export_dict['pipe_constructions'].keys():
                if str(i['pipe_construction_id']) in export_dict['pipe_layers']:
                    export_dict['pipe_layers'][str(i['pipe_construction_id'])][str(i['materialid'])] = 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['layer_seq']) # nosec B608
                else:
                    export_dict['pipe_layers'][str(i['pipe_construction_id'])]={str(i['materialid']) : 'INSERT INTO pipe_layers (pipe_construction_id,materialid,thickness,sequence) VALUES ($pipe_construction_id$,$materialid$,{},{});'.format(i['thickness'],i['layer_seq'])} # nosec B608
        
        missing={str(i['pipe_construction_id']) : "INSERT INTO pipe_constructions (name) VALUES ('{}');".format(i['construction_name'] if i['construction_name'] else '') for i in result if str(i['pipe_construction_id']) not in export_dict['pipe_constructions'].keys()} # nosec B608
        export_dict['pipe_constructions'] = export_dict['pipe_constructions'] | missing
        exportCasingConstructions(cur,export_dict,result)
    exportPipeSeries(cur,export_dict)
    from .ida_resources_dialog import checkedCollectors
    names=checkedCollectors(dlg,export_all)
    cur.execute("SELECT to_regclass('public.ground_collectors') IS NOT NULL AS ok;")
    export_dict['ground_collectors']=exportCollectors(cur,names) if names and cur.fetchone()['ok'] else {}
        
    if import_fromDB:
        temp_name='resource_export'
        export_file_name=''   
        #create temp folder
        createDir(districtsModelerTempDir(),temp_name,delete=True)
        temp_dir = districtsModelerTempDir()+temp_name+'\\'
    else:
        export_file_name=os.path.join(dlg.lineEdit_pathExport.text(),dlg.lineEdit_filename.text())   
        #create temp folder
        createDir(districtsModelerTempDir(),dlg.lineEdit_filename.text(),delete=True)
        temp_dir = districtsModelerTempDir()+dlg.lineEdit_filename.text()+'\\'
        
    
    #templates
    for table,template_type in [(dlg.tableWidget_customer_templates,'customer_templates'),(dlg.tableWidget_energy_plant_templates,'energy_plant_templates')]:
        for i in range(table.rowCount()):
            if table.cellWidget(i,0).isChecked():
                template_id=table.item(i,1).data(Qt.ItemDataRole.UserRole)
                bundle_type=table.item(i,3).data(Qt.ItemDataRole.UserRole)
                template_name=template_id +'_'+ table.item(i,2).data(Qt.ItemDataRole.UserRole)
                #get conns names
                connValues = [{key: (value if isinstance(value,int) else float(value)) if isNumber(value) else value for key,value in i.items()} for i in getConnsValues(bundle_type, cur)]
                if template_id in export_dict[template_type]:
                    export_dict[template_type][template_id][bundle_type] = [template_name,"INSERT INTO {} (template,template_name,conn_bundle_type,description) VALUES ($template$,'{}',$conn_bundle_type$,'{}');".format(template_type,table.item(i,2).data(Qt.ItemDataRole.UserRole),table.item(i,4).data(Qt.ItemDataRole.UserRole)),connValues] # nosec B608
                else:
                    export_dict[template_type][template_id]={bundle_type : [template_name,"INSERT INTO {} (template,template_name,conn_bundle_type,description) VALUES ($template$,'{}',$conn_bundle_type$,'{}');".format(template_type,table.item(i,2).data(Qt.ItemDataRole.UserRole),table.item(i,4).data(Qt.ItemDataRole.UserRole)),connValues]} # nosec B608
                
                copy_tree_filter_extensions_and_folders(config['pathProjects']+projectName+"\\"+template_type+"\\"+template_name, temp_dir+template_type+'\\'+template_name)
                for ext in ['.idm','.idc']:
                    src_file = config['pathProjects']+projectName+"\\"+template_type+"\\"+template_name+ext
                    copyFile(src_file,temp_dir+template_type,temp_dir+template_type+'\\'+template_name+ext)
                    
                type_id=getTypeIdByName(template_type.replace('_templates',''))
                remove_sensor_ids={}
                for sensor_type in ['source','target']:
                    sql="""SELECT sensor_id, type, template, multi_signal
FROM (
    SELECT sensor_id, type, unnest(templates) AS template, multi_signal FROM invoked_sensor_{}_signals
) s
WHERE type = {}
  AND template = {};""".format(sensor_type,type_id,template_id) # nosec B608
                    cur.execute(sql)
                    remove_sensor_ids[sensor_type]=cur.fetchall()

                dprint(remove_sensor_ids)
                templatesensorSignals(cur,config,temp_dir+template_type,template_name,type_id,[],[],remove_sensor_ids['source'],remove_sensor_ids['target'])
                
    
    dprint(export_dict)
    writeToFile(str(export_dict),temp_dir,temp_dir+'\\export_dict.txt')
        
    #write zip to target folder
    if export_file_name:
        shutil.make_archive(
            export_file_name,            # target folder without .zip
            "zip",          # format
            long_path(temp_dir)     # source folder; make_archive leaves out a folder whose path is too long
        )
    
    if close_dialog:
        closeDialog(dlg)
              
    return temp_dir

    
#the modelling settings calculateKusudaSettings derives from the climate file
KUSUDA_KEYS=('kusuda_tsurfmean','kusuda_tsurfampl','kusuda_theta')

def calculateKusudaSettings(file,modellingSettings):
    # --------------------------------------------------
    # Read climate file
    # --------------------------------------------------
    
    # the columns as the generated climate macro reads them (header by name, otherwise the IDA layout)
    columns = climateColumns(file)
    df = pd.read_csv(
        file,
        sep=r"\s+",
        header=None,
        skiprows=1 if columns.header else 0
    )
    tair_idx = columns.number('tair') - 1

    df = df.rename(
        columns={
            0: "#Time",
            tair_idx: "TAir"
        }
    )

    # --------------------------------------------------
    # Create datetime index
    # --------------------------------------------------

    # The climate file covers one year (8760 h, or 8784 h in a leap year),
    # optionally with an extra endpoint that duplicates the start of the
    # next year. Determine the period from the data instead of a fixed year.
    t = df["#Time"].astype(float)
    t0 = t.iloc[0]
    dt = t.diff().median() if len(t) > 1 else 1.0
    period_h = 8784 if (t.iloc[-1] - t0 + dt) >= 8784 else 8760

    # Remove only the extra endpoint of the next year
    df = df[(t - t0) < period_h].copy()

    # Dummy calendar year: leap year for 8784 h data, otherwise non-leap.
    # Only the hour offsets matter (daily blocks, day of year).
    start = pd.Timestamp("2024-01-01 00:00:00" if period_h == 8784 else "2026-01-01 00:00:00")
    df["datetime"] = start + pd.to_timedelta(df["#Time"], unit="h")

    df = df.set_index("datetime")

    # --------------------------------------------------
    # 1. Annual mean air temperature
    # --------------------------------------------------

    Tm = df["TAir"].mean()
    modellingSettings['kusuda_tsurfmean']=str(round(Tm,2))

    # --------------------------------------------------
    # 2. Mean daily temperature amplitude
    # --------------------------------------------------

    daily_max = df["TAir"].resample("D").max()
    daily_min = df["TAir"].resample("D").min()

    mean_daily_amplitude = (daily_max - daily_min).mean() / 2
    modellingSettings['kusuda_tsurfampl']=str(round(mean_daily_amplitude,2))

    # --------------------------------------------------
    # 3. Kusuda phase shift
    #    (2628000 s = 730 h trailing moving average)
    # --------------------------------------------------

    window_hours = int(2628000 / 3600)  # 730

    T = df["TAir"].values

    # cyclic extension using end of previous year
    T_ext = np.concatenate([
        T[-(window_hours - 1):],
        T
    ])

    moving_avg = (
        pd.Series(T_ext)
          .rolling(
              window=window_hours,
              min_periods=window_hours
          )
          .mean()
          .values
    )

    moving_avg = moving_avg[
        window_hours - 1 :
        window_hours - 1 + len(T)
    ]

    idx_min = np.nanargmin(moving_avg)

    phase_date = df.index[idx_min]
    phase_shift = (
        phase_date.dayofyear
        + phase_date.hour / 24
        + phase_date.minute / 1440
    )

    modellingSettings['kusuda_theta']=str(round(phase_shift,2))

    # --------------------------------------------------
    # Results
    # --------------------------------------------------
    dprint(f"Annual mean temperature     = {Tm:.2f} °C")
    dprint(f"Mean daily amplitude        = {mean_daily_amplitude:.2f} °C")
    dprint(f"Kusuda phase shift          = {phase_shift:.2f} d")
    dprint(f"Minimum date               = {phase_date}")
    
    return modellingSettings
    
def writeClimateDataToDB(dlg,main):
    """ write climate data into DB"""
    dprint('Write climate data to DB')
    main.dlg.update_progress(100)
    try:
        name=dlg.lineEdit_location.text()
        latitude=dlg.lineEdit_latitude.text()
        longitude=dlg.lineEdit_longitude.text()
        fileName=dlg.lineEdit_filePath.text()
        timezone=dlg.spinBox_timeZone.value()
        height=dlg.lineEdit_elevationHeight.text()
        sql="""UPDATE "{}".climate SET
        name = \'{}\',
        latitude = {},
        longitude = {},
        file_name = \'{}\',
        timezone = {},
        height = {};""".format(main.config['versionName'],name,latitude,longitude,fileName,timezone,height) # nosec B608
        dprint(sql)
        main.cur.execute(sql)
        
        #update climate template
        updateClimateTemplate(main,fileName)
        
        main.dlg.statusMessage.setText(tr_msg('Climate data is successfully updated!'))
        main.dlg.update_progress(100)
        closeDialog(dlg)
    except ValueError as e:
        # the dialog stays open: the user can choose another file
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("The climate file cannot be used: {}").format(e),
                                       level=MessageInfo)
        main.dlg.update_progress(0)
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
        main.dlg.update_progress(0)
        
def updateClimateTemplate(main,fileName):
    """Kusuda values from the climate file into the modelling settings, then the generated climate macro into the
    project's climate folder and every customer and plant template of the project (they all hold a Climate-macro;
    networks and the supervisory model copy the project's macro at their build)."""
    if os.path.exists(fileName):
        modellingSettings=loadModellingSettings(main.plugin_dir,main.config)
        modellingSettings=calculateKusudaSettings(fileName,modellingSettings)
        writeModellingSettings(main.config,modellingSettings)
        writeProjectClimateMacros(main.cur,main.config,modellingSettings)

def writeProjectClimateMacros(cur,config,modellingSettings):
    data=getClimateData(cur,config,True)
    climate={'file_name':data['filename'],'latitude':data['latitude'],'longitude':data['longitude'],
             'timezone':data['timezone'],'height':data['height']}
    dir_project=os.path.join(config['pathProjects'],config['projectName'])
    folders=[os.path.join(dir_project,'climate','climate')]
    for feature in ['customer','energy_plant']:
        cur.execute("""SELECT template,template_name FROM public.{}_templates;""".format(feature)) # nosec B608
        for template in cur.fetchall():
            folder=os.path.join(dir_project,'{}_templates'.format(feature),str(template['template'])+'_'+template['template_name'])
            if os.path.isdir(folder):
                folders.append(folder)
    for folder in folders:
        writeClimateMacro(folder,climate,modellingSettings)


    
def writeRenameExchangeConntype(config,cur,dlg,traceValue,table_name,plugin_dir):
    dprint('--writeRenameExchangeConntype--')
    dprint(table_name)
    wroteTemplate=False
    if dlg.traceTableValues[traceValue][1]:
        if dlg.traceTableValues[traceValue][0]!=dlg.traceTableValues[traceValue][1]:
            if debug_enabled(): dprint(dlg.traceTableValues[traceValue])
            if not dlg.traceTableValues[traceValue][0]:
                if dlg.traceTableValues[traceValue][3]:
                    WriteTemplateFiles(config,dlg.traceTableValues[traceValue][1],table_name,cur,dlg.traceTableValues[traceValue][3],plugin_dir)
                else:
                    iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("No template is set in: ")+str(dlg.traceTableValues[traceValue]), level=MessageCritical)
                    return False
                wroteTemplate=True
            else:
                RenameTemplateFiles(config,dlg.traceTableValues[traceValue][0],table_name,dlg.traceTableValues[traceValue][1],cur)
    if dlg.traceTableValues[traceValue][3] and dlg.traceTableValues[traceValue][2] and not wroteTemplate:
        if dlg.traceTableValues[traceValue][2]!=dlg.traceTableValues[traceValue][3]:
            dprint('Changed conn bundle type')
            if debug_enabled(): dprint(dlg.traceTableValues[traceValue])
            if dlg.traceTableValues[traceValue][1]:
                name=dlg.traceTableValues[traceValue][1]
            else:
                name=dlg.traceTableValues[traceValue][0]
            ExchangeConntypeFiles(config,name,table_name,dlg.traceTableValues[traceValue][3],dlg.traceTableValues[traceValue][2],cur,plugin_dir=plugin_dir)
  
def saveAsTemplate(cur,config,dlg,table_name,dropdowns,trace):
    """Save as the template"""
    dprint('--saveAsTemplate--')
    row_idx=dlg.tableWidget.currentRow()
    
    if row_idx!=-1:
        description=""
        if dlg.tableWidget.item(row_idx,3):
            description=dlg.tableWidget.item(row_idx,3).text()
        sql=""
        template_id=int(dlg.tableWidget.item(row_idx,0).text())
        maxId=getMaxTableId(dlg.tableWidget)
        template_name=dlg.tableWidget.item(row_idx, 1).text()+' (copy)'
        conn_bundle_type_old=dlg.tableWidget.cellWidget(row_idx, 2).currentText()
        dprint(conn_bundle_type_old)
        file_name_old=str(template_id)+'_'+dlg.tableWidget.item(row_idx, 1).data(Qt.ItemDataRole.UserRole)
        file_name_new=str(maxId+1)+'_'+template_name
        if not os.path.exists(config['pathProjects']+"{}\\{}\\{}.idm".format(config['projectName'],table_name,file_name_new)): 
            CopyTemplateFiles(source_dir=config['pathProjects']+"{}\\{}".format(config['projectName'],table_name),source_name=file_name_old,target_dir=config['pathProjects']+"{}\\{}".format(config['projectName'],table_name),target_name=file_name_new,config=config)

        addTableRowTrace(dlg,dropdowns,True,[],cur)
        dlg.tableWidget.setItem(0,0,QTableWidgetItem(str(maxId+1)))
        dlg.tableWidget.setItem(0,1,QTableWidgetItem(template_name))
        dlg.tableWidget.cellWidget(0, 2).setCurrentText(conn_bundle_type_old)
        dlg.tableWidget.setItem(0,3,QTableWidgetItem(description))
        
        #replace values of dlg.traceTableValues [0] in order to trace the changed values         
        dlg.traceTableValues[0]=[file_name_new,'',conn_bundle_type_old.split(':')[0],'']
        dprint(dlg.traceTableValues)
        
        copyTemplateSensors(cur,dlg.type,template_id,maxId+1)

    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_item_selected'), level=MessageInfo) 


def openTemplate(main,type,dlg):
    """ Open an template macro in IDA; copy the template from the installation folder"""
    dprint('Open Template')
    if not checkIDADistrictsInstallation(main.config):
        return
        
    row_index=dlg.tableWidget.currentRow()
    if row_index!=-1:
        #deleted row and new template at same idx
        template=dlg.tableWidget.item(row_index, 0).text()
        if dlg.traceTableValues[row_index][1] or dlg.traceTableValues[row_index][3]:
            sql="UPDATE public.{}_templates SET template_name='{}',conn_bundle_type={} WHERE template={};".format(type,dlg.tableWidget.item(row_index, 1).text(),dlg.tableWidget.cellWidget(row_index, 2).currentText().split(":")[0],template) # nosec B608
            main.cur.execute(sql)            
        sql="SELECT template_name,conn_bundle_type FROM public.{}_templates WHERE template={};".format(type,template) # nosec B608
        dprint(sql)
        main.cur.execute(sql)
        template_=main.cur.fetchone()
        if template_:
            template_name=template_['template_name']
            conn_bundle_type=template_['conn_bundle_type']
        else:
            if dlg.tableWidget.item(row_index, 1) and dlg.tableWidget.item(row_index, 1).text():
                template_name=dlg.tableWidget.item(row_index, 1).text()
            else:
                iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter an template name!"), level=MessageInfo)
                return False
            conn_bundle_type=dlg.tableWidget.cellWidget(row_index, 2).currentText()
            conn_bundle_type=conn_bundle_type.split(":")[0]
        name=template+'_'+template_name
        dir=main.config['pathProjects']+"{}\\{}_templates\\".format(main.config['projectName'],type)
        file=dir+"{}.idm".format(name)
        dprint(dlg.traceTableValues)

        if dlg.traceTableValues[row_index][1] and dlg.traceTableValues[row_index][0]:
            if dlg.traceTableValues[row_index][0]!=dlg.traceTableValues[row_index][1]:
                dprint('~~~~~~~~~~~~~~~rename~~~~~~~~~~')
                RenameTemplateFiles(main.config,dlg.traceTableValues[row_index][0],type,dlg.traceTableValues[row_index][1],main.cur)
                file=dir+"{}.idm".format(dlg.traceTableValues[row_index][1])
                template_name=dlg.traceTableValues[row_index][1]
            else:
                template_name=template_name
        else:
            template_name=template_name
                
        # the templates' climate macros follow the loaded version's climate file and settings; templates belong to
        # the project, so without a loaded version the macro stays as it is (no warning)
        climate=getClimateData(main.cur,main.config,False)
        if climate and os.path.exists(climate['filename']):
            updateClimateTemplate(main,climate['filename'])

        wroteTemplate=False
        if not os.path.exists(file):
            WriteTemplateFiles(main.config,name,type,main.cur,conn_bundle_type,main.plugin_dir)
            dlg.traceTableValues[row_index][0]=dlg.traceTableValues[row_index][1]
            dlg.traceTableValues[row_index][1]=''
            wroteTemplate=True
        else:
            if dlg.traceTableValues[row_index][1]:
                dlg.traceTableValues[row_index][0]=dlg.traceTableValues[row_index][1]
                dlg.traceTableValues[row_index][1]=''
        
        if dlg.traceTableValues[row_index][3] and dlg.traceTableValues[row_index][2] and not wroteTemplate: # override connection bundle only if template exists before
            if dlg.traceTableValues[row_index][2]!=dlg.traceTableValues[row_index][3]:
                dprint('Changed conn bundle type')
                if debug_enabled(): dprint(dlg.traceTableValues[row_index])
                ExchangeConntypeFiles(main.config,name,type,dlg.traceTableValues[row_index][3],dlg.traceTableValues[row_index][2],main.cur,plugin_dir=main.plugin_dir)
                if debug_enabled(): dprint(dlg.traceTableValues[row_index])
        if dlg.traceTableValues[row_index][3]:
            dlg.traceTableValues[row_index][2]=dlg.traceTableValues[row_index][3]
            dlg.traceTableValues[row_index][3]=''
            
        dprint(dlg.traceTableValues)

        #write to DB
        sql="DELETE FROM public.{}_templates WHERE template={};".format(type,template) # nosec B608
        dprint(sql)
        main.cur.execute(sql)
        if type=='customer':
            description_index=4
        else:
            description_index=3
        if dlg.tableWidget.item(row_index, description_index):
            description=dlg.tableWidget.item(row_index, description_index).text()
        else:
            description=''

        sql="""INSERT INTO public.{}_templates (id, template,template_name,conn_bundle_type,description) VALUES({},{},'{}',{},'{}');\n""".format(# nosec B608
            type,getMaxId(main.cur,type+'_templates')+1,template,template_name,dlg.traceTableValues[row_index][3] if dlg.traceTableValues[row_index][3] else dlg.traceTableValues[row_index][2],description) # nosec B608
        dprint(sql)
        main.cur.execute(sql)
        
        dprint(file)
        main.worker_openTemplate = WorkerOpenModelCmd(file,main.config)
        QThreadPool.globalInstance().start(main.worker_openTemplate) 
        main.worker_openTemplate.signals.error.connect(show_error_message)
        main.worker_openTemplate.signals.progress.connect(main.dlg.update_progress)  
        
        dprint('finished open template')
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_item_selected'), level=MessageInfo)
        
def show_templateDialog(main=False,type=False):
    dprint('Open current row dialog started: ')
    columns=['template','template_name','conn_bundle_type','description']
    headers=[tr('@default','id'), tr('@default','template'),tr('@default','connection_bundles'), tr('@default','description')]
    filter=''
    orderby='ORDER BY template'
    dropdowns=[[2,'public','conn_bundle_types','id','description']]
    trace=True
    save_as=True
    deactivated=[0]
    title=tr('@default','templates')+': '+tr('@default',type)
    table='{}_templates'.format(type)
    
    dlg = TableDialog(title,headers,True,False,save_as,trace,type=getTypeIdByName(type))
    main.dlg_templates = dlg  # keep a reference (a dialog without parent is deleted by the garbage collector)
    dlg.btn_open.clicked.connect(lambda: openTemplate(main,type,dlg))

    dlg.btn_add.clicked.connect(lambda: addTableRowTrace(dlg,dropdowns,trace,deactivated,main.cur))
    dlg.btn_cancel.clicked.connect(lambda: closeDialog(dlg))   
    dlg.btn_ok.clicked.connect(lambda: saveContent(main.plugin_dir,main.cur,main.config,dlg,'',table,columns,filter,dropdowns,trace))
    if save_as:
        dlg.btn_saveAs.clicked.connect(lambda: saveAsTemplate(main.cur,main.config,dlg,table,dropdowns,trace))
    
    dlg.btn_delete.clicked.connect(lambda: deleteTableRowTrace(dlg,trace))
    dlg.traceTableValues=showFilteredTableContent(main.cur,main.conn,dlg,table,columns,'',orderby,dropdowns,trace,deactivated)
   
    if trace:
        dlg.tableWidget.itemChanged.connect(dlg.changeItem)
    dlg.show() 
        
def saveContent(plugin_dir,cur,config,dlg,id,table,columns,filter,dropdowns,trace):
    """" Save table to DB an close dialog"""
    dprint('Save table content to DB an close dialog')
    
    for traceValue in dlg.traceTableValues:
        if checkSpecialCharacters(dlg.traceTableValues[traceValue][1]):
            iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','check_special_characters').format(dlg.traceTableValues[traceValue][1].split('_')[1]), level=MessageInfo)
            return False
                
    table_name="_".join(table.split('_')[0:-1])
    if trace in ['conn_type_trace','bt_conns_trace']:
        oldConnValues_dict={}
        templates=getTemplatesByConnType(cur,config,id) if trace=='conn_type_trace' else getTemplatesByConnBundleType(cur,config,id)
        for template in templates:
            oldConnValues_dict[template['t_name']]=getConnsValues(template['conn_bundle_type_id'],cur)
    
    sql="""DELETE FROM public.{} {} {};\n""".format(table,filter,id) # nosec B608
    dprint(sql)
    maxId=getMaxId(cur,table)
    counter=1
    for row in range(dlg.tableWidget.rowCount()):
        values=getValuesFromTableRow(dlg,dropdowns,row,columns,[])
        dprint(values)
        if not values:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Invalid input!"), level=MessageCritical)
            return False
        sql+="""INSERT INTO public.{} (id{},{}) VALUES({}{}{},{});\n""".format(table,','+filter.split(' ')[1] if id else '',','.join(i for i in columns),maxId+counter,',' if id else '',id,values) # nosec B608
        counter+=1
    dprint(sql)
    try:
        cur.execute(sql)
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
        # the dialog stays open: without a message the edits look saved and are lost when it is closed
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Invalid input!"), level=MessageCritical)
        return False

    if trace in ['conn_type_trace','bt_conns_trace']:
        dprint(dlg.traceTableValues)
        if [True for traceValue in dlg.traceTableValues if 
            dlg.traceTableValues[traceValue][1] and dlg.traceTableValues[traceValue][3] and (dlg.traceTableValues[traceValue][0]!=dlg.traceTableValues[traceValue][1] or dlg.traceTableValues[traceValue][2]!=dlg.traceTableValues[traceValue][3]) or
            dlg.traceTableValues[traceValue][1] and not dlg.traceTableValues[traceValue][0] or 
            dlg.traceTableValues[traceValue][3] and not dlg.traceTableValues[traceValue][2]]:
            dprint('ExchangeConntypeFiles')
            #get changed conn bundle types --> get changed templates
            templates=getTemplatesByConnType(cur,config,id) if trace=='conn_type_trace' else getTemplatesByConnBundleType(cur,config,id)
            for template in templates:
                if debug_enabled(): dprint(template['t_name'])
                if debug_enabled(): dprint(oldConnValues_dict[template['t_name']])
                ExchangeConntypeFiles(config,template['t_name'],template['type'],template['conn_bundle_type_id'],template['conn_bundle_type_id'],cur,oldConnValues=oldConnValues_dict[template['t_name']],plugin_dir=plugin_dir)
        
    elif trace:
        dprint(dlg.traceTableValues)
        # e.g. the empty project template has no template folders
        os.makedirs(config['pathProjects']+config['projectName']+"\\{}_templates".format(table_name), exist_ok=True)
        for traceValue in dlg.traceTableValues:
            writeRenameExchangeConntype(config,cur,dlg,traceValue,table_name,plugin_dir)
        
        #delete templates in directory if they are not in dlg.traceTableValues[traceValue][0]
        dir=config['pathProjects']+config['projectName']+"\\{}_templates".format(table_name)
        files = []
        for file in os.listdir(dir):
            # check only .idm files
            if file.split('.')[0] not in files:
                files.append(file.split('.')[0])
        traceTableFiles=[]
        for traceValue in dlg.traceTableValues: 
            if dlg.traceTableValues[traceValue][1]:
                traceTableFiles.append(dlg.traceTableValues[traceValue][1])
            else:
                traceTableFiles.append(dlg.traceTableValues[traceValue][0])
        dprint(traceTableFiles)
        sql="""SELECT template::text || '_' || template_name AS template_name FROM {}_templates;""".format(table_name) # nosec B608
        cur.execute(sql)
        list_template_names=[i['template_name'] for i in cur.fetchall()]
        dprint(list_template_names)
        for file in files:
            if file not in traceTableFiles and file not in list_template_names:
                if os.path.exists(dir+'\\'+file+'.idm'):
                    os.remove(dir+'\\'+file+'.idm')
                if os.path.exists(dir+'\\'+file+'.idc'):
                    os.remove(dir+'\\'+file+'.idc')
                if os.path.exists(dir+'\\'+file+'.#f.idc'):
                    os.remove(dir+'\\'+file+'.#f.idc')
                if os.path.exists(dir+'\\'+file):
                    shutil.rmtree(dir+'\\'+file)
        
        # reload all layers of the version (the templates are shown in the forms/renderers of customers and energy plants);
        # loadProjectLayers alone would drop the buildings, streets and terrain layers
        if config['versionName']:
            loadVersionLayers(config,cur,plugin_dir)
    dlg.close()

def show_TableCurrentRowDialog(main,table,columns,dropdowns,dlg,id,openFnArg,trace=False):
    """ Show current row in table; openFnArg: 0) table; 1) columns in String; 2) headers in list; 3) filter in String; 4) dropdowns """
    dprint('Open current row dialog started: ')
    columns=openFnArg[1]
    headers=openFnArg[2]
    filter=openFnArg[3]
    orderby=openFnArg[4]
    dropdowns=openFnArg[5]
    trace=openFnArg[8]
    save_as=openFnArg[9]
    deactivated=openFnArg[10]
    if id!=-1:
        id=dlg.tableWidget.item(id, 0).text()
        title=tr('@default',openFnArg[0])+': ' + id
        dlg = TableDialog(title,headers,openFnArg[6],False,save_as,trace,type=getTypeIdByName(openFnArg[7]))
        main.dlg_tableRow = dlg  # keep a reference (a dialog without parent is deleted by the garbage collector)
        if openFnArg[6]:
            dlg.btn_open.clicked.connect(lambda: openFnArg[6](openFnArg[7],dlg,id))
        if columns[0]=='time_h':
            dlg.btn_add.clicked.connect(lambda: addTableRowTrace(dlg,dropdowns,trace,[],main.cur))
        else:
            dlg.btn_add.clicked.connect(lambda: addTableRowTrace(dlg,dropdowns,trace,deactivated,main.cur))
        dlg.btn_cancel.clicked.connect(lambda: closeDialog(dlg))   
        dlg.btn_ok.clicked.connect(lambda: saveContent(main.plugin_dir,main.cur,main.config,dlg,id,openFnArg[0],columns,filter,dropdowns,trace))
        if save_as:
            dlg.btn_saveAs.clicked.connect(lambda: saveAsTemplate(main.cur,main.config,dlg,openFnArg[0],dropdowns,trace))
        
        dlg.btn_delete.clicked.connect(lambda: deleteTableRowTrace(dlg,trace))
        dlg.traceTableValues=showFilteredTableContent(main.cur,main.conn,dlg,openFnArg[0],columns,filter+id,orderby,dropdowns,trace,deactivated)
       
        if trace:
            dlg.tableWidget.itemChanged.connect(dlg.changeItem)
        dlg.show() 
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_item_selected'), level=MessageInfo) 

# free-text columns whose built-in values are shown translated and saved as the key (a user-defined value stays as typed)
TRANSLATED_VALUES={'surface':SURFACES}

# translated: {column: {stored: shown}} of one dialog (show_TableDialog), for values that are no tr_msg text themselves
def displayValue(column,value,translated=None):
    shown=(translated or {}).get(column,{})
    if value in shown:
        return shown[value]
    return tr_msg(value) if value in TRANSLATED_VALUES.get(column,()) else value

def storedValue(column,text,translated=None):
    keys={tr_msg(key):key for key in TRANSLATED_VALUES.get(column,())}
    keys.update({shown:stored for stored,shown in (translated or {}).get(column,{}).items()})
    return keys.get(text.strip(),text) if isinstance(text,str) else text

def setCellDropdowns(dlg,columns,cellDropdowns,translated=None):
    """Dropdowns in single cells of a table (a column dropdown fills the whole column). cellDropdowns:
    {'key': name of the column that identifies the row, 'column': name of the column with the dropdown,
     'rows': {key value: [(stored value, shown text), ...]}}. A number is matched as a number ('0.0' is '0'), a stored
    value that is not in the list is kept as an own entry. getValuesFromTableRow saves the stored value."""
    dlg.cellDropdowns=cellDropdowns
    if not cellDropdowns:
        return
    names=columns[1:-1].split(',')
    key_col,value_col=names.index(cellDropdowns['key']),names.index(cellDropdowns['column'])
    for row in range(dlg.tableWidget.rowCount()):
        key_item=dlg.tableWidget.item(row,key_col)
        choices=cellDropdowns['rows'].get(storedValue(names[key_col],key_item.text(),translated)) if key_item else None
        if not choices:
            continue
        value_item=dlg.tableWidget.item(row,value_col)
        stored=value_item.text().strip() if value_item else ''
        comboBox=QComboBox()
        for value,text in choices:
            comboBox.addItem(text,value)
        index=next((i for i,(value,_text) in enumerate(choices)
                    if value==stored or (isFloat(value) and isFloat(stored) and stored!='' and float(value)==float(stored))),-1)
        if index<0 and stored:
            comboBox.addItem(stored,stored)
            index=comboBox.count()-1
        comboBox.setCurrentIndex(max(index,0))
        dlg.tableWidget.setCellWidget(row,value_col,comboBox)

def showTableContent(cur_dict,conn,dlg,table,dropdowns,columns=None,deactivated=[0]):
    """show table content"""
    dprint('show table content')
    sql='SELECT {} FROM {} ORDER BY id;'.format('*' if columns is None else columns[1:-1],table)# nosec B608
    cur=conn.cursor()
    cur.execute(sql) 
    data = cur.fetchall()
    
    dlg.tableWidget.setRowCount(rowCountDB(table,'',cur_dict))
    
    dropdownItems=getDropDownItems(cur_dict,dropdowns)
    names=columns[1:-1].split(',') if columns else []
    rowPosition = 0
    traceTableValues={}
    for row in data:
        dprint(row)
        if dlg.trace_type:
            traceTableValues[rowPosition]={}
        for col in range(len(row)):
            if col in list([i[0] for i in dropdowns]):
                dprint('dropdown: '+str(col))
                comboBox = QComboBox()
                # the key as the data (as a new row): a fixed value is saved as it is, an id as the number
                for key, text in dropdownItems[col].items():
                    comboBox.addItem(text, key)
                index=comboBox.findData(row[col])
                if index<0:
                    index=next((k for k,text in enumerate(dropdownItems[col].values()) if str(row[col]) == text.split(':')[0]),-1)
                comboBox.setCurrentIndex(index)
                currentText=comboBox.currentText()
                dlg.tableWidget.setCellWidget(rowPosition, col, comboBox)   
                if dlg.trace_type:
                    traceTableValues[rowPosition][col]=[currentText,'']
            else:
                if row[col] is None:
                    value=''
                else:
                    value=str(row[col])
                stored=value
                if col<len(names):
                    value=displayValue(names[col],value,getattr(dlg,'translatedValues',None))
                item=QTableWidgetItem(value)
                if value!=stored:
                    item.setToolTip(stored)
                if col in deactivated:
                    item.setFlags(get_item_flag("ItemIsSelectable") | get_item_flag("ItemIsEnabled"))

                dlg.tableWidget.setItem(rowPosition , col, item)
                if dlg.trace_type:
                    traceTableValues[rowPosition][col]=[value,'']
        rowPosition+=1
    return traceTableValues

def showFilteredTableContent(cur_dict,conn,dlg,table,columns,filter,orderby,dropdowns,trace,deactivated):
    """show filtered table content"""
    dprint('show filtered table content')
    dprint(f'trace:{trace}')
    cur=conn.cursor()
    dlg.tableWidget.setRowCount(rowCountDB(table,filter,cur_dict))
    sql='SELECT {} FROM public.{} {} {} ;'.format(','.join(i for i in columns),table,filter,orderby) # nosec B608
    dprint(sql)
    cur.execute(sql) 
    data = cur.fetchall()
    dprint(data)
    dropdownItems=getDropDownItems(cur_dict,dropdowns)
    rowCount=0
    table_trace={}
    changedConnectionBundleType=''
    changedSimModel=''
    for row in data:
        for col in range(len(row)):
            if col in list([i[0] for i in dropdowns]):
                comboBox = QComboBox()
                for original_key, translated_text in dropdownItems[col].items():
                    comboBox.addItem(translated_text, original_key) # The second argument is the userData
                currentText=''
                if dropdownItems[col]:
                    for original_key, translated_text in dropdownItems[col].items():
                        if translated_text.split(':')[0]==str(row[col]):
                            currentText=translated_text
                comboBox.setCurrentText(currentText)
                if trace in ['conn_type_trace','bt_conns_trace']:
                    changedConnectionBundleType=currentText
                    comboBox.currentTextChanged.connect(dlg.changedDropdownItem)
                elif trace:
                    if col in [2,3]:
                        if col==2:
                            changedConnectionBundleType=currentText
                        if col==3:
                            changedSimModel=currentText
                        comboBox.currentTextChanged.connect(dlg.changedDropdownItem)
                dlg.tableWidget.setCellWidget(rowCount, col, comboBox)   
            else:
                item=QTableWidgetItem()
                if debug_enabled(): dprint(str(row[col]))
                if debug_enabled(): dprint(tr('@default',str(row[col])))
                item.setText(tr('@default',str(row[col])))
                item.setData(Qt.ItemDataRole.UserRole ,str(row[col]))
                if col in deactivated:
                    item.setFlags(get_item_flag("ItemIsSelectable") | get_item_flag("ItemIsEnabled"))
                dlg.tableWidget.setItem(rowCount , col, item)
        if trace in ['conn_type_trace','bt_conns_trace']:
            table_trace[rowCount]= [str(row[0]),'',changedConnectionBundleType.split(':')[0],'']
        elif trace:
            table_trace[rowCount]= [str(row[0])+'_'+str(row[1]),'',changedConnectionBundleType.split(':')[0],'']
            dprint(table_trace)
        rowCount+=1
    dprint(table_trace)
    return table_trace
        
def show_TableDialog(main=False,title='',table='',headers=[],columns='',dropdowns='',importFn=False,ok_fn=False,ok_fn_arg=[],openFn=False,openFnArg=['',[],[],'','',[],False,'',False,False,[0]],trace=False,deactivated=[0],translated=None,cellDropdowns=None):
    """Show types from table in DB"""
    dprint('Manage connection types')
    dprint(ok_fn)
    openBtn=False
    if openFn:
        openBtn=True
    importBtn=False
    if importFn:
        importBtn=True
        
    dlg = TableDialog(title,headers,openBtn,importFn,True,trace)
    dlg.translatedValues = translated
    main.dlg_table = dlg  # keep a reference (a dialog without parent is deleted by the garbage collector)
    dlg.btn_saveAs.clicked.connect(lambda: copyTableRow(main.cur,dlg,dlg.tableWidget.currentRow(),dropdowns,openFn,openFnArg))
    if openFn:
        dlg.btn_open.clicked.connect(lambda: openFn(main,table,columns,dropdowns,dlg,dlg.tableWidget.currentRow(),openFnArg,trace=trace))
    if importFn:
        dlg.btn_import.clicked.connect(lambda: importFn(dlg,table,openFnArg,dropdowns))
    dlg.btn_ok.clicked.connect(lambda: saveTable(main.config,dlg,table,columns,dropdowns,openFnArg,[],ok_fn,ok_fn_arg,trace=trace,main=main))
    dlg.btn_cancel.clicked.connect(lambda: (deleteOrphanSubRows(table,openFnArg,main.cur),closeDialog(dlg)))
    dlg.btn_delete.clicked.connect(lambda: deleteTableRowTrace(dlg,trace))
    dlg.btn_add.clicked.connect(lambda: addTableRowTrace(dlg,dropdowns,trace,[0],main.cur))
    # also here: a dialog closed with its window button leaves the sub rows of a copy behind
    deleteOrphanSubRows(table,openFnArg,main.cur)
    dlg.traceTableValues=showTableContent(main.cur,main.conn,dlg,table,dropdowns,columns=columns,deactivated=deactivated)
    setCellDropdowns(dlg,columns,cellDropdowns,translated)
    dprint(dlg.traceTableValues)
    if trace:
        dlg.tableWidget.itemChanged.connect(dlg.changeItem)
    dlg.show()
    
#columns saved as NULL if the cell is empty
NULLABLE_COLUMNS=['p','mdot','costs','maintenance_pct','lifetime_a','p_max_bar','example',
    'start_price','escalation_pct','interest_pct','period_a','pump_costs_eur7kw','pump_maintenance_pct','pump_lifetime_a','el_profile_file','default_surface','min_bend_radius_m',
    'value','source']+MATERIAL_MECHANICAL_COLUMNS+list(PIPE_TWIN_COLUMNS)+PIPE_SERIES_COLUMNS[1:-1]  # value, source: statics_parameters (an empty limit is not set)

DECIMAL_COMMA=re.compile(r'^\s*[-+]?\d*,\d+\s*$')

def getValuesFromTableRow(dlg,dropdowns,row,columns,checkBoxes):
    values=[]
    p=False
    mdot=False
    for col in range(dlg.tableWidget.columnCount()):
        if col in list([i[0] for i in dropdowns]):
            value=dlg.tableWidget.cellWidget(row, col).currentData()
            if not value:
                value=dlg.tableWidget.cellWidget(row, col).currentText()
            if not value and columns[col].lower() in NULLABLE_COLUMNS:  # the empty entry of an optional dropdown
                value='Null'
                
            dprint(value)
        elif col in checkBoxes:
            dprint('check box')
            value=dlg.tableWidget.cellWidget(row, col).isChecked()
            dprint(value)
        elif getattr(dlg,'cellDropdowns',None) and isinstance(dlg.tableWidget.cellWidget(row,col),QComboBox):
            # a dropdown in a single cell (setCellDropdowns): its stored value
            value=dlg.tableWidget.cellWidget(row,col).currentData()
        else:
            if dlg.tableWidget.item(row,col):
                if debug_enabled(): dprint(dlg.tableWidget.item(row,col).text())
                value=dlg.tableWidget.item(row,col).data(Qt.ItemDataRole.UserRole)
                # a sub table shows the translated value and keeps the stored one in UserRole: an edited cell no longer
                # shows the translation of the stored value, its text is the new value
                if value and dlg.tableWidget.item(row,col).text()!=tr('@default',str(value)):
                    value=None
                if not value or col==0:
                    value=storedValue(columns[col],dlg.tableWidget.item(row,col).text(),getattr(dlg,'translatedValues',None))
                dprint(value)
                if value and columns[col]=='p':
                    p=True
                if value and columns[col]=='mdot':
                    mdot=True
                if not value and (columns[col].lower() in NULLABLE_COLUMNS):
                    value='Null'
            else:
                if columns[col].lower() in NULLABLE_COLUMNS:
                    value='Null'
                else:
                    value=''
        if isinstance(value, str) and ':' in value and value.split(':')[0].isnumeric():
            value=value.split(':')[0]
        # a decimal comma (German locale) would be saved as text and make the INSERT into a numeric column fail
        if isinstance(value, str) and DECIMAL_COMMA.match(value):
            value=value.strip().replace(',','.')
        if col not in checkBoxes and not value and columns[col] not in ['description']:
            return False
        if not isFloat(value) and value!='Null' or columns[col] in ['description']:
            value="'"+value.replace("'","''") + "'" 
        values.append(value)
    if mdot and p:
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("It is not possible to set the pressure and mass flow as boundary!"), level=MessageCritical)
        return False
    return ','.join(str(i) for i in values)
 
 
def saveTable(config,dlg,table,columns,dropdowns,openFnArg,checkBoxes,ok_fn,ok_fn_arg,trace=False,main=None):
    """" Save table to DB an close dialog"""
    dprint('Save table to DB an close dialog')
    sql="""TRUNCATE {} CASCADE;\n""".format(table)# nosec B608
    row_dict={}
    for row in range(dlg.tableWidget.rowCount()):
        values= getValuesFromTableRow(dlg,dropdowns,row,columns[1:-1].split(','),checkBoxes)
        if not values:
            dprint('return')
            return False
        row_dict[int(dlg.tableWidget.item(row, 0).text())]= """INSERT INTO {} {} VALUES ({});""".format(table,columns,values)# nosec B608

    try:
        sql+='\n'.join(dict(sorted(row_dict.items())).values())
        dprint(sql)
        main.cur.execute(sql)
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Invalid input!"), level=MessageCritical)
        return False
    delIfNotInDBIds(table,openFnArg,main.cur)
    if ok_fn:
        dprint('----ok-fn---')
        ok_fn(*ok_fn_arg)
        
    if trace =='building_template':
        dprint(dlg.traceTableValues)
        for row in dlg.traceTableValues:
            if not dlg.traceTableValues[row][1][0] and dlg.traceTableValues[row][1][1]:
                #add default building (located project handling)
                dprint('***added building type***')
                src_dir=config['pathDistricts']+'lib\\ice\\building\\'
                templates_dir=main.plugin_dir+'\\{}\\building_templates\\'.format(main.config['projectName'])
                copyFile(src_dir+'default.idm',templates_dir,templates_dir+'{}.idm'.format(dlg.traceTableValues[row][1][1]))
                copy_tree_filter_extensions_and_folders(src_dir+'default', templates_dir+dlg.traceTableValues[row][1][1])

            elif dlg.traceTableValues[row][1][0] and dlg.traceTableValues[row][1][1]:
                if dlg.traceTableValues[row][1][0]!= dlg.traceTableValues[row][1][1]:
                    #rename building template
                    dprint('***updated building type name***')
                    templates_dir=main.plugin_dir+'\\{}\\building_templates\\'.format(main.config['projectName'])
                    if os.path.exists(templates_dir):
                        file_src=templates_dir+'{}.idm'.format(dlg.traceTableValues[row][1][0])
                        file_tar=templates_dir+'{}.idm'.format(dlg.traceTableValues[row][1][1])
                        try:
                            os.rename(file_src, file_tar)
                            os.rename(templates_dir+'{}'.format(dlg.traceTableValues[row][1][0]), templates_dir+'{}'.format(dlg.traceTableValues[row][1][1]))
                        except Exception:
                            iface.messageBar().pushMessage(tr_msg("Error"), tr('@default','file_not_found').format(file_src), level=MessageCritical)     
    main.dlg.statusMessage.setText(tr('@default','data_saved_successfully'))
    dlg.close()
        
def saveConnectionsTable(dlg,table,columns,dropdowns,openFnArg,checkBoxes,main):
    """ 1) check entries: is value (p,m,T)
        2) updates the changed boundary values in the templates
        3) save the table content in table public.connections"""
    if checkConnsInputValues(dlg):
        updateTemplateBoundaryValues(dlg,main.config,main.cur)
        saveTable(main.config,dlg,table,columns,dropdowns,openFnArg,checkBoxes,False,False,main=main)
        main.dlg.statusMessage.setText(tr('@default','connections_saved_successfully'))
        
def checkConnsInputValues(dlg):
    """is value (p,m,T)"""
    for row in range(dlg.tableWidget.rowCount()):
        if (dlg.tableWidget.cellWidget(row,2).isChecked() and not isNumber(dlg.tableWidget.item(row,5).text()) or #m
            not dlg.tableWidget.cellWidget(row,2).isChecked() and not isNumber(dlg.tableWidget.item(row,4).text()) or #p
            not isNumber(dlg.tableWidget.item(row,3).text())): #T
                iface.messageBar().pushMessage(tr_msg("Error"), tr('@default','please_enter_number_table_row').format(row), level=MessageCritical)
                return False
    return True
         
def addConnectionsTableRow(dlg,dropdowns,row,cur):
    """Insert table row"""
    rowPosition = 0
    # no itemChanged while the row is built: its trace values are added at the end
    dlg.tableWidget.blockSignals(True)
    dlg.tableWidget.insertRow(rowPosition)
    dropdownItems=getDropDownItems(cur,dropdowns)
    values=[]
    for col in range(dlg.tableWidget.columnCount()):
        values.append('')
        if col in list([i[0] for i in dropdowns]):
            comboBox = QComboBox()
            for original_key, translated_text in dropdownItems[col].items():
                comboBox.addItem(translated_text, original_key) # The second argument is the userData
            dlg.tableWidget.setCellWidget(rowPosition, col, comboBox)
            comboBox.currentIndexChanged.connect(dlg.changedDropdownItem)            
        elif col==2:
            checkBox=QCheckBox()
            dlg.tableWidget.setCellWidget(0, col, checkBox)
            checkBox.stateChanged.connect(dlg.changedCheckboxState)
        else:
            if col in [0,5]:
                if col==0:
                    item=QTableWidgetItem(str(getMaxTableId(dlg.tableWidget)+1))
                    item.setFlags(get_item_flag("ItemIsSelectable") | get_item_flag("ItemIsEnabled"))
                else:
                    item=QTableWidgetItem('')
                    item.setFlags(item.flags() & ~qt_item_flag("ItemIsEnabled"))

                dlg.tableWidget.setItem(0,col,item)
            else:
                item=QTableWidgetItem('')
                dlg.tableWidget.setItem(0,col,item)
    dlg.tableWidget.blockSignals(False)
    #add row to dlg.traceTableValues in order to trace the changed values
    for row in reversed(sorted(dlg.traceTableValues)):
        dlg.traceTableValues[row+1]=dlg.traceTableValues[row]
    dprint(dlg.traceTableValues)
    dlg.traceTableValues[0]=['',dlg.tableWidget.item(0,4).text(),'',dlg.tableWidget.item(0,5).text(),'',dlg.tableWidget.item(0,3).text(),'',False,dlg.tableWidget.cellWidget(0,1).currentText().split(':')[0],''] #p_old,p_new,m_old,m_new,t_old,t_new,ctrl_old,ctrl_new,type_old,type_new
    dprint(dlg.traceTableValues)
        
def showConnectionsContent(dlg,dropdowns,conn,cur_dict): 
    """show connections table content"""
    dprint('show connections table content')
    table='connections'
    dlg.tableWidget.setRowCount(rowCountDB(table,'',cur_dict))
    sql='SELECT id,type,p_ctrl,temp,p,mdot,description FROM public.connections ORDER BY id;'
    dprint(sql)
    cur=conn.cursor()
    cur.execute(sql) 
    data = cur.fetchall()
    dropdowns=[[1,'public','prefered_conn_dir','id','name']]
    dropdownItems=getDropDownItems(cur_dict,dropdowns)
    dprint(dropdownItems)
    if debug_enabled(): dprint(list([i[0] for i in dropdowns]))
    rowCount=0

    for row in data:
        dprint('--row--')
        dprint(row)
        for col in range(len(row)):
            dprint('--col--')
            dprint(col)
            if col in list([i[0] for i in dropdowns]):
                comboBox = QComboBox()
                comboBox.addItems(dropdownItems[col].values())
                currentText=''
                if dropdownItems[col]:
                    for dropDownItem in dropdownItems[col].values():
                        if dropDownItem.split(':')[0]==str(row[col]):
                            currentText=dropDownItem
                comboBox.setCurrentText(currentText)
                dlg.tableWidget.setCellWidget(rowCount, col, comboBox)   
                comboBox.currentIndexChanged.connect(dlg.changedDropdownItem)            
            elif col==2:
                checkBox=QCheckBox()
                if row[col]:
                    checkBox.setChecked(True)
                checkBox.stateChanged.connect(dlg.changedCheckboxState)
                dlg.tableWidget.setCellWidget(rowCount, col, checkBox)
            else:
                dprint('--else--')
                dprint(col)
                if debug_enabled(): dprint(row[col])
                item=QTableWidgetItem('' if row[col] is None else str(row[col]))
                if col == 0:
                    item.setFlags(get_item_flag("ItemIsSelectable") | get_item_flag("ItemIsEnabled"))
                elif col == 4 and row[2]:
                    item.setFlags(item.flags() & ~qt_item_flag("ItemIsEnabled"))

                elif col == 5 and row[2] is not None and not row[2]:
                    item.setFlags(item.flags() & ~qt_item_flag("ItemIsEnabled"))

                dlg.tableWidget.setItem(rowCount , col, item)
        
        dlg.traceTableValues[rowCount]= ['' if row[4] is None else str(row[4]),'','' if row[5] is None else str(row[5]),'',str(row[3]),'',row[2],'',str(row[1]),''] #p_old,p_new,m_old,m_new,t_old,t_new,ctrl_old,ctrl_new,type_old,type_new
        rowCount+=1
    dprint(dlg.traceTableValues)
        
def showDefaults(dlg,defaults,template_name,cur,config):
    """show the default values of a table in the GUI"""
    dprint('--showDefaults--')
    dprint(defaults)
    for default in defaults:
        if default['column_name'] in ['template','pipe_bundle_type_id','network','type']:
            if default['column_name'] =='template':
                dropdownItems=getDropDownItems(cur,[[0,'public','{}_templates'.format(template_name),'template','template_name']])
            elif default['column_name'] =='type':
                dropdownItems=getDropDownItems(cur,[[0,'public','{}_types'.format(template_name),'id','type']])
            elif default['column_name'] =='pipe_bundle_type_id':
                dropdownItems=getDropDownItems(cur,[[0,'public','pipe_bundle_types','id','description']])
            elif default['column_name'] =='network':  
                dropdownItems=getDropDownItems(cur,[[0,config['versionName'],'network','id','description']])
            if default['column_name'] in dlg.input:
                dlg.input[default['column_name']].clear()    
                
                try:
                    items={key : text.split(':')[0]+':'+tr("@default",text.split(':')[1]) for key,text in dropdownItems[0].items()}
                except Exception:
                    items={key : tr("@default",text) for key,text in dropdownItems[0].items()}
                
                # Add items to the combobox, storing the original key as user data
                for original_key, translated_text in items.items():
                    dlg.input[default['column_name']].addItem(translated_text, original_key) # The second argument is the userData
                dlg.input[default['column_name']].setCurrentText("".join(i for i in dropdownItems[0].values() if i[0]==default['column_default']))

def writeDefaultsToDB(dlg,table,cur,config,plugin_dir,main):
    """Write default values to DB """
    for input in dlg.input:
        value=""
        try:
            value=dlg.input[input].currentText()
        except Exception:
            # the value goes unquoted into SET DEFAULT: only a finite number passes, also negative or decimal
            text=dlg.input[input].text().strip()
            if re.fullmatch(r'[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?',text):
                value=text
        try:
            value=value.split(':')[0]
        except Exception:
            QgsMessageLog.logMessage(
                traceback.format_exc(),
                "Districts",
                MessageCritical
            )
        if value:
            if value==tr("@default",'no_selection'):
                sql='ALTER TABLE "{}".{} ALTER COLUMN {} DROP DEFAULT;'.format(config['versionName'],table,input) # nosec B608
                dprint(sql)
                cur.execute(sql)    
            else:
                sql='ALTER TABLE "{}".{} ALTER COLUMN {} SET DEFAULT {};'.format(config['versionName'],table,input,value) # nosec B608
                dprint(sql)
                cur.execute(sql)
    dlg.close()

    setupFeatureLayerDialog(table,cur,config,plugin_dir)
    main.dlg.statusMessage.setText(tr('@default','data_saved_successfully'))

