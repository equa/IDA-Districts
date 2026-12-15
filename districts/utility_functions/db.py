from qgis.core import QgsApplication, QgsAuthMethodConfig

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT  
import psycopg2.extras
 
from qgis.utils import iface
from qgis.core import Qgis, QgsMessageLog
from typing import Iterator, Optional,Dict, Any
import io
import subprocess
import os
from pathlib import Path
import tempfile

import traceback
from .compat import MessageCritical, MessageInfo, MessageWarning
from .translations import tr, tr_msg
from .utility import getDistrictsModelerVersion, missingPostgresqlTools, sanitize_pg_identifier
from .debug_log import dprint

#from .dialog import *
#from .layer_visualization import *

def cleanupResultsSensors(cur):
    sql="""DELETE FROM sensors
    WHERE id IN (
        SELECT sensor_id
        FROM sensor_target
        WHERE type = 4
    );"""
    cur.execute(sql)
    
def getParentVersion(cur,version):
    """name of the parent version (public.versionhandling.id_base) of the version, None for a base version or
    if the schema of the parent version does not exist"""
    cur.execute("""SELECT b.name FROM public.versionhandling v
    JOIN public.versionhandling b ON b.id = v.id_base
    JOIN pg_namespace n ON n.nspname = b.name
    WHERE v.name = %s;""", (version,))
    row=cur.fetchone()
    return row['name'] if row else None

def getNetworkVolume(cur,config,networks=None):
    sql="""SELECT sum(innerpipediameter * innerpipediameter*3.1415/4*ST_length(l.geom)) as volume_m3
    FROM "{}".lines l, bundle_pipes bp, pipes p
    WHERE bp.pipe_bundle_type_id=l.pipe_bundle_type_id AND p.id=bp.pipe_id{};""".format(config['versionName'],' AND network IN ({})'.format(','.join(networks)) if networks else '') # nosec B608
    cur.execute(sql)
    return float(cur.fetchone()['volume_m3'])  
    
def getNetworkLength(cur,config,networks=None):
    sql="""SELECT sum(ST_length(geom)) AS length FROM "{}".lines{};""".format(config['versionName'],' WHERE network IN ({})'.format(','.join(networks)) if networks else '') # nosec B608
    cur.execute(sql)
    return float(cur.fetchone()['length'])
    
def getBuildingsEra(cur,config):
    sql="""SELECT sum(ST_area(b.geom)) AS era
    FROM "{}".buildings b, "{}".customers c 
    WHERE ST_dWithIn(b.geom,c.geom,0.001);""".format(config['versionName'],config['versionName']) # nosec B608
    cur.execute(sql)
    return float(cur.fetchone()['era'])
    
def getPipeInfo(cur,config,networks=None):
    sql="""SELECT p.name,sum(ST_length(l.geom)) AS length, innerpipediameter,sum(p.costs*ST_length(l.geom)) as costs
    FROM "{}".lines l, bundle_pipes bp, pipes p
    WHERE l.pipe_bundle_type_id=bp.pipe_bundle_type_id AND bp.pipe_id=p.id {}
    GROUP BY bp.pipe_id,p.name,innerpipediameter
    ORDER BY innerpipediameter;""".format(config['versionName'],' AND network IN ({})'.format(','.join(networks)) if networks else '') # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchall()
    
def getNetworks(cur,config):
    sql="""SELECT id AS network FROM "{}".network ORDER BY id;""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    networks=[str(i['network']) for i in cur.fetchall()]
    return networks
    
def getNetworkInfo(cur,config,network):
    sql="""SELECT n.id AS network, liq_type, liquid, t_freeze, t_ref 
        FROM "{}".network n, liquids l
        WHERE l.id=n.liq_type AND n.id={};""".format(config['versionName'],network) # nosec B608
    cur.execute(sql)
    return cur.fetchone()
    
def setDistrictsModelerVersion2DB(cur,config):
    getDistrictsModelerVersion(config)
    try:
        sql="""TRUNCATE db_info;
INSERT INTO db_info (id,version) VALUES(1,'{}');""".format(getDistrictsModelerVersion(config)) # nosec B608
        cur.execute(sql)  
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
            
def get_pgrouting_major_version(cur):
    """
    Returns the major version of pgRouting as an integer.
    Example: 3 for 3.4.0, 4 for 4.0.0
    """
    cur.execute("SELECT split_part(pgr_version(), '.', 1)::int AS version;") # nosec B608
    version = cur.fetchone()['version']
    return version
    
def getDBIds(column,table,cur):
    """ load the ids from DB table"""
    sql='SELECT {} AS id FROM public.{} GROUP BY {} ORDER BY {};'.format(column,table,column,column) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return list([id['id'] for id in cur.fetchall()])           
        
def delIfNotInDBIds(table,openFnArg,cur):
    """delete entries in subtable, if filter and not listed in DB table """
    if openFnArg:
        filter=openFnArg[3]
        if filter:
            ids=getDBIds('id',table,cur)
            dprint(ids)
            if ids:
                ids=','.join([str(i) for i in ids])
                sql="DELETE FROM public.{} {} NOT IN ({})".format(openFnArg[0],filter[:-1],ids) # nosec B608
            else:
                sql="TRUNCATE public.{} CASCADE;".format(str(openFnArg[0])) # nosec B608
            dprint(sql)
            cur.execute(sql)
  
  
def deleteOrphanSubRows(table,openFnArg,cur):
    """Delete the sub table rows (openFnArg: sub table, ..., filter) whose row in table does not exist: 'Save as'
    writes the sub rows of a copy at once, its row only with OK; left behind, the next row with that id inherits them."""
    if openFnArg and openFnArg[0] and openFnArg[3]:
        column=openFnArg[3].split('WHERE ')[1].split('=')[0].strip()
        cur.execute("DELETE FROM public.{} WHERE {} NOT IN (SELECT id FROM public.{});".format(openFnArg[0],column,table)) # nosec B608

def rowCountDB(table,filter,cur):
    """ Count the rows of table with filter"""
    sql="SELECT count(*) AS count FROM {} {};".format(table,filter) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['count']     

def get_folder_names(directory):
    return [p.name for p in Path(directory).iterdir() if p.is_dir()]

def loadProjectNames(config):
    """load the project names into comboBox selectProject """
    return get_folder_names(config['pathProjects'])
        
def updateProjectNamesList(dlg,config):
    projectNames=loadProjectNames(config)
    dlg.selectProject.blockSignals(True)
    dlg.selectProject.clear()
    dlg.selectProject.addItems(projectNames)
    if config['projectName']:
        dlg.selectProject.setCurrentText(config['projectName'])
    dlg.selectProject.blockSignals(False)
    return projectNames
      
def connectDBPostgres(config,dlg):
    dprint('--connectDBPostgres--')
    conn_postgres=dbConnectPerName(config,"postgres",True)
    dprint(conn_postgres)
    projectNames=None
    if conn_postgres:
        cur_postgres=conn_postgres.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
        projectNames=updateProjectNamesList(dlg,config)
        return [conn_postgres,cur_postgres,projectNames]
    return [False,False,projectNames]
                
def dropDBTriggers(cur,config,lastLoad=False):
    sql=''
    no_trigger_table=['invoked_sf']
    if config['lastVersionName'] if lastLoad else config['versionName']:
        for table in getDBTableNames(cur,config):
            if table not in no_trigger_table:
                sql+="""DROP TRIGGER IF EXISTS my_insert_trigger ON "{}".{};\n""".format(config['lastVersionName'] if lastLoad else config['versionName'],table) # nosec B608
                sql+="""DROP TRIGGER IF EXISTS my_delete_trigger ON "{}".{};\n""".format(config['lastVersionName'] if lastLoad else config['versionName'],table) # nosec B608
                sql+="""DROP TRIGGER IF EXISTS my_truncate_trigger ON "{}".{};\n""".format(config['lastVersionName'] if lastLoad else config['versionName'],table) # nosec B608
                sql+="""DROP TRIGGER IF EXISTS column_update_trigger ON "{}".{};\n""".format(config['lastVersionName'] if lastLoad else config['versionName'],table) # nosec B608
        if sql:
            dprint(sql)
            cur.execute(sql)

def insertDBTriggers(cur,config):
    sql=''
    no_trigger_table=['invoked_sf']
    if config['versionName']:
        for table in getDBTableNames(cur,config):
            if table not in no_trigger_table:
                sql+="""CREATE TRIGGER my_insert_trigger
