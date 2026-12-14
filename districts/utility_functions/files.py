from .translations import tr_msg
import os
import json
import shutil
from .compat import MessageCritical
from .db import getUsedFeatureTemplates
from .ida_components import (
    countOpenCloseBrackets, getCompClass, getCompName, getCompTemplate, getIDAListComponents, getModelType,
    getParName, modelLanguage, pListToCompString,
)
from .utility import (
    getIDADistrictsVersion, getIDAVersion, listToBracketsString, long_path, rmtree_long_path, safe_eval, strToDict,
)
from qgis.core import Qgis, QgsMessageLog

import tempfile
import traceback
from .debug_log import dprint, debug_enabled

def districtsModelerTempDir():
    temp_folder = tempfile.gettempdir().replace('/',"\\")+'\\'
    createDir(temp_folder,'ida_districts')
    return temp_folder + 'ida_districts\\'

def collect_files_by_extension(root_folder: str, extension: str):
    """
    Recursively collect all files with a specific extension from a folder tree.

    Args:
        root_folder (str): Root directory to start searching from.
        extension (str): File extension (e.g. '.txt' or 'txt').

    Returns:
        List[str]: List of full file paths matching the extension.
    """
    if not extension.startswith('.'):
        extension = '.' + extension

    matched_files = []

    for dirpath, _, filenames in os.walk(root_folder):
        for filename in filenames:
            if filename.endswith(extension):
                full_path = os.path.join(dirpath, filename)
                matched_files.append(full_path)

    return matched_files
    
def replace_in_files(folder_path, filename, replace_string, new_string):
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if file == filename:
                file_path = os.path.join(root, file)

                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read()

                    new_content = content.replace(replace_string, new_string)

                    if content != new_content:
                        with open(file_path, 'w', encoding='utf-8') as f:
                            f.write(new_content)
                        dprint(f"Ersetzt in: {file_path}")
                    else:
                        pass
                        dprint(f"Kein Treffer in: {file_path}")

                except Exception:
                    QgsMessageLog.logMessage(
                        traceback.format_exc(),
                        "Districts",
                        MessageCritical
                    )
                    
def replace_in_file(file_path, old_string, new_string):
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            content = file.read()

        if old_string in content:
            content = content.replace(old_string, new_string)
            with open(file_path, 'w', encoding='utf-8') as file:
                file.write(content)
            dprint(f"Updated: {file_path}")
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )

def replace_in_folder(root_folder, old_string, new_string, file_extensions=None, exclude_filenames=None):
    for dirpath, _, filenames in os.walk(long_path(root_folder)):
        for filename in filenames:
            if exclude_filenames and filename in exclude_filenames:
                continue
            if file_extensions is None or filename.endswith(tuple(file_extensions)):
                full_path = os.path.join(dirpath, filename)
                replace_in_file(full_path, old_string, new_string)
                
def writeMacroSFIdm(config,cur,dir):
    filedata=[""";IDA {} Data UTF-8
(DOCUMENT-HEADER :TYPE DISTRICTS-MACRO :D "Districts macro" :APP (DISTRICTS :VER {})) """.format(getIDAVersion(config),getIDADistrictsVersion(config))]

    if config['versionName']:
        sql='SELECT id,sf,vars FROM "{}".invoked_sf;'.format(config['versionName']) # nosec B608
        cur.execute(sql)
        sf_ids=cur.fetchall()     
        dprint(sf_ids)
        filedata+=["""\n((SOURCE-FILE :DOCUMENT-PATH {} :SF {} :N "SOURCE-FILE-{}" :T SOURCE-FILE :COL T){})""".format(i['sf'],i['sf'],i['id'],''.join([" (:VAR :N {} :T GENERIC)".format(j) for j in i['vars'] ])) for i in sf_ids if i['vars'] is not None]
    writeToFileFromList(filedata,dir,dir+'\\sf-macro.idm') 
    dprint(dir)
                