AFTER INSERT ON "{}".{}
FOR EACH ROW
EXECUTE FUNCTION my_trigger_insert_function();\n""".format(config['versionName'],table) # nosec B608
                sql+="""CREATE TRIGGER my_delete_trigger
AFTER DELETE ON "{}".{}
FOR EACH ROW
EXECUTE FUNCTION my_trigger_delete_function();\n""".format(config['versionName'],table) # nosec B608
                sql+="""CREATE TRIGGER my_truncate_trigger
AFTER TRUNCATE ON "{}".{}
FOR EACH STATEMENT
EXECUTE FUNCTION my_trigger_truncate_function();\n""".format(config['versionName'],table) # nosec B608
                sql+="""CREATE TRIGGER column_update_trigger
AFTER UPDATE ON "{}".{}
FOR EACH ROW
EXECUTE FUNCTION my_trigger_update_function();\n""".format(config['versionName'],table) # nosec B608

        if sql:
            dprint(sql)
            cur.execute(sql)
    
def getDBTableNames(cur,config):
    sql="""SELECT table_name
FROM information_schema.tables
WHERE table_schema = '{}'
    AND table_type = 'BASE TABLE';""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    return [table['table_name'] for table in cur.fetchall()]
            
def getMaxIdAcrossSchemas(config,cur,table_name):
    sql="""SELECT * FROM get_highest_id_across_schemas('{}', (SELECT array_agg(name) FROM get_version_tree('{}'))) AS max_id;""".format(table_name,config['versionName']) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['max_id']
    
def dbColumnDataType(cur,version,table,col):
    sql="""SELECT column_name, data_type 
    FROM information_schema.columns 
    WHERE table_schema = '{}' 
    AND table_name = '{}' 
    AND column_name = '{}';""".format(version,table,col) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['data_type']
    
def dbColumnIsNumeric(cur,version,table,col):
    if dbColumnDataType(cur,version,table,col) in ['integer', 'numeric', 'decimal', 'double precision', 'real', 'smallint']:
        return True
    else:
        return False
    
def copy_schema(baseName,new_versionName,config,cur,plugin_dir,username,password):
    """copy schema"""
    # checked first: the base schema is renamed before psql restores it, a missing psql would leave it renamed
    missing = missingPostgresqlTools(config['pathPostgresql'])
    if missing:
        raise RuntimeError(tr_msg('{} not found in {}. Please set the PostgreSQL path (the folder that contains bin) in the plugin settings.').format(
            ', '.join(missing), os.path.join(config['pathPostgresql'] or '', 'bin')))
    env = os.environ.copy()
    env["PGPASSWORD"] = password
    
    schema = sanitize_pg_identifier(baseName)

    cmd = [
        f"{config['pathPostgresql']}bin\\pg_dump",
        "-U", username,
        "-h", config['host'],
        "-p", str(config['port']),
        "-d", config['projectName'],
        "-n", schema
    ]

    with open(os.path.join(tempfile.gettempdir(), "dump_schema.sql"), "w", encoding="utf-8") as f:
        subprocess.call(cmd, env=env, stdout=f) # nosec B603
    
    sql = 'ALTER SCHEMA "'+baseName+'" RENAME TO "'+new_versionName+'" ;' # nosec B608
    dprint(sql)
    cur.execute(sql)           
    
    sql="DROP EVENT TRIGGER IF EXISTS prevent_column_alter;"
    dprint(sql)
    cur.execute(sql)
    
    cmd = [
        f"{config['pathPostgresql']}bin\\psql",
        "-d", config['projectName'],
        "-h", config['host'],
        "-p", str(config['port']),
        "-U", username,
        "-f", f"{tempfile.gettempdir()}\\dump_schema.sql"
    ]

    subprocess.call(cmd, env=env) # nosec B603
    
    sql="""CREATE EVENT TRIGGER prevent_column_alter
ON ddl_command_start  -- Triggered before the DDL command is executed
WHEN TAG IN ('ALTER TABLE')
EXECUTE FUNCTION restrict_column_alterations();"""
    dprint(sql)
    cur.execute(sql)
        
def setSeqIdToMax(seq,table,col,cur):
    sql="""SELECT setval('{}', (SELECT COALESCE(MAX({}), 1) FROM {}));""".format(seq,col,table) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchone()['setval']

def getTimeDiff(cur,config,table,col,order_col):
    sql="""SELECT EXTRACT(EPOCH FROM (next_time.time-start_time.time)) AS diff 
    FROM (SELECT {} AS time FROM "{}".{} ORDER BY {},{}{} LIMIT 1) start_time,
        (SELECT {}  AS time FROM "{}".{} ORDER BY {},{}{} LIMIT 1 OFFSET 1) next_time;""".format(col,config['versionName'],table,order_col,'segment,' if 'line_' in table and col in ['p','temp'] else '',col,col,config['versionName'],table,order_col,'segment,' if 'line_' in table and col in ['p','temp'] else '',col) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchone()['diff']
    
def getAvergageByMode(mode,cur,config,table):
    """return value in seconds"""
    if mode=='Hourly average':
        return 'hour'
    elif mode=='Daily average':
        return 'day'
    elif mode=='Monthly average':
        return 'month'
    elif mode=='Values':
        return getTimeDiff(cur,config,table,'time','fid')/3600
        
def featureCount(cur,config,network,type):
    sql="""SELECT count(*) FROM "{}".{}s WHERE {}=ANY(network);""".format(config['versionName'],type,network) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['count']

def streetsCount(cur,config):
    sql="""SELECT count(*) FROM "{}".streets;""".format(config['versionName'])# nosec B608
    cur.execute(sql)
    return cur.fetchone()['count']

def getDecoupledFeatureCompPerFeature(feature,cur,config):
    sql="""SELECT f_dec.comp_name
    FROM "{}".{}s f, "{}".feature_decoupling f_dec
    WHERE f.id={} AND f.template=f_dec.template AND f_dec.type='{}';""".format(config['versionName'],feature['feature'],config['versionName'],feature['id'],feature['feature']) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [i['comp_name'] for i in cur.fetchall()]
    
def getDecoupledFeatureCompPerTemplate(config,cur,template):
    sql="""SELECT f_dec.comp_name
    FROM "{}".feature_decoupling f_dec
    WHERE {}=f_dec.template AND f_dec.type='customer';""".format(config['versionName'],template) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [i['comp_name'] for i in cur.fetchall()]

def getUsedDecoupledFeatureTemplates(usedFeatureTemplates,cur,config,submodel,cosims):
    templates=[]
    for cosim in cosims:
        sql="""(SELECT 'customer' AS feature,f.template, CASE WHEN s_m.submodel::int={} THEN TRUE ELSE FALSE END AS network_side
    FROM "{}".customers f, "{}".lines l,"{}".submodels s_m
    WHERE ({} = f.submodel AND {} = ANY (l.submodel) OR {} = f.submodel AND {} = ANY (l.submodel)) AND ST_DWithin(l.geom,s_m.geom,0.001)
    GROUP BY feature,f.template, network_side)
UNION 
(SELECT 'energy_plant' AS feature,f.template, CASE WHEN s_m.submodel::int={} THEN TRUE ELSE FALSE END AS network_side
    FROM "{}".energy_plants f, "{}".lines l,"{}".submodels s_m
    WHERE ({} = f.submodel AND {} = ANY (l.submodel) OR {} = f.submodel AND {} = ANY (l.submodel)) AND ST_DWithin(l.geom,s_m.geom,0.001)
    GROUP BY feature,f.template, network_side)
ORDER BY feature,template;""".format(submodel,config['versionName'],config['versionName'],config['versionName'],cosim,submodel,submodel,cosim,# nosec B608
            submodel,config['versionName'],config['versionName'],config['versionName'],cosim,submodel,submodel,cosim) # nosec B608
        dprint(sql)
        cur.execute(sql)
        decoupled_templates=[{'feature': i['feature'], 'template': i['template'], 'template_name':j['template_name'], 'network_side': i['network_side']} 
            for i in cur.fetchall() for j in usedFeatureTemplates if i['feature']==j['feature'] and i['template']==j['template']]
        templates.extend([at for at in decoupled_templates if at not in templates])
    dprint(templates)
    return templates
    
def getFeatureDecIds(config,cur,submodel,cosims):
    fids=[]
    for cosim in cosims:
        sql="""(SELECT 'customer' AS feature, f.template, f.id, f.submodel, s_m.submodel AS cosim, CASE WHEN s_m.submodel::int={} THEN TRUE ELSE FALSE END AS network_side
    FROM "{}".customers f, "{}".customer_connections f_conns, "{}".lines l, "{}".submodels s_m
    WHERE ST_DWithin(l.geom,s_m.geom,0.001) AND f.id=f_conns.cid AND l.id=f_conns.lid AND ({} = f.submodel AND {} = ANY (l.submodel) OR {} = f.submodel AND {} = ANY (l.submodel)))
UNION 
(SELECT 'energy_plant' AS feature, f.template, f.id, f.submodel, s_m.submodel AS cosim, CASE WHEN s_m.submodel::int={} THEN TRUE ELSE FALSE END AS network_side
    FROM "{}".energy_plants f, "{}".energy_plant_connections f_conns, "{}".lines l, "{}".submodels s_m
    WHERE ST_DWithin(l.geom,s_m.geom,0.001) AND f.id=f_conns.epid AND l.id=f_conns.lid AND ({} = f.submodel AND {} = ANY (l.submodel) OR {} = f.submodel AND {} = ANY (l.submodel)))
ORDER BY feature,id;""".format(submodel,config['versionName'],config['versionName'],config['versionName'],config['versionName'],cosim,submodel,submodel,cosim,# nosec B608
            submodel,config['versionName'],config['versionName'],config['versionName'],config['versionName'],cosim,submodel,submodel,cosim) # nosec B608
        dprint(sql)
        
        cur.execute(sql)
        fids.extend([i for i in cur.fetchall() if i not in fids])
    return fids

def getFeatureIdFromName(config,cur,feature):
    sql="""SELECT id FROM type WHERE replace(lower(name),' ','_')='{}';""".format(feature) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchone()['id']
    
def getUsedNetworks(cur,config):
    sql="""(
    SELECT network FROM "{}".lines GROUP BY network
    UNION
    SELECT unnest(network) AS network FROM "{}".customers GROUP BY network
    UNION
    SELECT unnest(network) AS network FROM "{}".energy_plants GROUP BY network
)
ORDER BY network;""".format(config['versionName'],config['versionName'],config['versionName']) # nosec B608
    cur.execute(sql)
    networks=[str(i['network']) for i in cur.fetchall()]
    return networks
    
def getLineNetworks(cur,config):
    sql="""SELECT network FROM "{}".lines GROUP BY network ORDER BY network;""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    networks=[i['network'] for i in cur.fetchall()]
    return networks

def getLineSubmodels(cur,config):
    sql="""SELECT unnest(submodel) as submodels FROM "{}".lines GROUP BY submodels ORDER BY submodels;""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    submodels=[i['submodels'] for i in cur.fetchall()]
    return submodels
    
def getFeatureSubmodels(cur,config,type):
    sql="""SELECT submodel FROM "{}".{}s GROUP BY submodel ORDER BY submodel;""".format(config['versionName'],type) # nosec B608
    cur.execute(sql)
    submodels=[i['submodel'] for i in cur.fetchall()]
    return submodels

def getUsedFeatureTemplates(cur,config,network=None):
    network_filter= " AND {} = ANY(f.network)".format(network) if network else ""  
    sql="""(SELECT 'customer' AS feature, f.template, f_t.template_name
    FROM "{}".customers f,customer_templates f_t 
    WHERE f.template=f_t.template{}
    GROUP BY f.template,f_t.template_name)
UNION
(SELECT 'energy_plant' AS feature,f.template,f_t.template_name
    FROM "{}".energy_plants f, energy_plant_templates f_t
    WHERE f.template=f_t.template{}
    GROUP BY f.template,f_t.template_name)
ORDER BY feature,template;""".format(config['versionName'],network_filter,config['versionName'],network_filter) # nosec B608
    cur.execute(sql)
    return cur.fetchall()
    
def getUsedFilteredFeatureTemplates(feature_type,cur,config):
    sql="""SELECT f.template, f_t.template_name
    FROM "{}".{}s f,{}_templates f_t 
    WHERE f.template=f_t.template
    GROUP BY f.template,f_t.template_name;""".format(config['versionName'],feature_type,feature_type) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchall()
    