def writeMacroSFIdc(config,cur,dir):     
    filedata=[""";IDA {} Data UTF-8
(DOCUMENT-HEADER :TYPE SCHEMA :PAGE-WIDTH 178 :PAGE-HEIGHT 97) 
(SELF-FRAME :AT ((352 190)) :R (342 176) :SLOT (:SELF) :DATA MACRO-OBJECT) """.format(getIDAVersion(config))]
    if config['versionName']:
        sql='SELECT id,sf FROM "{}".invoked_sf;'.format(config['versionName']) # nosec B608
        cur.execute(sql)
        sf_ids=cur.fetchall()
        filedata+=["""\n(EQUATION-FRAME :AT ((50 {})) :R (20 20) :ICON "sys:source-file.ids" :SLOT ("SOURCE-FILE-{}") :NAME "SOURCE-FILE-{}" :DATA SOURCE-FILE :D "SOURCE-FILE")""".format(30+counter*48,i['id'],i['id']) for counter,i in enumerate(sf_ids,1)]
    writeToFileFromList(filedata,dir,dir+'\\sf-macro.idc')
    
def readAndReplaceFileToList(file,replaceDict):
    data=[]
    if os.path.exists(file):
        with open(file, "r") as myfile:   
            for line in myfile:
                if line:
                    for replaceKey in replaceDict:
                        line=line.replace(replaceKey,replaceDict[replaceKey])
                    if line.endswith('\n'):            
                        data.append(line)
                    else:
                        data.append(line+'\n')
    return data
    
def readFileToList(file):
    data=[]
    if os.path.exists(file):
        with open(file, "r") as myfile:   
            for line in myfile:
                if line:
                    if line.endswith('\n'):            
                        data.append(line)
                    else:
                        data.append(line+'\n')
    return data
        
def loadProjectConfig(config,project_name=None,signals=False):
    name=project_name if project_name else config['projectName']
    if not name:
        # no project selected: same result as for a missing config file (callers access ['srid'])
        return {'srid':''}
    config_f="{}{}\\configProject.txt".format(config['pathProjects'],name)
    if not os.path.exists(config_f):
        if signals:
            signals.error.emit(tr_msg('Failed to load project config!'))
        return {'srid':''}
    with open(config_f, "r") as myfile:
        return strToDict(myfile.read())
            
def writeProjectConfig(config,db_name,configProject):
    config_path=config_f="{}{}".format(config['pathProjects'],db_name)
    config_f=config_path+"\\configProject.txt"
    if os.path.exists(config_path):
        with open(config_f, "w") as myfile:   
            myfile.write(str(configProject))
            
def writeRequestedOutputs(config,requestedOutputs):
    file=config['pathProjects']+config['projectName']+"\\requestedOutputs.txt"
    with open(file, "w") as myfile:   
        myfile.write(str(requestedOutputs))
        
KPI_CONVENTION_FILE="kpi_convention.json"
# 2: plant supply KPIs counted as heat into the network (result-ui-fixes); no file: built before, plant heat in Qsup_cold_ep
PLANT_KPI_SIGN=2

def writeKpiConvention(config):
    path=os.path.join(config['pathProjects']+config['projectName'],'versions',config['versionName'],KPI_CONVENTION_FILE)
    with open(path,'w') as myfile:
        json.dump({'plant_kpi_sign': PLANT_KPI_SIGN},myfile)

def loadKpiConvention(config):
    """plant_kpi_sign of the version's last network build, 1 for a build without the file"""
    path=os.path.join(config['pathProjects']+config['projectName'],'versions',config['versionName'],KPI_CONVENTION_FILE)
    try:
        with open(path) as myfile:
            return json.load(myfile).get('plant_kpi_sign',1)
    except (OSError,ValueError):
        return 1

def writeSimulatedOutputs(config,simulatedOutputs):
    file=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']+"\\simulatedOutputs.txt"
    with open(file, "w") as myfile:   
        myfile.write(str(simulatedOutputs))
        
def writeInvokedOutputs(config,invokedOutputs):
    file=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']+"\\invokedOutputs.txt"
    with open(file, "w") as myfile:   
        myfile.write(str(invokedOutputs))
            
def loadRequestedOutputs(plugin_dir,config):
    requestedOutputs=""
    if config['projectName']:
        dir=config['pathProjects']+config['projectName']
        file="{}\\requestedOutputs.txt".format(dir)
        if os.path.exists(file):
            dprint(file)
            with open(file, "r") as myfile:   
                for line in myfile:        
                    requestedOutputs+=line
        else:
            #load from template in data center plugin if file does not exists
            file_template=plugin_dir+"\\config\\requestedOutputs_template.txt"
            if os.path.exists(file_template):
                dprint(file_template)
                with open(file_template, "r") as myfile:   
                    for line in myfile:        
                        requestedOutputs+=line
        dprint(requestedOutputs)
        requestedOutputs=withDefaultOutputs(strToDict(requestedOutputs),plugin_dir)
    else:
        dprint('No project name')
        pass
    return requestedOutputs

def withDefaultOutputs(requestedOutputs,plugin_dir):
    """Fills keys added after the project was created with the template's value (False for outputs)."""
    file_template=os.path.join(plugin_dir,'config','requestedOutputs_template.txt')
    if not isinstance(requestedOutputs,dict) or not os.path.exists(file_template):
        return requestedOutputs
    with open(file_template, "r") as myfile:
        defaults=strToDict(myfile.read())
    return {**defaults,**requestedOutputs}
    
def loadSimulatedOutputs(config):
    simulatedOutputs=""
    if config['projectName']:
        dir=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']
        file="{}\\simulatedOutputs.txt".format(dir)
        if os.path.exists(file):
            dprint(file)
            with open(file, "r") as myfile:   
                for line in myfile:        
                    simulatedOutputs+=line
        else:
            return False
        dprint(simulatedOutputs)
        simulatedOutputs=strToDict(simulatedOutputs)
    else:
        dprint('No project name')
        pass
    return simulatedOutputs
    
# outputs written into the invoked customer and plant models; a change needs the templates invoked again
FEATURE_OUTPUTS={'customers': ('power_c','temp_c','p_c','mdot_c','heatbalance_c','troom_c','ppump_c','energy_c'),
    'energy_plants': ('power_ep','temp_ep','p_ep','mdot_ep','ppump_ep','energy_ep')}

def featureOutputs(feature_type,requestedOutputs):
    """record of the outputs a customer or plant model is invoked with (feature_type 'customers' or 'energy_plants')"""
    return {key: bool(requestedOutputs.get(key)) for key in FEATURE_OUTPUTS[feature_type]}

def loadInvokedOutputs(config):
    invokedOutputs=""
    if config['projectName']:
        dir=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']
        file="{}\\invokedOutputs.txt".format(dir)
        if os.path.exists(file):
            dprint(file)
            with open(file, "r") as myfile:   
                for line in myfile:        
                    invokedOutputs+=line
        else:
            return {'customers': {}, 'lines': {}, 'energy_plants': {}}
        invokedOutputs=safe_eval(invokedOutputs)
        dprint(invokedOutputs)
    else:
        dprint('No project name')
        pass
    return invokedOutputs
    
def writeModellingSettings(config,modellingSettings):
    file=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']+"\\modellingSettings.txt"
    with open(file, "w") as myfile:   
        myfile.write(str(modellingSettings))
        
def writeNetworkSimData(config,modellingSettings):
    file=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']+"\\networkSimData.txt"
    with open(file, "w") as myfile:   
        myfile.write(str(modellingSettings))
            
def loadModellingSettings(plugin_dir,config):
    modellingSettings=""
    if config['projectName']:
        dir=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']
        file="{}\\modellingSettings.txt".format(dir)
        if os.path.exists(file):
            dprint(file)
            with open(file, "r") as myfile:   
                for line in myfile:        
                    modellingSettings+=line
        else:
            #load from template in data center plugin if file does not exists
            file_template=plugin_dir+"\\config\\modellingSettings_template.txt"
            if os.path.exists(file_template):
                dprint(file_template)
                with open(file_template, "r") as myfile:   
                    for line in myfile:        
                        modellingSettings+=line
        dprint(modellingSettings)
        modellingSettings=strToDict(modellingSettings)
    else:
        dprint('No project name')
        pass
    return modellingSettings
    