def getUsedSubmodels(cur,config):
    sql="""(
    SELECT unnest(submodel) AS submodel FROM "{}".lines GROUP BY submodel
    UNION
    SELECT submodel FROM "{}".customers GROUP BY submodel
    UNION
    SELECT submodel FROM "{}".energy_plants GROUP BY submodel
)
ORDER BY submodel;""".format(config['versionName'],config['versionName'],config['versionName']) # nosec B608
    cur.execute(sql)
    submodels=[str(i['submodel']) for i in cur.fetchall()]
    return submodels
    
def getUsedNetworkSubmodels(cur,config):
    sql="""(
    SELECT unnest(submodel) AS submodel FROM "{}".lines GROUP BY submodel
    UNION
    SELECT c.submodel
        FROM "{}".customers c, customer_templates c_t
        WHERE c_t.template=c.template AND c_t.conn_bundle_type NOT IN 
            (SELECT b_t_conns.conn_bundle_type_id
                FROM connections c, bundle_type_conns b_t_conns, connection_type_connections conn_t_conns
                WHERE b_t_conns.conn_type_id=conn_t_conns.connection_type_id AND conn_t_conns.connection_id=c.id AND c.type IN (3,4,5,6,7,8,9,10)
                GROUP BY b_t_conns.conn_bundle_type_id)
        GROUP BY c.submodel,conn_bundle_type
    UNION
    SELECT submodel FROM "{}".energy_plants GROUP BY submodel
)
ORDER BY submodel;""".format(config['versionName'],config['versionName'],config['versionName']) # nosec B608
    cur.execute(sql)
    submodels=[str(i['submodel']) for i in cur.fetchall()]
    return submodels

def getTemplateNamesFilteredByCustomerIds(cur,config,cids):
    sql="""SELECT c_t.template::text||'_'||c_t.template_name  AS template_name
    FROM "{}".customers c, customer_templates c_t
    WHERE c.id IN ({}) AND c.template=c_t.template
    GROUP BY c_t.template::text||'_'||c_t.template_name;""".format(config['versionName'],','.join([str(i) for i in cids])) # nosec B608
    cur.execute(sql)
    template_names=[str(i['template_name']) for i in cur.fetchall()]
    return template_names

def getPlantIds(cur,config,network=None):
    sql="""SELECT id FROM "{}".energy_plants{};""".format(config['versionName'],'' if network is None else ' WHERE {} = ANY (network)'.format(network)) # nosec B608
    cur.execute(sql)
    ids=[str(i['id']) for i in cur.fetchall()]
    return ids
    
def getLineIds(cur,config,network=None):
    sql="""SELECT id FROM "{}".lines{};""".format(config['versionName'],'' if network is None else ' WHERE network IN ({})'.format(','.join(network))) # nosec B608
    cur.execute(sql)
    ids=[str(i['id']) for i in cur.fetchall()]
    return ids
 