def loadNetworkSimData(plugin_dir,config):
    networkSimData=""
    if config['projectName']:
        dir=config['pathProjects']+config['projectName']+"\\versions\\"+config['versionName']
        file="{}\\networkSimData.txt".format(dir)
        if os.path.exists(file):
            dprint(file)
            with open(file, "r") as myfile:   
                for line in myfile:        
                    networkSimData+=line
        else:
            #load from template in data center plugin if file does not exists
            file_template=plugin_dir+"\\config\\networkSimData_template.txt"
            if os.path.exists(file_template):
                dprint(file_template)
                with open(file_template, "r") as myfile:   
                    for line in myfile:        
                        networkSimData+=line
        dprint(networkSimData)
        networkSimData=strToDict(networkSimData)
    else:
        dprint('No project name')
        pass
    return networkSimData    
        
def createDir(dir,name,delete=False):
    """ makes a new folder if it does not exists"""
    if os.path.exists(dir):
        dir = os.path.join(dir,name)
        if not os.path.exists(dir):
            os.mkdir(dir)  
        elif os.path.exists(dir) and delete:
            rmtree_long_path(dir)
            os.mkdir(dir)             

def getDirFiles(dir,extension):
    return [f for f in os.listdir(dir) if os.path.isfile(os.path.join(dir, f)) and os.path.join(dir, f).endswith(extension)]

def getNetworkFileSubmodels(dir):
    return ['_'.join(f.split('_')[1:]).split('.idm')[0] for f in getDirFiles(dir,'.idm') if f.split('_')[0]=='network']
    
def getBuildingFileSubmodels(dir):
    return ['_'.join(f.split('_')[1:]).split('.idm')[0] for f in getDirFiles(dir,'.idm') if f.split('_')[0]=='building']

def createSubDir(dir):
    """ makes a new folder and subfolders if it does not exists"""
    if not os.path.exists(dir):
        os.makedirs(dir)  
            
def removeFilesInDir(dir):
    if os.path.exists(dir):
        for root, dirs, files in os.walk(dir, topdown=False):
            for name in files:
                os.remove(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
                
def writePropertyListIDMToFile(plist,dir,file,config):
    dprint(dir)
    if os.path.exists(dir):
        dprint(file)
        with open(file,'w') as myfile:
            myfile.write(';IDA {} Data UTF-8\n'.format(getIDAVersion(config)))
            for comp in plist:
                dprint(comp)
                myfile.write(pListToCompString(comp,0)+'\n')
 
def writePropertyListIDCToFile(plist,dir,file,config):
    dprint(dir)
    if os.path.exists(dir):
        dprint(file)
        with open(file,'w') as myfile:
            myfile.write(';IDA {} Form UTF-8\n'.format(getIDAVersion(config)))
            for comp in plist:
                myfile.write(pListToCompString(comp,0)+'\n')
                
def readFileToString(file,skipFirstLine=True):
    data=''
    i=0 if skipFirstLine else 1
    if os.path.exists(file):
        with open(file, "r") as myfile:
            for line in myfile:
                if i!=0:
                    data+=line
                i+=1
    dprint(data)
    return data
    
def idaLayout(data,file):
    """an IDA model or form (.idm, .idc, .ids) with the component paths of the configured installation's layout"""
    if not str(file).lower().endswith(('.idm','.idc','.ids')):
        return data
    from qgis.PyQt.QtCore import QSettings
    from .ida_layout import layoutPaths
    return layoutPaths(data,QSettings().value('districts/pathDistricts',''))

def writeToFile(data,dir,file):
    """ write data to file in dir"""
    dprint(dir)
    if os.path.exists(dir):
        dprint(file)
        with open(file,'w') as myfile:
            myfile.write(idaLayout(data,file)) 
            
def writeToFileFromList(data,dir,file):
    """ write data to file in dir"""
    dprint(dir)
    if os.path.exists(dir):
        dprint(file)
        with open(file,'w') as myfile:
            for line in data:
                myfile.write(idaLayout(line,file)) 
            
def appendToFile(data,dir,file):
    """ write data to file in dir"""
    dprint(dir)
    if os.path.exists(dir):
        dprint(file)
        with open(file,'a') as myfile:
            myfile.write(idaLayout(data,file)) 
            
def checkFilePathExists(title,file_path):
    if not title:
        title="ERROR"
    if os.path.exists(file_path):
        return True
    else:
        #iface.messageBar().pushMessage(title, "File not found: {}!".format(file_path), level=MessageCritical)
        return False
 
def checkDirExists(title,dir):
    if not title:
        title="ERROR"
    if os.path.exists(dir):
        return True
    else:
        #iface.messageBar().pushMessage(title, "Directory not found: {}!".format(dir), level=MessageCritical)
        return False
        
def copyFile(src_file,dst_dir,dst_file):
    """Copy a file within given directory"""
    if checkFilePathExists(False,src_file):
        if checkDirExists(False,dst_dir):
            shutil.copy(src_file,dst_file)

def getSFList(pList,sf=[]):
    for comp in pList:
        dprint(comp)
        if getCompClass(comp)=='SOURCE-FILE':
            dprint('++++SF++++')
            dprint(comp)
            if comp not in sf:
                sf.append(comp)
    dprint(sf)                
    return sf
    
def getUsedtemplatesFDict(plugin_dir,cur,config):
    usedFeaturetemplates=getUsedFeatureTemplates(cur,config)
    dprint(usedFeaturetemplates)

    sf={}
    for template in usedFeaturetemplates:
        dprint(template)
        template_name="{}_{}".format(template['template'],template['template_name'])
        dprint(template_name)
        dir=plugin_dir+"""\\{}\\{}_templates""".format(config['projectName'],template['feature'])
        filedata=readFileToList(dir+'\\'+template_name+'\\'+template_name+'.idm')
        
        for line in filedata:
            dprint(line)
            if ':SF' in line and ':DOCUMENT-PATH' in line:
                dprint(line)
                key=line.split(':DOCUMENT-PATH "')[1].split('"')[0]
                entry=line.split(':N "')[1].split('"')[0]
                try:
                    sf[key]=sf[key]+[entry]
                except Exception:
                    sf[key]=[entry]
                    
    sf={i: set(sf[i])for i in sf}
    dprint(sf)
    return sf
    
def replaceKeywordsInFiledata(file_data,replaceDict):
    data=[]
    counter=0
    dprint('--------replace keywords-------------')
    dprint(replaceDict)
    while counter < len(file_data):
        replace=[key for key in replaceDict if ':N "'+key+'"' in file_data[counter]]
        if replace:
            if debug_enabled(): dprint('Replace model parm: '+replace[0])
            openCloseBracketsCounter=countOpenCloseBrackets(file_data[counter])
            dprint('openCloseBracketsCounter='+str(openCloseBracketsCounter))
            model_type=getModelType(file_data[counter])
            dprint(model_type)
            model_language=modelLanguage(model_type)
            modelicaLabelling='|' if model_language=='MODELICA' else ''
            dprint(model_language)
            if openCloseBracketsCounter>0:
                if debug_enabled(): dprint(file_data[counter])
                parms=[]
                if ':T SOURCE-FILE' in file_data[counter] and ':SOURCE-FILE' in [parDict for parDict in replaceDict[replace[0]]]:
                    dprint(':SF')
                    path=[replaceDict[replace[0]][i] for i in replaceDict[replace[0]] if i==':SOURCE-FILE'][0]
                    data.append("""((SOURCE-FILE :DOCUMENT-PATH "{}" :SF "{}" :N "{}" :T SOURCE-FILE :COL T){}\n""".format(path,path,replace[0],')' if openCloseBracketsCounter==0 else ''))
                    parms.append(':SOURCE-FILE')
                else:
                    data.append(file_data[counter])
                counter+=1
                while openCloseBracketsCounter>0:
                    openCloseBracketsCounter+=countOpenCloseBrackets(file_data[counter])
                    if "(:PAR :N " in file_data[counter]:
                        par_name=getParName(file_data[counter],model_language)
                        dprint(par_name)

                        if par_name in [parDict for parDict in replaceDict[replace[0]]]:
                            dprint('replace parm')
                            data.append(' (:PAR :N {}{}{} :V {})\n'.format(modelicaLabelling,par_name,modelicaLabelling,replaceDict[replace[0]][par_name]))
                            parms.append(par_name)
                            exchangeParmValue=True
                        else:
                            data.append(file_data[counter])
                            exchangeParmValue=False
                    else:
                        data.append(file_data[counter])
                        exchangeParmValue=False
                    if openCloseBracketsCounter==0:
                        dprint('counter = 0')
                        if not exchangeParmValue:
                            data[-1]=data[-1].rstrip()[:-1]+"\n"
                        data+=[" (:PAR :N {}{}{} :V {})\n".format(modelicaLabelling,parDict,modelicaLabelling,replaceDict[replace[0]][parDict]) 
                            for parDict in replaceDict[replace[0]] if parDict not in parms]
                        data[-1]=data[-1].rstrip()+')\n'                    

                    if openCloseBracketsCounter!=0:
                        counter+=1
                    if counter>=len(file_data):
                        dprint('break')
                        break       
            else:
                #only default parm values in model --> 1) add additional bracket to start, 2) add parm to model and 3) add closing bracket
                dprint('only default parm values in model')
                data.append('('+file_data[counter].rstrip()+'\n')
                data+=[" (:PAR :N {}{}{} :V {})\n".format(modelicaLabelling,parDict,modelicaLabelling,replaceDict[replace[0]][parDict]) 
                    for parDict in replaceDict[replace[0]]]
                data[-1]=data[-1].rstrip()+')\n'  
        else:
            data.append(file_data[counter])
        counter+=1
        
    return data

def getSFLinkRefs(sf):
    refs={}
    for i in sf:
        if getCompClass(i)==':INT':
            refs[i[':N']]=i[':V'][1:-1]
            dprint(sf)
    return refs
    
def delSFAndConnsAddLinks(plist,sf,sf_ids):
    data=[]
    sf_names_dict={i[0][':N']: {'link_refs':getSFLinkRefs(i),'path':i[0][':SF']} for i in sf}
    dprint(sf_names_dict)
    sf_names=[i[0][':N'] for i in sf]
    dprint(sf_names)
    
    link_dict={}
    if ':CONNS' in plist[-1]:
        for i in plist[-1][':CONNS']:
            if i[0][0] in sf_names or i[1][0] in sf_names:
                dprint(i)
                if i[0][0] in sf_names:
                    model_name=i[1][0]
                    model_link=listToBracketsString(i[1][1]) if isinstance(i[1][1],list) else i[1][1]
                    sf_name=i[0][0]
                    sf_link=sf_names_dict[sf_name]['link_refs'][i[0][1]]
                    path=sf_names_dict[sf_name]['path']
                else:
                    model_name=i[0][0]
                    model_link=listToBracketsString(i[0][1]) if isinstance(i[0][1],list) else i[0][1]
                    sf_name=i[1][0]
                    sf_link=sf_names_dict[sf_name]['link_refs'][i[1][1]]
                    path=sf_names_dict[sf_name]['path']
                try:
                    link_dict[model_name][model_link]={'sf_name': sf_name, 'sf_link': sf_link,'path':path}
                except Exception:
                    link_dict[model_name]={model_link:{'sf_name': sf_name, 'sf_link': sf_link,'path':path}}
        dprint(link_dict)    
           
    for comp in plist:
        if getCompClass(comp)=='SOURCE-FILE':
            pass
        else:
            if debug_enabled(): dprint(getCompName(comp))
            if getCompName(comp) in link_dict:
                dprint('++++++++update++++++++++++')
                try:
                    var_names=[j.split()[0][1:] for j in link_dict[getCompName(comp)] if len(j.split())>1]
                except Exception:
                    var_names=[]
                dprint(var_names)
                new_comp=[]
                for i in comp:
                    dprint(i)
                    if getCompClass(i)==':VAR':
                        try:                        
                            if i[':B'].split()[1] in link_dict[getCompName(comp)]:
                                dprint('***binding value****')
                                binding=i[':B'].split()[1]
                                dprint(binding)
                                if debug_enabled(): dprint(link_dict[getCompName(comp)][binding]['sf_link'])
                                i[':B']="""(:SYSTEM "sf-macro" "SOURCE-FILE-{}" {})""".format([j['id'] for j in sf_ids if j['sf']==link_dict[getCompName(comp)][binding]['path']][0],link_dict[getCompName(comp)][binding]['sf_link'])
                                dprint(i)
                            elif 'MS-SPARSE' in i[':B'] and [True for j in var_names if j in i[':B'].split(' VALUE ')[1][:-1]]:
                                dprint('---binding matrix---')
                                dprint(i)
                                bindings=getIDAListComponents(i[':B'].split(' VALUE ')[1][:-1])
                                dprint(bindings)
                                new_bindings=[]
                                for binding in bindings:
                                    dprint(binding)
                                    if binding[2][0] in var_names:
                                        if debug_enabled(): dprint(binding[2][0])
                                        binding_name='({} {})'.format(binding[2][0],binding[2][1])
                                        dprint(binding_name)
                                        try:
                                            new_bindings.append([binding[0],':SYSTEM','"sf-macro"', '"SOURCE-FILE-{}"'.format([j['id'] for j in sf_ids if j['sf']==link_dict[getCompName(comp)][binding_name]['path']][0]),link_dict[getCompName(comp)][binding_name]['sf_link']])
                                        except Exception:
                                            new_bindings.append(binding)
                                    else:
                                        new_bindings.append(binding)
                                dprint(new_bindings)
                                if debug_enabled(): dprint(listToBracketsString(new_bindings))
                                i[':B']="#S(MS-SPARSE {} VALUE {})".format(i[':B'].split('MS-SPARSE ')[1].split(' VALUE ')[0],listToBracketsString(new_bindings))
                                
                            new_comp.append(i)
                        except Exception:
                            new_comp.append(i)  
                    else:
                        new_comp.append(i)  
                data.append(new_comp)
            elif getCompClass(comp)=='CONNECTIONS':
                new_conns=[]
                for i in comp[':CONNS']:
                    dprint(i)
                    if debug_enabled(): dprint(i[1][0])
                    if i[0][0] in sf_names or i[1][0] in sf_names:
                        dprint('++del conn++')
                        pass
                    else:
                        new_conns.append(i)
                comp[':CONNS']=new_conns
                data.append(comp)
            else:
                data.append(comp)
    return data

def replaceKeywordsInPList(plist,replaceDict):
    data=[]
    dprint('--------replace keywords-------------')
    dprint(replaceDict)
    for comp in plist:
        comp_name=getCompName(comp)[1:-1]
        dprint(comp_name)
        if comp_name in replaceDict:
            dprint('---replace---')
            model_type=getCompTemplate(comp)
            model_language=modelLanguage(model_type)
            pre_suffix='|' if model_language=='MODELICA' else ''
            if getCompClass(comp)=='SOURCE-FILE':
                dprint('--SF--')
                comp[0][':DOCUMENT-PATH']='"{}"'.format(replaceDict[comp_name][':SOURCE-FILE'])
                comp[0][':SF']='"{}"'.format(replaceDict[comp_name][':SOURCE-FILE'])
                data.append(comp)
            else:
                new_comp=[]     
                parms=[]
                dprint(comp_name)
                dprint(comp)
                if debug_enabled(): dprint(replaceDict[comp_name])
                if not isinstance(comp, list):
                    comp=[comp]
                for i in comp:
                    dprint(i)
                    i_name=getCompName(i).replace('|','')
                    dprint(i_name)
                    if i_name in replaceDict[comp_name]:
                        if isinstance(replaceDict[comp_name][i_name], dict):
                            dprint("It's a dictionary!")
                            for key,value in replaceDict[comp_name][i_name].items():
                                i[key]=str(value)
                        else:
                            i[':V']=str(replaceDict[comp_name][i_name])
                        parms.append(i_name)
                        new_comp.append(i)
                    else:
                        new_comp.append(i)
                dprint(parms)
                for i in replaceDict[comp_name]:
                    dprint(i)
                    if i not in parms:
                        dprint('not in parms')
                        new_comp.append({':C':':PAR', ':N': pre_suffix+i+pre_suffix,':V': str(replaceDict[comp_name][i])})
                data.append(new_comp)
        else:
            data.append(comp)
    dprint(data)
    dprint('---finish replace kewords----')    
    return data
    
def copyFileReplaceStr(src_file,dst_dir,dst_file,list_oldString,list_newString,replaceDict=False,doubleQuotes=True):
    """Copy a file within given directory and replace strings in a list"""
    quotes='"' if doubleQuotes else ''
    if checkFilePathExists(False,src_file):
        filedata=[]
        with open(src_file, "r") as myfile:
            for line in myfile:
                for oldString,newString in zip(list_oldString,list_newString):
                    line=line.replace(quotes+oldString+quotes,quotes+newString+quotes)                
                filedata.append(line)  
        extension=src_file.split('.')[-1]
        if replaceDict and extension == 'idm':
            filedata=replaceKeywordsInFiledata(filedata,replaceDict)
        writeToFileFromList(filedata,dst_dir,dst_file)

def moveFileReplaceStr(src_file,dst_dir,dst_file,list_oldString,list_newString,replaceDict=False,doubleQuotes=True):
    """move a file within given directory and replace strings in a list"""
    copyFileReplaceStr(src_file,dst_dir,dst_file,list_oldString,list_newString,replaceDict=replaceDict,doubleQuotes=doubleQuotes)
    if os.path.exists(src_file):
        os.remove(src_file)

def getResourcesFromFileDataList(file_data):
    i=0
    ressources=[]
    while i < len(file_data):
        if "(SCHEDULE-DATA :N" in file_data[i] and file_data[i] not in ressources or "((DB-RESOURCE :N" in file_data[i] and file_data[i] not in ressources: #or ":T PLINSEGM" in file_data[i]: #todo check for more ressources 
            if debug_enabled(): dprint('ressource exists: '+file_data[i])
            ressource=[file_data[i].replace('\n','')]
            openCloseBracktesCounter=file_data[i].count('(')-file_data[i].count(')')
            i+=1
            while openCloseBracktesCounter>0:
                openCloseBracktesCounter+=file_data[i].count('(')-file_data[i].count(')')
                ressource.append(file_data[i].replace('\n',''))
                i+=1
                if i>=len(file_data):
                    break
            ressources.append('\n'.join(ressource))
        else:
            i+=1
    return ressources
    
def copyNestedSupervisoryMacros(source_dir,target_dir):
    if os.path.exists(source_dir):
        for root, dirs, files in os.walk(source_dir):
            for file in files:
                if file.endswith('.idm') or file.endswith('.idc'):
                    dprint('---------macro exists: '+file)
                    subfolder=os.path.dirname(os.path.join(root, file)).replace('/','\\').split('Supervisory_control\\Supervisory_control')[1]
                    path=target_dir+'\\'+'Supervisory_control'+subfolder
                    createSubDir(path)
                    copyFile(os.path.join(root, file),path,path+'\\'+file)
        
    

            