def getUsedBuildingSubmodels(cur,config):
    sql="""SELECT submodel FROM "{}".buildings WHERE submodel IS NOT NULL GROUP BY submodel ORDER BY submodel;""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    submodels=[str(i['submodel']) for i in cur.fetchall()]
    return submodels
    
def getFeatureIdsPerSubmodelAndTypename(submodel,type,cur,config):
    sql="""SELECT id FROM "{}".{}s WHERE submodel={};""".format(config['versionName'],type,submodel) # nosec B608
    cur.execute(sql)
    return [id['id'] for id in cur.fetchall()]

def getSubmodelPerFeatureIdTypename(id,feature,cur,config):
    sql="""SELECT submodel FROM "{}".{}s WHERE id={};""".format(config['versionName'],feature.replace(" ","_"),id) # nosec B608
    cur.execute(sql)
    return cur.fetchone()
    
def getDrawnSubmodels(cur,config):
    sql="""SELECT id FROM "{}".submodels;""".format(config['versionName']) # nosec B608
    cur.execute(sql)
    submodels=[i['id'] for i in cur.fetchall()]
    if len(submodels)==0:
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("No simulation model has been build yet!"), level=MessageInfo)
        return False
    else:
        return submodels
        
def getSupervisorySubmodel(cur,config):
    sql="""SELECT submodel FROM supervisory_ctrl;"""
    cur.execute(sql)
    return cur.fetchone()
            
def getNetworkSubmodels(cur,config,networks):
    """Get submodels of a list of networks based on lines"""
    sql="""SELECT unnest(submodel) AS submodel FROM "{}".lines WHERE network IN ({}) GROUP BY submodel ORDER BY submodel;""".format(config['versionName'], ','.join([i for i in networks])) # nosec B608
    dprint(sql)
    cur.execute(sql)
    submodels=[str(i['submodel']) for i in cur.fetchall()]
    return submodels

def getNetworkBySubmodel(cur,config,submodel):
    sql="""SELECT network from "{}".lines WHERE {} = ANY (submodel) GROUP BY network;""".format(config['versionName'],submodel) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [str(i['network']) for i in cur.fetchall()] 
    
def checkTableNameExists(cur,config,table):
    sql="""SELECT EXISTS (
    SELECT FROM information_schema.tables 
    WHERE  table_schema = '{}'
    AND    table_name   = '{}'
    );""".format(config['versionName'],table)# nosec B608
    cur.execute(sql)
    return cur.fetchone()['exists']
    
def getNetworkFromLineId(cur,config,lid):
    sql="""SELECT network FROM "{}".lines WHERE id={};""".format(config['versionName'],lid)# nosec B608
    cur.execute(sql)
    return cur.fetchone()['network']
   
def getProjectVersionNames(cur):
    sql="SELECT nspname FROM pg_catalog.pg_namespace WHERE nspname NOT IN ('topology','temp','streets_help_topo','public','pg_toast','pg_catalog','information_schema');"# nosec B608
    cur.execute(sql)
    versionNames=[]
    for version in cur.fetchall():
        versionNames.append(version['nspname'])
    return versionNames
    
def getClimateData(cur,config,errorMsg):
    """ get climate data from DB"""
    dprint('get climate data')
    if checkDBVersionConnected(config,errorMsg):
        sql='SELECT name, longitude, latitude,file_name AS filename ,timezone,height FROM "{}".climate;'.format(config['versionName']) # nosec B608
        dprint(sql)
        cur.execute(sql)
        return cur.fetchone()

def getMaxTableValue(cur,version,table,colmn):
    sql="""SELECT max("{}") AS value FROM "{}".{};""".format(colmn,version,table) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinTableValue(cur,version,table,colmn):
    sql="""SELECT min("{}") AS value FROM "{}".{};""".format(colmn,version,table) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinTimeTableValue(mode,cur,config,table,colmn,starttime,endtime):
    if mode=='Min':
        return getMinMinTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Max':
        return getMinMaxTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Average':
        return getMinValueAvgTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Sum':
        return getMinSumTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Last value':
        return getMinLastTimeValue(cur,config,table,colmn,endtime)
    elif mode=='First value':
        return getMinFirstTimeValue(cur,config,table,colmn,starttime)
    elif mode=='Hourly average':
        return getMinAvgTimeValue('hour',cur,config,table,colmn,starttime,endtime)
    elif mode=='Values':
        return getMinMinTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Daily average':
        return getMinAvgTimeValue('day',cur,config,table,colmn,starttime,endtime)
    elif mode=='Monthly average':
        return getMinAvgTimeValue('month',cur,config,table,colmn,starttime,endtime)
        
def getMaxTimeTableValue(mode,cur,config,table,colmn,starttime,endtime):
    if mode=='Min':
        return getMaxMinTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Max':
        return getMaxMaxTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Average':
        return getMaxValueAvgTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Sum':
        return getMaxSumTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Last value':
        return getMaxLastTimeValue(cur,config,table,colmn,endtime)
    elif mode=='First value':
        return getMaxFirstTimeValue(cur,config,table,colmn,starttime)
    elif mode=='Values':
        return getMaxMaxTimeValue(cur,config,table,colmn,starttime,endtime)
    elif mode=='Hourly average':
        return getMaxAvgTimeValue('hour',cur,config,table,colmn,starttime,endtime)
    elif mode=='Daily average':
        return getMaxAvgTimeValue('day',cur,config,table,colmn,starttime,endtime)
    elif mode=='Monthly average':
        return getMaxAvgTimeValue('month',cur,config,table,colmn,starttime,endtime)
        
def getMinMinTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,min("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']

def getMinMaxTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,max("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinValueAvgTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,avg("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinSumTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,sum("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinLastTimeValue(cur,config,table,colmn,endtime):
    sql="""WITH sub AS(
    SELECT DISTINCT ON (fid) 
        fid,"${}" AS value
    FROM "{}".{}
    WHERE time = '{}'
    ORDER BY fid,time DESC
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,endtime) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinFirstTimeValue(cur,config,table,colmn,starttime):
    sql="""WITH sub AS(
    SELECT DISTINCT ON (fid) 
        fid,"${}" AS value
    FROM "{}".{}
    WHERE time = '{}'
    ORDER BY fid,time ASC
)
SELECT min(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMinAvgTimeValue(mode,cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,date_trunc('{}', time) AS time, avg("${}") AS value
        FROM "{}".{}
        WHERE time BETWEEN '{}' AND '{}'
        GROUP BY date_trunc('{}', time),fid{}
        ORDER BY date_trunc('{}', time), fid
)
SELECT min(value) AS value FROM sub;""".format(mode,colmn,config['versionName'],table,starttime,endtime,mode,', segment' if 'line_' in table and colmn in ['p','temp'] else '',mode) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxMinTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,min("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']

def getMaxMaxTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,max("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxValueAvgTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,avg("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxSumTimeValue(cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,sum("${}") AS value FROM "{}".{} WHERE time>='{}' AND time <='{}' GROUP BY fid{}
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime,endtime,', segment' if 'line_' in table and colmn in ['p','temp'] else '') # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxLastTimeValue(cur,config,table,colmn,endtime):
    sql="""WITH sub AS(
    SELECT DISTINCT ON (fid) 
        fid,"${}" AS value
    FROM "{}".{}
    WHERE time = '{}'
    ORDER BY fid,time DESC
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,endtime) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxFirstTimeValue(cur,config,table,colmn,starttime):
    sql="""WITH sub AS(
    SELECT DISTINCT ON (fid) 
        fid,"${}" AS value
    FROM "{}".{}
    WHERE time = '{}'
    ORDER BY fid,time ASC
)
SELECT max(value) AS value FROM sub;""".format(colmn,config['versionName'],table,starttime) # nosec B608
    cur.execute(sql)
    return cur.fetchone()['value']

def getMaxAvgTimeValue(mode,cur,config,table,colmn,starttime,endtime):
    sql="""WITH sub AS(
    SELECT fid,date_trunc('{}', time) AS time, avg("${}") AS value
        FROM "{}".{}
        WHERE time BETWEEN '{}' AND '{}'
        GROUP BY date_trunc('{}', time),fid{}
        ORDER BY date_trunc('{}', time), fid
)
SELECT max(value) AS value FROM sub;""".format(mode,colmn,config['versionName'],table,starttime,endtime,mode,', segment' if 'line_' in table and colmn in ['p','temp'] else '',mode) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchone()['value']
    
def getMaxId(cur,table_name):
    """return highest connections id"""
    sql="SELECT max(id) AS max FROM public.{};".format(table_name) # nosec B608
    cur.execute(sql)
    id=cur.fetchone()
    if id['max'] is not None:
        return id['max']
    else:
        return 0
        
def getMaxIdSchema(cur,table_name,schema):
    """return highest connections id"""
    sql="""SELECT max(id) AS max_id FROM "{}".{};""".format(schema,table_name) # nosec B608
    cur.execute(sql)
    id=cur.fetchone()
    if id['max_id'] is not None:
        return id['max_id']
    else:
        return 0
        
def checkDBVersionConnected(config,errorMsg):
    """ Check if connected to DB version"""
    dprint('check version connection')
    if config['versionName']:
        dprint('connected to version!')
        return True
    else:
        dprint('not connected to version!')
        if errorMsg:
            iface.messageBar().pushMessage(tr_msg("Warning"), tr('@default','no_db_connection'), level=MessageWarning)
        return False
        
# application_name of the plugin's own connections (pg_stat_activity): with the process id of this QGIS,
# so that closeIdleDistrictsConnections only ends connections of this QGIS instance
DISTRICTS_APPLICATION_NAME='Districts plugin (QGIS pid {})'.format(os.getpid())

def closeIdleDistrictsConnections(cur_postgres,dbName=None,idle_seconds=0):
    """End the idle connections of this QGIS instance's Districts plugin on the server (pg_terminate_backend),
    e.g. connections of closed dialogs/finished workers that were not closed. Only connections in state 'idle'
    (not in a transaction, no running query) for at least idle_seconds; dbName: only connections to this database.
    The calling connection (cur_postgres) is never ended. Returns the number of ended connections."""
    sql="""SELECT count(pg_terminate_backend(pid)) AS n FROM pg_stat_activity
WHERE application_name = %s AND state = 'idle' AND pid <> pg_backend_pid()
  AND state_change < now() - make_interval(secs => %s)"""
    params=[DISTRICTS_APPLICATION_NAME,idle_seconds]
    if dbName:
        sql+=" AND datname = %s"
        params.append(dbName)
    try:
        cur_postgres.execute(sql+";",params)
        n=cur_postgres.fetchone()
        n=(n['n'] if isinstance(n,dict) else n[0]) if n else 0
        if n:
            QgsMessageLog.logMessage("{} idle Districts DB connection(s) closed{}".format(n," ("+dbName+")" if dbName else ""),"Districts",MessageInfo)
        return n
    except Exception:
        QgsMessageLog.logMessage(traceback.format_exc(),"Districts",MessageWarning)
        return 0

def dbConnect(config,errorMsg):
    conn=None     
    try:
        auth_cfg = QgsAuthMethodConfig()
        QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)
        conn = psycopg2.connect(
            host=config['host'],
            database=config['projectName'],
            port=int(config['port']),
            user=auth_cfg.config("username"),
            password=auth_cfg.config("password"),
            connect_timeout=5,
            application_name=DISTRICTS_APPLICATION_NAME)
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    except Exception as e:
        logDBConnectionError(config,config['projectName'],e)
        if errorMsg:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("DB connection to {}:{}/{} has failed! Propably wrong password, user name or project does not exists! See message log 'Districts' for details.").format(
                config['host'],config['port'],config['projectName']), level=MessageCritical)
    return conn

def logDBConnectionError(config,dbName,error):
    """log the reason of a failed DB connection (server, database and the error of the server)"""
    QgsMessageLog.logMessage(
        "DB connection to {}:{}/{} has failed: {}".format(config.get('host'),config.get('port'),dbName,str(error).strip()),
        "Districts",
        MessageWarning
    )
    
def dbConnectProvidePwdUser(config,signals_error,pwd,user):
    conn=None      
    try:
        conn = psycopg2.connect(
            host=config['host'],
            database=config['projectName'],
            port=int(config['port']),
            user=user,
            password=pwd,
            connect_timeout=1,
            application_name=DISTRICTS_APPLICATION_NAME)
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    except Exception as e:
        dprint("DB connection has failed:",e)
        if signals_error:
            signals_error.emit(str(e))
    return conn
    
def dbConnectPerName(config,dbName,errorMsg):
    conn=""
    try:
        auth_cfg = QgsAuthMethodConfig()
        QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)
        conn = psycopg2.connect(
            host=config['host'],
            database=dbName,
            port=int(config['port']),
            user=auth_cfg.config("username"),
            password=auth_cfg.config("password"),
            connect_timeout=1,
            application_name=DISTRICTS_APPLICATION_NAME)
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    except Exception as e:
        logDBConnectionError(config,dbName,e)
        if errorMsg:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("DB connection to {}:{}/{} has failed! Propably wrong password or user name. See message log 'Districts' for details.").format(
                config['host'],config['port'],dbName), level=MessageCritical)
    return conn
    
def getTemplateNames(cur,feature,seperator=':'):
    sql="""SELECT template::text || '{}' || template_name AS template_names FROM {}_templates ORDER BY template;""".format(seperator,feature) # nosec B608
    cur.execute(sql)
    return [i['template_names'] for i in cur.fetchall()]
    
def getLineTypeNames(cur):
    sql="""SELECT type::text || ':' || type_name AS type_names FROM line_types ORDER BY type;"""
    cur.execute(sql)
    return [i['type_names'] for i in cur.fetchall()] 
    
def getPipeBundleNames(cur):
    sql="""SELECT id::text || ':' ||description AS pipe_bundle_names FROM pipe_bundle_types ORDER BY id; """
    cur.execute(sql)
    return [i['pipe_bundle_names'] for i in cur.fetchall()]
    
def getTemplateName(cur,template_name,template_id):
    sql="""SELECT template::text || '_' || template_name AS template_names FROM {} WHERE template={} ORDER BY template;""".format(template_name,template_id) # nosec B608
    cur.execute(sql)
    return [i['template_names'] for i in cur.fetchall()]
    
def getTemplateNameByTemplateId(cur,template_id,feature_type):
    sql="""SELECT template_name FROM {}_templates WHERE template={};""".format(feature_type,template_id) # nosec B608
    cur.execute(sql)
    try:
        return cur.fetchone()['template_name']
    except Exception:
        return ''
    
def loadProjectNamesCheckDistricts(cur,config):
    """load the project names into comboBox selectProject """
    dprint('--loadProjectNames--')
    project_names=[]
    if cur:
        cur.execute('SELECT datname FROM pg_database WHERE datistemplate = false;')
        db_names =list(cur.fetchall())
        dprint(db_names)
        for db in db_names:
            conn=dbConnectPerName(config,db['datname'],False)
            if conn:
                dprint(conn)
                cur = conn.cursor()
                cur.execute("""SELECT EXISTS (
                               SELECT * FROM information_schema.tables 
                               WHERE  table_schema = 'public'
                               AND    table_name   = 'customer_templates'
                               );""")
                if "True" in str(cur.fetchone()):
                    project_names.append(db['datname'])
                conn.close()
        dprint(project_names)
    return project_names
        
def checkDBName(nameDb,projectNames):
    """Check if the DB name already exists """
    if nameDb not in projectNames:
        return True
    else:
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("DB already exists!"), level=MessageCritical)
        return False
        
def getFilteredDropDownItems(cur,dropdown):
    """dropdowns: [table,id,name,filter_column,filter_value]"""
    sql='SELECT {} AS key,{} AS name FROM public.{} WHERE {}={};'.format(dropdown[1],dropdown[2],dropdown[0],dropdown[3],dropdown[4]) # nosec B608
    dprint(sql)
    cur.execute(sql) 
    dropdown_data = cur.fetchall()
    dprint(dropdown_data)
    dropdownItems=[str(i['key'])+':'+i['name'] for i in dropdown_data]
    return dropdownItems

def getFilteredNotInDropDownItems(cur,dropdowns):
    dropdownItems={}
    for id,version,table,column,name,filter in dropdowns:
        dprint(getFilteredNotInDropDownItems)
        filter="WHERE id NOT IN({}) ".format(','.join([str(i) for i in filter]))    
        sql='SELECT {} AS key,{} AS name FROM "{}".{} {};'.format(column,name,version,table,filter) # nosec B608
        dprint(sql)
        cur.execute(sql) 
        dropdown_data = cur.fetchall()
        dropdownItems[id]=[str(i['key'])+':'+i['name'] for i in dropdown_data]
    return dropdownItems
    
def getDropDownItems(cur,dropdowns):
    """{column: {key: text}} of the dropdowns [column, schema, table, key column, name column] or, with fixed values,
    [column, None, (values)] (shown translated, saved as the value)"""
    dropdownItems={}
    for spec in dropdowns:
        if len(spec)==3:
            dropdownItems[spec[0]]={value: tr_msg(value) for value in spec[2]}
            continue
        id,version,table,column,name=spec
        sql='SELECT {} AS key,{} AS name FROM "{}".{};'.format(column,name,version,table) # nosec B608
        dprint(sql)
        cur.execute(sql)
        dropdown_data = cur.fetchall()
        dropdownItems[id]={i['key'] : str(i['key'])+':'+tr('@default',i['name']) for i in dropdown_data}
    return dropdownItems
    
def getFilteredDropDownItemNames(cur,dropdowns):
    dropdownItems={}
    for id,version,table,name,filter in dropdowns:
        dprint(filter)
        if filter:
            filter="WHERE id IN({}) ".format(','.join([str(i) for i in filter]))
            sql='SELECT {} AS name FROM "{}".{} {}ORDER BY id;'.format(name,version,table,filter) # nosec B608
            dprint(sql)
            cur.execute(sql) 
            dropdown_data = cur.fetchall()
            dropdownItems[id]={i['name'] : str(i['name']) for i in dropdown_data}
        else:
            dropdownItems[id]={}
    return dropdownItems

def getFilteredNotInDropDownItemNames(cur,dropdowns):
    dropdownItems={}
    for id,version,table,name,filter in dropdowns:
        dprint(filter)
        if filter:
            filter="WHERE id NOT IN({}) ".format(','.join([str(i) for i in filter]))
            sql='SELECT {} AS name FROM "{}".{} {}ORDER BY id;'.format(name,version,table,filter) # nosec B608
            dprint(sql)
            cur.execute(sql) 
            dropdown_data = cur.fetchall()
            dropdownItems[id]=[str(i['name']) for i in dropdown_data]
        else:
            dropdownItems[id]=[]
    return dropdownItems
    
def getDropDownItemNames(cur,dropdowns):
    dropdownItems={}
    for id,version,table,name in dropdowns:         
        sql='SELECT {} AS name FROM "{}".{} ORDER BY id;'.format(name,version,table) # nosec B608
        dprint(sql)
        cur.execute(sql) 
        dropdown_data = cur.fetchall()
        dropdownItems[id]=[str(i['name']) for i in dropdown_data]
    return dropdownItems
    
def getConnValue(cur,bundle,sequence):
    """Sequence of connection_id"""
    sql="""SELECT b_t_conns.conn_bundle_type_id, b_t_conns.sequence, b_t_conns.conn_type_id, conn_t_conns.sequence, conns.temp,conns.p, conns.mdot,conns.type, b_t_conns.conn_type_id
    FROM connections conns, bundle_type_conns b_t_conns, connection_type_connections conn_t_conns
    WHERE b_t_conns.conn_bundle_type_id = {} AND conn_t_conns.sequence={} AND conn_t_conns.connection_id=conns.id AND b_t_conns.conn_type_id=conn_t_conns.connection_type_id
    ORDER BY b_t_conns.sequence, conn_t_conns.sequence;""".format(bundle, sequence) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return cur.fetchall()

def getPipeBundleTypesDB(cur):
    sql="""SELECT pipe_bundle_type_id,ARRAY_AGG (ARRAY[sequence::int,pipe_id::int,ambient::int] ORDER BY sequence) AS pipe
    FROM bundle_pipes 
    GROUP BY pipe_bundle_type_id 
    ORDER BY pipe_bundle_type_id ASC; """
    cur.execute(sql)
    return { bundle['pipe_bundle_type_id']: bundle['pipe'] for bundle in cur.fetchall()}
    
def getTemplatesInfo(feature,cur):
    if feature in ['line','junction']:
        sql="""SELECT id, type, id::text||':'||type AS name
    FROM {}_types ORDER BY id; """.format(feature) # nosec B608
    else:
        sql="""SELECT template, template_name, template::text||':'||template_name AS name
    FROM {}_templates ORDER BY template; """.format(feature) # nosec B608
    cur.execute(sql)
    return cur.fetchall()    
    
def getTemplates(type,cur):
    """ get all templates of type """
    sql='SELECT template FROM public.{}_templates;'.format(type) # nosec B608
    cur.execute(sql)
    return [str(i['template']) for i in cur.fetchall()]    
        
def getTableIds(cur,version,table,column):
    sql="""SELECT {} FROM "{}".{}""".format(column,version,table) # nosec B608
    cur.execute(sql)
    return cur.fetchall()
    
def clean_csv_value(value: Optional[Any]) -> str:
    if value is None:
        return r'\N'
    return str(value).replace('\n', '\\n')


class StringIteratorIO(io.TextIOBase):
    def __init__(self, iter: Iterator[str]):
        self._iter = iter
        self._buff = ''

    def readable(self) -> bool:
        return True

    def _read1(self, n: Optional[int] = None) -> str:
        while not self._buff:
            try:
                self._buff = next(self._iter)
            except StopIteration:
                break
        ret = self._buff[:n]
        self._buff = self._buff[len(ret):]
        return ret

    def read(self, n: Optional[int] = None) -> str:
        line = []
        if n is None or n < 0:
            while True:
                m = self._read1()
                if not m:
                    break
                line.append(m)
        else:
            while n > 0:
                m = self._read1(n)
                if not m:
                    break
                n -= len(m)
                line.append(m)
        return ''.join(line)
    
def getResultVars(cur,config,feature,type):
    """type=='m' --> measurements; type=='s' --> simulation data"""
    if feature=='energy_plant':
        feature='energy'
        col=3
    else:
        col=2
    sql="""SELECT split_part(table_name,'_{}_',2) AS var
    FROM information_schema.tables 
    WHERE table_schema = '{}' AND split_part(table_name,'_',{})='{}' AND split_part(table_name,'_',1)='{}' AND NOT split_part(table_name,'_{}_',2) LIKE '%_vis';""".format(type,config['versionName'],col,type,feature,type) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [var['var'] for var in cur.fetchall()]
    
def getResultTimeRange(cur,schema,table):
    """(min(time), max(time)) of a result table, None if the table does not exist or has no rows.
    With an index on (fid, time, ...) (the result tables have one) the first and last time of each feature are read from the index
    (loose index scan over the fids): a few ms instead of a full table scan of up to millions of rows (seconds without cache)"""
    cur.execute("""SELECT c.oid IS NOT NULL AS table_exists, EXISTS (
        SELECT 1 FROM pg_index i
            JOIN pg_attribute a1 ON a1.attrelid=i.indrelid AND a1.attnum=i.indkey[0]
            JOIN pg_attribute a2 ON a2.attrelid=i.indrelid AND a2.attnum=i.indkey[1]
            WHERE i.indrelid=c.oid AND a1.attname='fid' AND a2.attname='time') AS fid_time_index
    FROM (SELECT to_regclass(%s) AS oid) c;""",('"{}"."{}"'.format(schema,table),))
    row=cur.fetchone()
    if not row['table_exists']:
        return None
    if row['fid_time_index']:
        sql="""WITH RECURSIVE f AS (
    SELECT min(fid) AS fid FROM "{s}"."{t}"
    UNION ALL
    SELECT (SELECT min(fid) FROM "{s}"."{t}" WHERE fid>f.fid) FROM f WHERE f.fid IS NOT NULL
)
SELECT min((SELECT min(time) FROM "{s}"."{t}" WHERE fid=f.fid)) AS min,
       max((SELECT max(time) FROM "{s}"."{t}" WHERE fid=f.fid)) AS max
    FROM f WHERE f.fid IS NOT NULL;""".format(s=schema,t=table) # nosec B608
    else:
        sql='SELECT min(time) AS min, max(time) AS max FROM "{}"."{}";'.format(schema,table) # nosec B608
    cur.execute(sql)
    row=cur.fetchone()
    return (row['min'],row['max']) if row and row['min'] is not None else None

def getTableAttr(cur,config,feature,withoutID=False):
    sql="""SELECT column_name 
    FROM information_schema.columns 
    WHERE table_name = '{}s' AND table_schema='{}';""".format(feature,config['versionName']) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [attr['column_name'] for attr in cur.fetchall() if ((False if attr['column_name']=='id' else True) if withoutID else True)]


def getTableNumericAttr(cur,config,feature,withoutID=False):
    sql="""SELECT column_name 
    FROM information_schema.columns 
    WHERE table_name = '{}s' AND table_schema='{}' 
        AND data_type IN ('integer','numeric','double precision','real','smallint','bigint');""".format(feature,config['versionName']) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return [attr['column_name'] for attr in cur.fetchall() if ((False if attr['column_name']=='id' else True) if withoutID else True)]

def getDBColumnInfo(cur,schema,table):
    sql="""SELECT
    column_name,
    data_type,
    is_nullable,
    column_default
FROM information_schema.columns
WHERE table_schema = '{}'
  AND table_name = '{}'
ORDER BY ordinal_position;""".format(schema,table) # nosec B608
    dprint(sql)
    cur.execute(sql)
    return {i['column_name']: {'data_type': i['data_type'],'column_default': i['column_default']} for i in cur.fetchall()}

#mechanical properties of the materials (pipe statics): Young's modulus [N/mm2], coefficient of thermal expansion [1/K],
#yield strength [N/mm2], Poisson's ratio [-]; optional (NULL), projects created before do not have the columns
MATERIAL_MECHANICAL_COLUMNS=['youngs_modulus_n7mm2','thermal_expansion_17kelvin','yield_strength_n7mm2','poissons_ratio']
MATERIAL_COLUMNS=['name','thermal_conductivity_w7mkelvin','specific_heat_j7kgkelvin','density_kg7m3']+MATERIAL_MECHANICAL_COLUMNS

def addMissingColumns(cur,table,columns):
    """Adds the columns {name: type} which the table of the schema public does not have. The table is only altered if
    a column is missing (ALTER TABLE waits for every other connection reading the table), in one statement (the event
    trigger restrict_column_alterations fails on a query with more than one ALTER TABLE)."""
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s;""",(table,))
    existing=[i['column_name'] for i in cur.fetchall()]
    missing=['ADD COLUMN IF NOT EXISTS {} {}'.format(col,typ) for col,typ in columns.items() if col not in existing]
    if missing:
        cur.execute('ALTER TABLE public.{} {};'.format(table,', '.join(missing))) # nosec B608

def ensureMaterialMechanicalColumns(cur):
    """Adds the mechanical properties to public.materials of projects created before (the values stay empty)."""
    addMissingColumns(cur,'materials',{col: 'numeric' for col in MATERIAL_MECHANICAL_COLUMNS})

#pipes: series = pipes of one product line (the pipe sizing chooses among the pipes of the series, without a series among the
#pipes of the same construction); casing_construction_id = shared casing of a twin pipe (two pipes of a pipe bundle with the
#same casing; its layers from the axis outwards: foam body (radius), casing wall); the construction of such a pipe is the
#carrier pipe only. Both optional (NULL), projects created before do not have the columns
PIPE_TWIN_COLUMNS={'series': 'text', 'casing_construction_id': 'integer'}

def ensurePipeTwinColumns(cur):
    """Adds the series and the twin pipe casing to public.pipes of projects created before (the values stay empty)."""
    addMissingColumns(cur,'pipes',PIPE_TWIN_COLUMNS)

def pipeTwinSelect(cur,alias='p'):
    """Select list of the series, the twin pipe casing and the bend radius of the pipes; NULL for the columns the DB of the
    cursor does not have."""
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'pipes';""")
    existing=[i['column_name'] for i in cur.fetchall()]
    return ', '.join('{}.{}'.format(alias,col) if col in existing else 'NULL AS {}'.format(col) for col in list(PIPE_TWIN_COLUMNS)+['min_bend_radius_m'])

#product data per series (pipe statics); the same tables as in DB_projectTablesDefault.txt
PIPE_SERIES_SYSTEM_TYPES=['rigid_single','rigid_twin','bare_plastic','flexible_plastic','flexible_metal']
PIPE_SERIES_COLUMNS=['name','system_type','standard','t_max_continuous_c','t_max_peak_c','t_min_c','sigma_ax_max_n7mm2','safety_factor','description']
PIPE_SERIES_TABLES_SQL="""CREATE TABLE IF NOT EXISTS public.pipe_series
(
  id serial,
  name text NOT NULL UNIQUE,
  system_type text CHECK (system_type IN ({})),
  standard text,
  t_max_continuous_c numeric,
  t_max_peak_c numeric,
  t_min_c numeric,
  sigma_ax_max_n7mm2 numeric,
  safety_factor numeric,
  description text,
  CONSTRAINT pipe_series_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.pipe_series_pressure_ratings
(
  id serial,
  series_id integer NOT NULL,
  years numeric,
  temperature_c numeric,
  pressure_bar numeric,
  CONSTRAINT pipe_series_pressure_ratings_pkey PRIMARY KEY (id)
);""".format(','.join("'{}'".format(t) for t in PIPE_SERIES_SYSTEM_TYPES))

def ensurePipeSeriesTables(cur):
    """Creates the series tables and pipes.min_bend_radius_m in projects created before, and a series row (empty system
    type) for every series text of the pipes without one; no pipe is changed."""
    ensurePipeTwinColumns(cur)
    cur.execute("""SELECT count(*) AS n FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('pipe_series','pipe_series_pressure_ratings');""")
    if cur.fetchone()['n']<2:
        cur.execute(PIPE_SERIES_TABLES_SQL)
    addMissingColumns(cur,'pipes',{'min_bend_radius_m': 'numeric'})
    cur.execute("""INSERT INTO public.pipe_series (name) SELECT DISTINCT p.series FROM public.pipes p
    WHERE COALESCE(p.series,'') <> '' AND NOT EXISTS (SELECT 1 FROM public.pipe_series s WHERE s.name = p.series);""")

def pipeSeriesNames(cur):
    """{id: name} of the series."""
    cur.execute("""SELECT id, name FROM public.pipe_series;""")
    return {row['id']: row['name'] for row in cur.fetchall()}

def renamePipeSeries(cur,old_names):
    """After the series dialog: the pipes follow a renamed series (pipes.series is the series name, not its id), otherwise
    the next upgrade would create the old name again."""
    for sid,name in pipeSeriesNames(cur).items():
        if sid in old_names and old_names[sid]!=name:
            cur.execute("""UPDATE public.pipes SET series = %s WHERE series = %s;""",(name,old_names[sid]))

def materialMechanicalSelect(cur,alias='m'):
    """Select list of the mechanical properties of the materials; NULL for the columns the DB of the cursor does not have
    (resources are read from other, possibly older projects)."""
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'materials';""")
    existing=[i['column_name'] for i in cur.fetchall()]
    return ', '.join('{}.{}'.format(alias,col) if col in existing else 'NULL AS {}'.format(col) for col in MATERIAL_MECHANICAL_COLUMNS)

def materialInsertSql(row,name_key='name'):
    """INSERT of a material from a row with the material columns (missing or empty values are NULL)."""
    values=["'{}'".format((row.get(name_key) or '').replace("'","''"))]
    values+=['NULL' if row.get(col) is None else str(row[col]) for col in MATERIAL_COLUMNS[1:]]
    return "INSERT INTO materials ({}) VALUES ({});".format(','.join(MATERIAL_COLUMNS),','.join(values)) # nosec B608

