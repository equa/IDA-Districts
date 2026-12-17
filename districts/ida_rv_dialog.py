from qgis.PyQt.QtWidgets import QFormLayout, QTextEdit, QDialog, QGroupBox, QButtonGroup, QSpinBox, QShortcut, QListWidgetItem, QListWidget, QTabWidget, QTableWidgetItem, QTableWidget, QTreeView, QPushButton, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QCheckBox, QComboBox, QProgressBar, QRadioButton, QPlainTextEdit
from qgis.utils import iface
from qgis.core import Qgis, QgsMessageLog, QgsWkbTypes, QgsProperty, QgsSymbolLayer, QgsLineSymbol, QgsSymbol, QgsGraduatedSymbolRenderer, QgsStyle, QgsTemplatedLineSymbolLayerBase, QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer, QgsMarkerLineSymbolLayer, QgsRuleBasedRenderer, QgsClassificationQuantile, QgsTextFormat, QgsInterval, QgsDateTimeRange, QgsTemporalNavigationObject, QgsVectorLayerSimpleLabeling, QgsPalLayerSettings

import os
import numpy as np
from qgis.PyQt import QtCore, QtWidgets, uic
from qgis.PyQt.QtGui import QIcon
from qgis.core import QgsProject
from .utility_functions.compat import MessageCritical, MessageInfo
from .utility_functions.db import getNetworkInfo, getPlantIds, getResultVars, getTableAttr, getResultTimeRange
from .utility_functions.dialog import CheckableComboBox, addTableRow, checkState, infoTextEdit
from .utility_functions.files import loadModellingSettings
from .utility_functions.measurement_prn import normaliseName
from .utility_functions.show_on_map import renderMapPlot
from .utility_functions.thermal_properties import MelinderFluidEstimator
from .utility_functions.topology import (
    getConnBundlesByType, getConnSequencesByConnType, getConnTypesByConnBundleType, getConnTypesByFeature,
)
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import getDatetimeFromString

from decimal import Decimal
from qgis.PyQt.QtGui import QFont, QColor

import matplotlib.pyplot as plt
import matplotlib.patches as patches
import traceback

from matplotlib.path import Path
from .utility_functions.debug_log import dprint, debug_enabled

# the problem list stays readable; the rest is counted
MAX_PROBLEMS_SHOWN=20

class ImportMeasuremntsDialog(QDialog):
    def __init__(self):     
        """Initialize GUI for plotting load profiles"""
        super().__init__()
        self.setWindowTitle(tr('@default','import_measurement_data_into_DB'))   
        
        self.label_description=QTextEdit(tr('@default','description_importPRNData'))
        
        #radio buttons features
        layout_rbtn_feature = QHBoxLayout()
        self.group_feature=QButtonGroup(self)
        self.rbtn_customers = QRadioButton(tr('@default','customers'))
        self.rbtn_customers.setChecked(True)
        self.rbtn_plants = QRadioButton(tr('@default','energy_plants'))
        self.rbtn_lines = QRadioButton(tr('@default','lines'))
        layout_rbtn_feature.addWidget(self.rbtn_customers)
        layout_rbtn_feature.addWidget(self.rbtn_plants)
        layout_rbtn_feature.addWidget(self.rbtn_lines)
        
        layout_data_source=QHBoxLayout()
        label_source =QLabel(tr('@default','data_source'))
        layout_data_source.addWidget(label_source) 
        
        self.lineEditSourceName =QLineEdit("")
        layout_data_source.addWidget(self.lineEditSourceName)
        self.btn_file_source=QPushButton(tr('@default','select_file'))
        layout_data_source.addWidget(self.btn_file_source)
        self.btn_dir_source=QPushButton(tr('@default','select_directory'))
        layout_data_source.addWidget(self.btn_dir_source)
        
        self.tableVars = QTableWidget(0,4)  
        self.tableVars.setHorizontalHeaderLabels([tr('@default','variables'),tr('@default','alias'),tr('@default','min'),tr('@default','max')])     
        self.tableVars.itemChanged.connect(self.normalise_alias)
        
        #interpolate timestep
        layout_interpolation=QVBoxLayout()
        self.checkbox_timestep=QCheckBox(tr('@default','data_interpolation_s'))
        self.checkbox_timestep.stateChanged.connect(self.interpolation_dt_state)
        layout_interpolation.addWidget(self.checkbox_timestep)
        self.interpolation_dt=QLineEdit('')
        self.interpolation_dt.setHidden(True)
        layout_interpolation.addWidget(self.interpolation_dt)

        #delete existing data
        self.delete_existing_data=QCheckBox(tr('@default','delete_data_selected_variables'))
        self.delete_existingID_data=QCheckBox(tr('@default','delete_data_selected_variables_present_feature_id'))
        
        #buttons     
        layout_btn=QHBoxLayout()
        self.btn_import=QPushButton(tr('@default','import'))
        self.btn_cancel=QPushButton(tr('@default','cancel'))
        layout_btn.addWidget(self.btn_import)
        layout_btn.addWidget(self.btn_cancel)

        self.progress=QProgressBar()
        self.progress.setHidden(True)
        self.problems=QPlainTextEdit()
        self.problems.setReadOnly(True)
        self.problems.setHidden(True)
        
        #---------------set layouts together-------------------
        layout = QVBoxLayout()
        layout.addWidget(self.label_description)
        layout.addLayout(layout_rbtn_feature)
        layout.addLayout(layout_data_source)
        layout.addWidget(self.tableVars)
        layout.addLayout(layout_interpolation)
        layout.addWidget(self.delete_existing_data)
        layout.addWidget(self.delete_existingID_data)
        layout.addWidget(self.progress)
        layout.addWidget(self.problems)
        layout.addLayout(layout_btn)
        layout.addStretch()
        
        self.setLayout(layout)
        
    def interpolation_dt_state(self, s):
        self.interpolation_dt.setHidden(s != checkState())

    def normalise_alias(self, item):
        """the alias becomes the table name: show the normalised name before the import"""
        if item.column()!=1:
            return
        name=normaliseName(item.text())
        if name!=item.text():
            self.tableVars.blockSignals(True)
            item.setText(name)
            self.tableVars.blockSignals(False)

    def show_problems(self, problems):
        shown=problems[:MAX_PROBLEMS_SHOWN]
        if len(problems)>MAX_PROBLEMS_SHOWN:
            shown.append(tr_msg("… and {} more").format(len(problems)-MAX_PROBLEMS_SHOWN))
        self.problems.setPlainText('\n'.join(shown))
        self.problems.setHidden(False)

    def start_import(self):
        self.problems.setHidden(True)
        self.progress.setValue(0)
        self.progress.setFormat('%p%')
        self.progress.setHidden(False)

    def update_progress(self, progress):
        self.progress.setValue(progress)

    def update_status(self, text):
        self.progress.setFormat('%p%  ' + text.replace('%','%%') if text else '%p%')

    def update_finished(self, result):
        self.progress.setHidden(True)
        if result.get('ok'):
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("{} files with {} values imported into {}").format(
                result['files'], result['values'], ', '.join(result['tables'])), level=MessageInfo)
            self.close()
        else:
            self.show_problems(result['problems'])
            
class NetworkReportDialog(QDialog):
    def __init__(self,plugin_dir):
        super().__init__()

        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "network_report.ui")
        uic.loadUi(ui_path, self)
        self.text_info=infoTextEdit(['network_report_info'],200)
        self.verticalLayout.insertWidget(0,self.text_info)
        # the .ui places its layout widget at a fixed geometry; a dialog layout lets it grow with the description
        QVBoxLayout(self).addWidget(self.verticalLayoutWidget)
        self.resize(420,720)
        self.btn_addPlot.setIcon(QIcon(":/images/themes/default/symbologyAdd.svg"))
        self.btn_deletePlot.setIcon(QIcon(":/images/themes/default/symbologyRemove.svg"))
        self.data=[]
    
    def deleteTableRow(self):
        """ Delete selected template and refresh table"""
        dprint('delete row')
        row_index=self.tableWidget_diagrams.currentRow()
        dprint(row_index)
        if row_index!=-1:
            self.data = [i for i in self.data if i.get("name") != self.tableWidget_diagrams.item(row_index,0).text()]
            self.tableWidget_diagrams.removeRow(row_index)
        else:
            self.iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_item_selected'), level=MessageInfo)
        

class PlotLoadProfilesDialog(QDialog):
    def __init__(self):     
        """Initialize GUI for plotting load profiles"""
        super().__init__()
        self.setWindowTitle(self.tr("plot_features_load_profiles"))   
        
        #Select network with checkable combobox
        layout_network=QHBoxLayout()
        label_network =QLabel(tr('@default','network'))
        layout_network.addWidget(label_network)
        self.combo_networks = CheckableComboBox()
        layout_network.addWidget(self.combo_networks)       
        
        #Select feature type by radio button 
        layout_rbtn_feature_type = QHBoxLayout()
        self.rbtn_customer = QRadioButton(tr('@default','customers'))
        self.rbtn_customer.setChecked(True)
        self.rbtn_energy_plant = QRadioButton(tr('@default','energy_plants'))
        self.rbtn_heatbalance = QRadioButton(tr('@default','heat_balance'))
        self.rbtn_massbalance = QRadioButton(tr('@default','mass_balance'))
           
        layout_rbtn_feature_type.addWidget(self.rbtn_customer)
        layout_rbtn_feature_type.addWidget(self.rbtn_energy_plant)
        layout_rbtn_feature_type.addWidget(self.rbtn_heatbalance)
        layout_rbtn_feature_type.addWidget(self.rbtn_massbalance)
        
        #Feature ID`s list
        self.listWidget_ids= QListWidget()
        self.listWidget_ids.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        
        #synchronization with temporal controller checkbox
        self.sync_temporalControler=QCheckBox(tr('@default','sync_temporal_controler'))
        
        #buttons     
        layout_btn=QHBoxLayout()
        self.btn_plot=QPushButton(self.tr("plot_selected_features_data"))
        self.btn_cancel=QPushButton(tr('@default','cancel'))
        layout_btn.addWidget(self.btn_plot)
        layout_btn.addWidget(self.btn_cancel)
        
        #---------------set layouts together-------------------
        layout = QVBoxLayout()
        layout.addLayout(layout_network)
        layout.addLayout(layout_rbtn_feature_type)
        layout.addWidget(self.listWidget_ids)
        layout.addWidget(self.sync_temporalControler)
        layout.addLayout(layout_btn)
        layout.addStretch()
        
        self.setLayout(layout)
        
class ShowOnMapDialog(QDialog):
    def __init__(self,cur,config,plugin_dir,dlg_main,networkReportDlg=None,function_items=None,time_values=None):     
        """Initialize GUI for path reports"""
        super().__init__()
        
        self.dlg_main=dlg_main
        self.config=config
        self.plugin_dir=plugin_dir
        self.cur=cur
        self.type=''
        self.feature=''
        self.color_table_name=''
        self.size_table_name=''
        if function_items:
            self.function_items=function_items
        else:    
            self.function_items=['Max','Min','Values','Hourly average','Daily average','Monthly average','Average','Sum','Last value','First value']
        
        if time_values:
            self.time_values=time_values
        else: 
            self.time_values=['Values','Hourly average','Daily average','Monthly average']
        self.colorramps=['Magma','Blues','Cividis','Greens','Greys','Mako','RdGy','Reds','Rocket','Spectral','Turbo','Viridis']
        self.colormodes=['Equal Count','Equal Interval']
        self.process_running=False
        self.networkReportDlg=networkReportDlg
        self.time_ranges={} # result table -> (min time, max time)
        
        self.setWindowTitle(self.tr("show_data_on_map"))   

        #radio buttons Measurement data/Simulation data
        layout_rbtn_dataGroup = QHBoxLayout()
        self.group_dataGroup=QButtonGroup(self)
        self.rbtn_simData = QRadioButton(self.tr('simulation_data'))
        self.rbtn_simData.setChecked(True)
        self.rbtn_mDatap = QRadioButton(self.tr('measurement_data'))
        #self.rbtn_mDatap.toggled.connect(self.dataGroupChanged)
        self.group_dataGroup.buttonClicked.connect(self.dataGroupChanged)

        layout_rbtn_dataGroup.addWidget(self.rbtn_simData)             
        layout_rbtn_dataGroup.addWidget(self.rbtn_mDatap)
        self.group_dataGroup.addButton(self.rbtn_simData)  
        self.group_dataGroup.addButton(self.rbtn_mDatap)      
        
        #radio buttons features
        layout_rbtn_feature = QHBoxLayout()
        self.group_feature=QButtonGroup(self)
        self.rbtn_customers = QRadioButton(tr('@default','customers'))
        self.rbtn_customers.setChecked(True)
        self.rbtn_plants = QRadioButton(tr('@default','energy_plants'))
        self.rbtn_lines = QRadioButton(tr('@default','lines'))
           
        layout_rbtn_feature.addWidget(self.rbtn_customers)
        layout_rbtn_feature.addWidget(self.rbtn_plants)  
        layout_rbtn_feature.addWidget(self.rbtn_lines)  
        self.group_feature.addButton(self.rbtn_customers)      
        self.group_feature.addButton(self.rbtn_plants)      
        self.group_feature.addButton(self.rbtn_lines)  
        self.group_feature.buttonClicked.connect(self.featureGroupChanged)
        
        layout_lineSegVis = QHBoxLayout()
        self.label_lineSegVis=QLabel(self.tr('line_segment_length_for_visualization'))
        self.label_lineSegVis.setHidden(True)
        self.lineSegVis=QSpinBox()
        self.lineSegVis.setHidden(True)
        self.lineSegVis.setValue(int(loadModellingSettings(self.plugin_dir,self.config)['fd_meterPerNode']))
        self.lineSegVis.setMinimum(0) 
        self.lineSegVis.setMaximum(1000) 
        layout_lineSegVis.addWidget(self.label_lineSegVis)
        layout_lineSegVis.addWidget(self.lineSegVis)
        
        
        #----Use Color ramp for GraduatedSymbolRenderer----
        layout_varColor = QVBoxLayout()
        self.checkbox_varColor=QCheckBox(self.tr('color'))
        self.checkbox_varColor.stateChanged.connect(self.colorStateChanged)
        layout_varColor.addWidget(self.checkbox_varColor)
        
        #---radio buttons var/par selection---
        #--var--
        layout_colorVarSelection = QHBoxLayout()
        self.group_colorVarSelection=QButtonGroup(self)
        self.rbtn_colorVar = QRadioButton(self.tr('variable'))
        self.rbtn_colorVar.setChecked(True)
        self.rbtn_colorVar.setStyleSheet("padding-left: 30")
        self.rbtn_colorVar.setHidden(True)

        
        #variable selection
        self.color_var = QComboBox()
        self.color_var.currentTextChanged.connect(lambda signal: self.color_varChanged(signal))
        self.color_var.setHidden(True)
        #Select a function
        self.color_function = QComboBox()
        self.color_function.addItems(self.function_items)
        self.color_function.currentTextChanged.connect(lambda signal: self.color_function_Changed(signal))
        self.color_function.setHidden(True)
        
        #--par--
        self.rbtn_colorPar = QRadioButton(self.tr('parameter'))
        self.rbtn_colorPar.setHidden(True)
        #parameter selection
        self.color_par = QComboBox()
        self.color_par.setHidden(True)
           
        layout_colorVarSelection.addWidget(self.rbtn_colorVar)
        layout_colorVarSelection.addWidget(self.color_var)
        layout_colorVarSelection.addWidget(self.color_function)
        layout_colorVarSelection.addWidget(self.rbtn_colorPar)  
        layout_colorVarSelection.addWidget(self.color_par)  
        self.group_colorVarSelection.addButton(self.rbtn_colorVar)      
        self.group_colorVarSelection.addButton(self.rbtn_colorPar)      
        self.group_colorVarSelection.buttonClicked.connect(self.varSelectionGroupChanged)
        layout_varColor.addLayout(layout_colorVarSelection)      

        #additional color settings
        layout_additional_colorSettings=QHBoxLayout()

        layout_label_additional_colorSettings=QVBoxLayout()
        self.label_colorramp =QLabel(self.tr('color_ramp'))
        self.label_colorramp.setHidden(True)
        self.label_colorramp.setStyleSheet("padding-left: 30")
        self.label_color_classes =QLabel(self.tr('classes'))
        self.label_color_classes.setStyleSheet("padding-left: 30")
        self.label_color_classes.setHidden(True)
        self.label_color_mode =QLabel(self.tr('mode'))
        self.label_color_mode.setStyleSheet("padding-left: 30")
        self.label_color_mode.setHidden(True)
        self.label_color_label =QLabel(self.tr('label'))
        self.label_color_label.setStyleSheet("padding-left: 30")
        self.label_color_label.setHidden(True)
        layout_label_additional_colorSettings.addWidget(self.label_colorramp)
        layout_label_additional_colorSettings.addWidget(self.label_color_classes)
        layout_label_additional_colorSettings.addWidget(self.label_color_mode)
        layout_label_additional_colorSettings.addWidget(self.label_color_label)

        layout_values_additional_colorSettings=QVBoxLayout()
        self.colorramp =QComboBox()
        self.colorramp.setHidden(True)
        self.colorramp.addItems(self.colorramps)
        self.color_classes =QSpinBox()
        self.color_classes.setHidden(True)
        self.color_classes.setValue(10)
        self.color_classes.setMinimum(1) 
        self.colormode =QComboBox()
        self.colormode.setHidden(True)
        self.colormode.addItems(self.colormodes)        
        self.colorlabel =QCheckBox()
        self.colorlabel.setHidden(True)
        layout_values_additional_colorSettings.addWidget(self.colorramp)
        layout_values_additional_colorSettings.addWidget(self.color_classes)
        layout_values_additional_colorSettings.addWidget(self.colormode)
        layout_values_additional_colorSettings.addWidget(self.colorlabel)
        
        layout_additional_colorSettings.addLayout(layout_label_additional_colorSettings)
        layout_additional_colorSettings.addLayout(layout_values_additional_colorSettings)
        layout_varColor.addLayout(layout_additional_colorSettings)

        #----Use Size for GraduatedSymbolRenderer----
        layout_varSize = QVBoxLayout()
        self.checkbox_varSize=QCheckBox(self.tr('size'))
        self.checkbox_varSize.stateChanged.connect(self.sizeStateChanged)
        layout_varSize.addWidget(self.checkbox_varSize)
        
        #---radio buttons var/par selection---
        #--var--
        layout_sizeVarSelection = QHBoxLayout()
        self.group_sizeVarSelection=QButtonGroup(self)
        self.rbtn_sizeVar = QRadioButton(self.tr('variable'))
        self.rbtn_sizeVar.setChecked(True)
        self.rbtn_sizeVar.setStyleSheet("padding-left: 30")
        self.rbtn_sizeVar.setHidden(True)

        
        #variable selection
        self.size_var = QComboBox()
        self.size_var.currentTextChanged.connect(lambda signal: self.size_varChanged(signal))
        self.size_var.setHidden(True)
        #Select a function
        self.size_function = QComboBox()
        self.size_function.addItems(self.function_items)
        self.size_function.setHidden(True)
        self.size_function.currentTextChanged.connect(lambda signal: self.size_function_Changed(signal))

        
        #--par--
        self.rbtn_sizePar = QRadioButton(self.tr('parameter'))
        self.rbtn_sizePar.setHidden(True)
        #parameter selection
        self.size_par = QComboBox()
        self.size_par.setHidden(True)
           
        layout_sizeVarSelection.addWidget(self.rbtn_sizeVar)
        layout_sizeVarSelection.addWidget(self.size_var)
        layout_sizeVarSelection.addWidget(self.size_function)
        layout_sizeVarSelection.addWidget(self.rbtn_sizePar)  
        layout_sizeVarSelection.addWidget(self.size_par)  
        self.group_sizeVarSelection.addButton(self.rbtn_sizeVar)      
        self.group_sizeVarSelection.addButton(self.rbtn_sizePar)      
        self.group_sizeVarSelection.buttonClicked.connect(self.varSelectionGroupChanged)
        layout_varSize.addLayout(layout_sizeVarSelection)      

        #additional size settings
        layout_additional_sizeSettings=QHBoxLayout()

        layout_label_additional_sizeSettings=QVBoxLayout()
        self.label_size_symbolMax =QLabel(self.tr('symbol_size_max'))
        self.label_size_symbolMax.setHidden(True)
        self.label_size_symbolMax.setStyleSheet("padding-left: 30")
        self.label_size_symbolMin =QLabel(self.tr('symbol_size_min'))
        self.label_size_symbolMin.setHidden(True)
        self.label_size_symbolMin.setStyleSheet("padding-left: 30")

        layout_label_additional_sizeSettings.addWidget(self.label_size_symbolMax)
        layout_label_additional_sizeSettings.addWidget(self.label_size_symbolMin)


        layout_values_additional_sizeSettings=QVBoxLayout()
        self.size_symbolMax=QLineEdit('10')
        self.size_symbolMax.setHidden(True)
        self.size_symbolMin=QLineEdit('1')
        self.size_symbolMin.setHidden(True)
        layout_values_additional_sizeSettings.addWidget(self.size_symbolMax)
        layout_values_additional_sizeSettings.addWidget(self.size_symbolMin)
        
        layout_additional_sizeSettings.addLayout(layout_label_additional_sizeSettings)
        layout_additional_sizeSettings.addLayout(layout_values_additional_sizeSettings)
        layout_varSize.addLayout(layout_additional_sizeSettings)

        #----Use Rotation for GraduatedSymbolRenderer----
        layout_varRotation = QVBoxLayout()
        self.checkbox_varRotation=QCheckBox(self.tr('rotation'))
        self.checkbox_varRotation.stateChanged.connect(self.rotationStateChanged)
        layout_varRotation.addWidget(self.checkbox_varRotation)
        
        #---radio buttons var/par selection---
        #--var--
        layout_rotationVarSelection = QHBoxLayout()
        self.group_rotationVarSelection=QButtonGroup(self)
        self.rbtn_rotationVar = QRadioButton(self.tr('variable'))
        self.rbtn_rotationVar.setChecked(True)
        self.rbtn_rotationVar.setStyleSheet("padding-left: 30")
        self.rbtn_rotationVar.setHidden(True)
        
        #variable selection
        self.rotation_var = QComboBox()
        self.rotation_var.currentTextChanged.connect(lambda signal: self.rotation_varChanged(signal))
        self.rotation_var.setHidden(True)
        #Select a function
        self.rotation_function = QComboBox()
        self.rotation_function.addItems(self.function_items)
        self.rotation_function.setHidden(True)
        self.rotation_function.currentTextChanged.connect(lambda signal: self.rotation_function_Changed(signal))

        
        #--par--
        self.rbtn_rotationPar = QRadioButton(self.tr('parameter'))
        self.rbtn_rotationPar.setHidden(True)
        #parameter selection
        self.rotation_par = QComboBox()
        self.rotation_par.setHidden(True)
           
        layout_rotationVarSelection.addWidget(self.rbtn_rotationVar)
        layout_rotationVarSelection.addWidget(self.rotation_var)
        layout_rotationVarSelection.addWidget(self.rotation_function)
        layout_rotationVarSelection.addWidget(self.rbtn_rotationPar)  
        layout_rotationVarSelection.addWidget(self.rotation_par)  
        self.group_rotationVarSelection.addButton(self.rbtn_rotationVar)      
        self.group_rotationVarSelection.addButton(self.rbtn_rotationPar)      
        self.group_rotationVarSelection.buttonClicked.connect(self.varSelectionGroupChanged)
        layout_varRotation.addLayout(layout_rotationVarSelection)      

        #additional rotation settings
        layout_additional_rotationSettings=QHBoxLayout()

        layout_label_additional_rotationSettings=QVBoxLayout()
        self.label_rotation_symbolMax =QLabel(self.tr('rotation_at_max_value'))
        self.label_rotation_symbolMax.setHidden(True)
        self.label_rotation_symbolMax.setStyleSheet("padding-left: 30")
        self.label_rotation_symbolMin =QLabel(self.tr('rotation_at_min_value'))
        self.label_rotation_symbolMin.setHidden(True)
        self.label_rotation_symbolMin.setStyleSheet("padding-left: 30")

        layout_label_additional_rotationSettings.addWidget(self.label_rotation_symbolMax)
        layout_label_additional_rotationSettings.addWidget(self.label_rotation_symbolMin)


        layout_values_additional_rotationSettings=QVBoxLayout()
        self.rotation_symbolMax =QSpinBox()
        self.rotation_symbolMax.setHidden(True)
        self.rotation_symbolMax.setMinimum(0) 
        self.rotation_symbolMax.setMaximum(360) 
        self.rotation_symbolMax.setValue(350)
        self.rotation_symbolMin =QSpinBox()
        self.rotation_symbolMin.setHidden(True)
        self.rotation_symbolMin.setMinimum(0) 
        self.rotation_symbolMin.setMaximum(360) 
        self.rotation_symbolMin.setValue(0)
        
        layout_values_additional_rotationSettings.addWidget(self.rotation_symbolMax)
        layout_values_additional_rotationSettings.addWidget(self.rotation_symbolMin)
        
        layout_additional_rotationSettings.addLayout(layout_label_additional_rotationSettings)
        layout_additional_rotationSettings.addLayout(layout_values_additional_rotationSettings)
        layout_varRotation.addLayout(layout_additional_rotationSettings)
        
        #Layer name
        layout_layer_name=QHBoxLayout()
        label_layer_name=QLabel(self.tr('layer_name'))
        layout_layer_name.addWidget(label_layer_name)
        self.layer_name=QLineEdit()
        layout_layer_name.addWidget(self.layer_name)
        
        #time vor variables
        layout_timeSettings=QHBoxLayout()

        layout_label_timeSettings=QVBoxLayout()
        self.label_starttime =QLabel(self.tr('start_date'))
        self.label_starttime.setHidden(True)
        self.label_endtime =QLabel(self.tr('end_date'))
        self.label_endtime.setHidden(True)
        layout_label_timeSettings.addWidget(self.label_starttime)
        layout_label_timeSettings.addWidget(self.label_endtime)
        
        layout_value_timeSettings=QVBoxLayout()
        self.starttime=QLineEdit(str(QtCore.QDate.currentDate().year())+'-01-01 00:00:00')
        self.starttime.setHidden(True)
        self.endtime=QLineEdit(str(QtCore.QDate.currentDate().year())+'-01-02 00:00:00')
        self.endtime.setHidden(True)
        layout_value_timeSettings.addWidget(self.starttime)
        layout_value_timeSettings.addWidget(self.endtime)
        
        layout_timeSettings.addLayout(layout_label_timeSettings)
        layout_timeSettings.addLayout(layout_value_timeSettings)

        
        #buttons     
        layout_btn=QHBoxLayout()
        self.btn_showOnMap=QPushButton(self.tr("show_on_map"))
        self.btn_cancel=QPushButton(tr('@default','cancel'))
        layout_btn.addWidget(self.btn_showOnMap)
        layout_btn.addWidget(self.btn_cancel)
        
        #progress bar
        self.progress=QProgressBar()
        
        #---------------set layouts together-------------------
        self.text_info=infoTextEdit(['show_on_map_info'],160)
        layout = QVBoxLayout()
        layout.addWidget(self.text_info)
        layout.addLayout(layout_rbtn_dataGroup)
        layout.addLayout(layout_rbtn_feature)      
        layout.addLayout(layout_lineSegVis)      
        layout.addLayout(layout_varColor)      
        layout.addLayout(layout_varSize)      
        layout.addLayout(layout_varRotation)      
        layout.addLayout(layout_layer_name)
        layout.addLayout(layout_timeSettings)
        layout.addLayout(layout_btn)
        if not networkReportDlg:
            layout.addWidget(self.progress)
        layout.addStretch()
        
        self.setLayout(layout)
        
    def update_progress(self,progress):
        self.progress.setValue(progress)

    def update_status(self,text):
        """show the current step in the progress bar"""
        self.progress.setFormat('%p%  ' + text.replace('%','%%') if text else '%p%')

    def update_finished(self, message, worker):
        """
        Called in main thread when worker finished.
        Signature: (message: str, worker: WorkerShowOnMap)
        """
        
        dprint("=== update_finished START ===", message)
        try:
            # convenience
            layer = worker.temp_layer
        except Exception:
            layer=None

        # 0) make sure layer exists
        if layer is None and not self.networkReportDlg:
            # map visualization failed (error in the message log)
            self.dlg_main.statusMessage.setText(message)
            self.process_running = False
            return False
        if layer is None:
            dprint("No layer returned from worker.")
            self.process_running = False
            addTableRow(self.networkReportDlg.tableWidget_diagrams)
            self.networkReportDlg.tableWidget_diagrams.setItem(0, 0, QTableWidgetItem(self.layer_name.text()))
            self.networkReportDlg.data.append({'name':self.layer_name.text(),'data' : worker.vars,'feature': 'customer' if self.rbtn_customers.isChecked() else ('line' if self.rbtn_lines.isChecked() else 'energy_plant'),
                'first_time_var': worker.first_time_var,'colorlabel': self.colorlabel.isChecked(),'varRotation': self.checkbox_varRotation.isChecked(),
                'color_classes': self.color_classes.text(),'colormode': self.colormode.currentText(),'colorramp': self.colorramp.currentText(),
                'size_symbolMin': self.size_symbolMin.text(),'size_symbolMax': self.size_symbolMax.text(),'rotation_symbolMin': self.rotation_symbolMin.text(),'rotation_symbolMax': self.rotation_symbolMax.text()})
            return False

        # 1) Ensure no edit session is open
        if layer and layer.isEditable():
            try:
                layer.commitChanges()
                dprint("Committed pending edits.")
            except Exception:
                QgsMessageLog.logMessage(
                    traceback.format_exc(),
                    "Districts",
                    MessageCritical
                )
                layer.rollBack()
        
        if layer:
            renderMapPlot(layer,worker.vars,self.cur,self.config,first_time_var=worker.first_time_var,colorlabel=self.colorlabel.isChecked(),varRotation=self.checkbox_varRotation.isChecked(),
                color_classes=self.color_classes.text(),colormode=self.colormode.currentText(),colorramp=self.colorramp.currentText(),feature=self.feature,
                size_symbolMin=self.size_symbolMin.text(),size_symbolMax=self.size_symbolMax.text(),rotation_symbolMin=self.rotation_symbolMin.text(),rotation_symbolMax=self.rotation_symbolMax.text())
            self.progress.setValue(100)
            self.update_status(tr_msg('done'))

        dprint("=== update_finished END ===")
        self.dlg_main.statusMessage.setText(message)        
        self.process_running = False

        
    def colorStateChanged(self,s):
        if checkState()==s:
            dprint('checked')
            self.rbtn_colorVar.setHidden(False)
            self.color_var.setHidden(False)
            self.color_function.setHidden(False)
            self.rbtn_colorPar.setHidden(False)
            self.color_par.setHidden(False)
            self.label_colorramp.setHidden(False)
            self.label_color_classes.setHidden(False)
            self.label_color_mode.setHidden(False)
            self.label_color_label.setHidden(False)
            self.colorramp.setHidden(False)
            self.color_classes.setHidden(False)
            self.colormode.setHidden(False)
            self.colorlabel.setHidden(False)
                
        else:
            dprint('unckecked')
            self.rbtn_colorVar.setHidden(True)
            self.color_var.setHidden(True)
            self.color_function.setHidden(True)
            self.color_par.setHidden(True)
            self.rbtn_colorPar.setHidden(True)
            self.label_colorramp.setHidden(True)
            self.label_color_classes.setHidden(True)
            self.label_color_mode.setHidden(True)
            self.label_color_label.setHidden(True)
            self.colorramp.setHidden(True)
            self.color_classes.setHidden(True)
            self.colormode.setHidden(True)
            self.colorlabel.setHidden(True)
        self.varSelectionGroupChanged(False)

    def varSelectionGroupChanged(self,radioButton):
        dprint('radio var/par changed')
        if self.rbtn_colorVar.isChecked() and self.checkbox_varColor.isChecked() or self.rbtn_sizeVar.isChecked() and self.checkbox_varSize.isChecked() or self.rbtn_rotationVar.isChecked() and self.checkbox_varRotation.isChecked():
            if self.label_endtime.isHidden():
                self.label_endtime.setHidden(False)
                self.label_starttime.setHidden(False)
                self.starttime.setHidden(False)
                self.endtime.setHidden(False)
        else:
            if not self.label_endtime.isHidden():
                self.label_endtime.setHidden(True)
                self.label_starttime.setHidden(True)
                self.starttime.setHidden(True)
                self.endtime.setHidden(True)

    def sizeStateChanged(self,s):
        if checkState()==s:
            dprint('checked')
            self.rbtn_sizeVar.setHidden(False)
            self.size_var.setHidden(False)
            self.size_function.setHidden(False)
            self.rbtn_sizePar.setHidden(False)
            self.size_par.setHidden(False)
            self.label_size_symbolMax.setHidden(False)
            self.label_size_symbolMin.setHidden(False)
            self.size_symbolMax.setHidden(False)
            self.size_symbolMin.setHidden(False)

        else:
            dprint('unckecked')
            self.rbtn_sizeVar.setHidden(True)
            self.size_var.setHidden(True)
            self.size_function.setHidden(True)
            self.rbtn_sizePar.setHidden(True)
            self.size_par.setHidden(True)
            self.label_size_symbolMax.setHidden(True)
            self.label_size_symbolMin.setHidden(True)
            self.size_symbolMax.setHidden(True)
            self.size_symbolMin.setHidden(True)
        self.varSelectionGroupChanged(False)

    def rotationStateChanged(self,s):
        if checkState()==s:
            dprint('checked')
            self.rbtn_rotationVar.setHidden(False)
            self.rotation_var.setHidden(False)
            self.rotation_function.setHidden(False)
            self.rbtn_rotationPar.setHidden(False)
            self.rotation_par.setHidden(False)
            self.label_rotation_symbolMax.setHidden(False)
            self.label_rotation_symbolMin.setHidden(False)
            self.rotation_symbolMax.setHidden(False)
            self.rotation_symbolMin.setHidden(False)

        else:
            dprint('unckecked')
            self.rbtn_rotationVar.setHidden(True)
            self.rotation_var.setHidden(True)
            self.rotation_function.setHidden(True)
            self.rbtn_rotationPar.setHidden(True)
            self.rotation_par.setHidden(True)
            self.label_rotation_symbolMax.setHidden(True)
            self.label_rotation_symbolMin.setHidden(True)
            self.rotation_symbolMax.setHidden(True)
            self.rotation_symbolMin.setHidden(True)
        self.varSelectionGroupChanged(False)
            
    def hideRotationWidgets(self):
        self.rbtn_rotationVar.setHidden(True)
        self.rotation_var.setHidden(True)
        self.rotation_function.setHidden(True)
        self.rbtn_rotationPar.setHidden(True)
        self.rotation_par.setHidden(True)
        self.label_rotation_symbolMax.setHidden(True)
        self.label_rotation_symbolMin.setHidden(True)
        self.rotation_symbolMax.setHidden(True)
        self.rotation_symbolMin.setHidden(True)
            
    def displayRotationWidgets(self):
        self.rbtn_rotationVar.setHidden(False)
        self.rotation_var.setHidden(False)
        self.rotation_function.setHidden(False)
        self.rbtn_rotationPar.setHidden(False)
        self.rotation_par.setHidden(False)
        self.label_rotation_symbolMax.setHidden(False)
        self.label_rotation_symbolMin.setHidden(False)
        self.rotation_symbolMax.setHidden(False)
        self.rotation_symbolMin.setHidden(False)

    def hideSizeWidgets(self):
        self.rbtn_sizeVar.setHidden(True)
        self.size_var.setHidden(True)
        self.size_function.setHidden(True)
        self.rbtn_sizePar.setHidden(True)
        self.size_par.setHidden(True)
        self.label_size_symbolMax.setHidden(True)
        self.label_size_symbolMin.setHidden(True)
        self.size_symbolMax.setHidden(True)
        self.size_symbolMin.setHidden(True)
            
    def displaySizeWidgets(self):
        self.rbtn_sizeVar.setHidden(False)
        self.size_var.setHidden(False)
        self.size_function.setHidden(False)
        self.rbtn_sizePar.setHidden(False)
        self.size_par.setHidden(False)
        self.label_size_symbolMax.setHidden(False)
        self.label_size_symbolMin.setHidden(False)
        self.size_symbolMax.setHidden(False)
        self.size_symbolMin.setHidden(False)
            
    def hideRotationLayout(self):
        self.checkbox_varRotation.setHidden(True)
        self.hideRotationWidgets()

    def hideSizeLayout(self):
        self.checkbox_varSize.setHidden(True)
        self.checkbox_varSize.setChecked(False)
        self.hideSizeWidgets()

    def displayRotationLayout(self):
        self.checkbox_varRotation.setHidden(False)
        if self.checkbox_varRotation.isChecked():
            self.displayRotationWidgets()
    
    def displaySizeLayout(self):
        self.checkbox_varSize.setHidden(False)
        if self.checkbox_varSize.isChecked():
            self.displaySizeWidgets()
        
    def color_function_Changed(self,s):
        if s in self.time_values:
            if self.size_function.currentText() in self.time_values:
                self.size_function.setCurrentText(s) 
            if self.rotation_function.currentText() in self.time_values:
                self.rotation_function.setCurrentText(s) 
    
    def size_function_Changed(self,s):
        if s in self.time_values:
            if self.color_function.currentText() in self.time_values:
                self.color_function.setCurrentText(s) 
            if self.rotation_function.currentText() in self.time_values:
                self.rotation_function.setCurrentText(s) 
            
    def rotation_function_Changed(self,s):
        if s in self.time_values:
            if self.size_function.currentText() in self.time_values:
                self.size_function.setCurrentText(s) 
            if self.color_function.currentText() in self.time_values:
                self.color_function.setCurrentText(s) 
        
    def color_varChanged(self,s):
        self.color_function.clear()
        self.color_function.addItems(self.function_items)
        if s.split('$')[0]=='p':
            self.color_function.addItem('specific_dp')
                
        if s.split('$')[0]=='mdot' and self.rbtn_lines.isChecked():
            self.hideSizeLayout()
        else:
            self.displaySizeLayout()
            
        self.color_table_name=self.feature+'_'+self.type+'_'+s
        self.updateTimeRange(self.color_table_name if s else None)

    def size_varChanged(self,s):
        self.size_table_name=self.feature+'_'+self.type+'_'+s
        self.updateTimeRange(self.size_table_name if s else None)

    def rotation_varChanged(self,s):
        self.rotation_table_name=self.feature+'_'+self.type+'_'+s
        self.updateTimeRange(self.rotation_table_name if s else None)

    def getTimeRange(self,table):
        """(min time, max time) of a result table, cached per dialog (color, size and rotation select the same first table
        when the variables are loaded: it was queried 3 times with a full table scan), None if unknown"""
        if table not in self.time_ranges:
            try:
                self.time_ranges[table]=getResultTimeRange(self.cur,self.config['versionName'],table)
            except Exception:
                QgsMessageLog.logMessage(traceback.format_exc(),"Districts",MessageCritical)
                self.time_ranges[table]=None
        return self.time_ranges[table]

    def updateTimeRange(self,table):
        """extend the start/end time to the time range of the selected result table"""
        if not table:
            return
        time=self.getTimeRange(table)
        if time is None:
            self.label_starttime.setText('Start time, h')
            self.label_endtime.setText('End time, h')
            return
        try:
            current_min_time=getDatetimeFromString(self.label_starttime.text().split('min value=')[1][:-1])
            current_max_time=getDatetimeFromString(self.label_endtime.text().split('max value=')[1][:-1])
        except Exception:
            current_min_time=current_max_time=None
        if current_min_time is None or current_min_time>time[0]:
            self.label_starttime.setText('Start time, h (min value='+str(time[0])+')')
            self.starttime.setText(str(time[0]))
        if current_max_time is None or current_max_time<time[1]:
            self.label_endtime.setText('End time, h (max value='+str(time[1])+')')
            self.endtime.setText(str(time[1]))

    def dataGroupChanged(self,radioButto):
        self.featureGroupChanged(False)

    def featureGroupChanged(self,radioButto):
        self.color_var.clear()
        self.color_par.clear()
        self.size_var.clear()
        self.size_par.clear()
        self.rotation_var.clear()
        self.rotation_par.clear()
        if self.rbtn_mDatap.isChecked():
            dprint('Measurement data')
            self.type='m'
        elif self.rbtn_simData.isChecked():
            self.type='s'
        if self.rbtn_customers.isChecked():
            dprint('Customers')
            self.feature='customer'
            vars=getResultVars(self.cur,self.config,self.feature,self.type)
            pars=getTableAttr(self.cur,self.config,self.feature)
            dprint(vars)
            self.displayRotationLayout()
            self.label_lineSegVis.setHidden(True)
            self.lineSegVis.setHidden(True)
            self.displaySizeLayout()
        elif self.rbtn_plants.isChecked():
            dprint('Energy plants')
            self.feature='energy_plant'
            vars=getResultVars(self.cur,self.config,self.feature,self.type)
            pars=getTableAttr(self.cur,self.config,self.feature)
            self.displayRotationLayout()
            self.label_lineSegVis.setHidden(True)
            self.lineSegVis.setHidden(True)
            self.displaySizeLayout()
        elif self.rbtn_lines.isChecked():
            dprint('Lines')
            self.feature='line'
            vars=getResultVars(self.cur,self.config,self.feature,self.type)
            pars=getTableAttr(self.cur,self.config,self.feature)
            self.label_lineSegVis.setHidden(False)
            self.lineSegVis.setHidden(False)
            #hide rotation
            self.hideRotationLayout()
            self.checkbox_varRotation.setChecked(False)
            
        self.color_var.addItems(vars)
        self.color_par.addItems(pars)
        self.size_var.addItems(vars)
        self.size_par.addItems(pars)
        self.rotation_var.addItems(vars)
        self.rotation_par.addItems(pars)
        
class IDADistrictsPathReportsDialog(QDialog):
    def __init__(self,cur,config,dlg_main):
        """Initialize GUI for path reports"""
        super().__init__()
        self.setWindowTitle(self.tr("path_reports"))
        self.cur=cur
        self.config=config
        self.dlg_main=dlg_main
        self.title=None
        self.lids=None
        self.weak_point=None
        self.path=None
        self.line_data=None
        self.process_running=False

        #---------------info-------------------
        self.info_text=QTextEdit()
        self.info_text.setHtml(self.tr('info_pathreport'))   #rich text (bold, list)
        self.info_text.setReadOnly(True)
        self.info_text.document().setDocumentMargin(6)
        self.info_text.setMaximumHeight(self.fontMetrics().lineSpacing()*9+16)

        #---------------quantity-------------------
        group_box_quantity=QGroupBox(self.tr('quantity'))
        layout_rbtn_quantity = QHBoxLayout(group_box_quantity)
        group_quantity=QButtonGroup(self)
        self.rbtn_pathPressure = QRadioButton(self.tr('Pressure'))
        self.rbtn_pathTemp = QRadioButton(self.tr('Temperature'))
        self.rbtn_pathPressure.setChecked(True)
        layout_rbtn_quantity.addWidget(self.rbtn_pathPressure)
        layout_rbtn_quantity.addWidget(self.rbtn_pathTemp)
        layout_rbtn_quantity.addStretch()
        group_quantity.addButton(self.rbtn_pathPressure)
        group_quantity.addButton(self.rbtn_pathTemp)

        #---------------date-------------------
        group_box_date=QGroupBox(self.tr('date'))
        layout_date = QHBoxLayout(group_box_date)
        group_date=QButtonGroup(self)
        self.rbtn_maxValue = QRadioButton(self.tr('max_value'))
        self.rbtn_maxValue.setChecked(True)
        self.rbtn_Date = QRadioButton(self.tr('date_format_pathreport'))
        group_date.addButton(self.rbtn_maxValue)
        group_date.addButton(self.rbtn_Date)
        self.date_input = QLineEdit()
        self.date_input.setPlaceholderText('yyyy-MM-dd HH:mm:ss')
        layout_date.addWidget(self.rbtn_maxValue)
        layout_date.addWidget(self.rbtn_Date)
        layout_date.addWidget(self.date_input,1)

        #---------------path-------------------
        group_box_path=QGroupBox('Path')
        layout_path = QVBoxLayout(group_box_path)
        layout_rbtn_path = QHBoxLayout()
        self.rbtn_weakPoint = QRadioButton(self.tr('weak_point_customers'))
        self.rbtn_weakPoint.setChecked(True)
        self.rbtn_lineIds = QRadioButton(self.tr('line_ids'))
        self.rbtn_customer = QRadioButton(self.tr('customer_ids'))
        self.rbtn_energy_plant = QRadioButton(self.tr('energy_plant_ids'))
        layout_rbtn_path.addWidget(self.rbtn_weakPoint)
        layout_rbtn_path.addWidget(self.rbtn_lineIds)
        layout_rbtn_path.addWidget(self.rbtn_customer)
        layout_rbtn_path.addWidget(self.rbtn_energy_plant)
        layout_rbtn_path.addStretch()
        self.group_path=QButtonGroup(self)
        self.group_path.addButton(self.rbtn_weakPoint,1)
        self.group_path.addButton(self.rbtn_lineIds,2)
        self.group_path.addButton(self.rbtn_customer,3)
        self.group_path.addButton(self.rbtn_energy_plant,4)
        self.group_path.buttonClicked.connect(self.on_group_path_clicked)

        #id list with its buttons on the right
        layout_ids=QHBoxLayout()
        self.listWidget_ids= QListWidget()
        self.listWidget_ids.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.listWidget_ids.setMinimumHeight(100)
        layout_btn_list = QVBoxLayout()
        self.btn_addID=QPushButton(self.tr("add_id"))
        self.btn_addSelectedIDs=QPushButton(self.tr("add _elected_ids_from_map"))
        self.btn_deleteIDs=QPushButton(self.tr("delete_ids"))
        layout_btn_list.addWidget(self.btn_addID)
        layout_btn_list.addWidget(self.btn_addSelectedIDs)
        layout_btn_list.addWidget(self.btn_deleteIDs)
        layout_btn_list.addStretch()
        layout_ids.addWidget(self.listWidget_ids,1)
        layout_ids.addLayout(layout_btn_list)

        layout_path.addLayout(layout_rbtn_path)
        layout_path.addLayout(layout_ids)

        #---------------network settings (label | input rows)-------------------
        group_box_network=QGroupBox(tr('@default','network'))
        layout_network_settings=QFormLayout(group_box_network)
        self.network = QComboBox()
        self.network.currentTextChanged.connect(self.network_changed)
        self.main_plant = QComboBox()
        self.main_plant.currentTextChanged.connect(self.main_plant_changed)
        self.conn_type = QComboBox()
        self.conn_type.currentTextChanged.connect(self.conn_type_changed)
        self.sup_sequence =QComboBox()
        self.ret_sequence =QComboBox()
        self.f_conn_bundle_type = QComboBox()
        self.f_conn_bundle_type.currentTextChanged.connect(self.f_conn_bundle_type_changed)
        self.f_conn_type = QComboBox()
        self.dp_recalc =QCheckBox(self.tr('recalculate_supply_pressure_value_with_dp_min'))
        self.dp_min_recalc = QLineEdit()
        self.geodetic_p =QCheckBox(self.tr('show_geodetic_pressure'))
        self.geodetic_p.setChecked(True)

        layout_network_settings.addRow(tr('@default','network'),self.network)
        layout_network_settings.addRow(tr('@default','energy_plant'),self.main_plant)
        layout_network_settings.addRow(tr('@default','connection_types'),self.conn_type)
        layout_network_settings.addRow(self.tr('supply_sequence'),self.sup_sequence)
        layout_network_settings.addRow(self.tr('return_sequence'),self.ret_sequence)
        layout_network_settings.addRow(self.tr('feature_connection_bundle_type'),self.f_conn_bundle_type)
        layout_network_settings.addRow(self.tr('feature_connection_type'),self.f_conn_type)
        layout_network_settings.addRow(self.dp_recalc,self.dp_min_recalc)
        layout_network_settings.addRow(self.geodetic_p)

        #---------------progress and buttons-------------------
        self.progress=QProgressBar()
        layout_btn=QHBoxLayout()
        self.btn_ok=QPushButton(tr('@default','ok'))
        self.btn_ok.setDefault(True)
        self.btn_cancel=QPushButton(tr('@default','cancel'))
        layout_btn.addStretch()
        layout_btn.addWidget(self.btn_ok)
        layout_btn.addWidget(self.btn_cancel)

        #---------------set layouts together-------------------
        layout = QVBoxLayout()
        layout.addWidget(self.info_text)
        layout.addWidget(group_box_quantity)
        layout.addWidget(group_box_date)
        layout.addWidget(group_box_path,1)
        layout.addWidget(group_box_network)
        layout.addWidget(self.progress)
        layout.addLayout(layout_btn)
        self.setLayout(layout)
        self.resize(650,self.sizeHint().height())

        #enable inputs only where they apply
        self.rbtn_Date.toggled.connect(self.update_enabled)
        self.rbtn_pathPressure.toggled.connect(self.update_enabled)
        self.dp_recalc.toggled.connect(self.update_enabled)
        self.group_path.buttonClicked.connect(self.update_enabled)
        self.update_enabled()

        f_conn_types = getConnBundlesByType(self.cur,self.config,'customer')
        self.f_conn_bundle_type.addItems(f_conn_types)

    def update_enabled(self,*args):
        """enable the inputs which are used with the current choice"""
        self.date_input.setEnabled(self.rbtn_Date.isChecked())
        pressure=self.rbtn_pathPressure.isChecked()
        self.dp_recalc.setEnabled(pressure)
        self.dp_min_recalc.setEnabled(pressure and self.dp_recalc.isChecked())
        self.geodetic_p.setEnabled(pressure)
        #the weak point is searched among all customers, the id list is not used
        use_ids=not self.rbtn_weakPoint.isChecked()
        self.listWidget_ids.setEnabled(use_ids)
        self.btn_addID.setEnabled(use_ids)
        self.btn_addSelectedIDs.setEnabled(use_ids)
        self.btn_deleteIDs.setEnabled(use_ids)

    def add_combo_items(self, combo, new_items):
        dprint('add combo:'+str(new_items))

        # Add missing items
        for item in new_items:
            if combo.findText(item) == -1:
                combo.addItem(item)
 
    #def on_group_path_clicked(self,id):
    def on_group_path_clicked(self,button):
        id = self.group_path.id(button)
        if id!=getattr(self,'_path_id',1):
            #ids of another feature type are not valid any more
            self.listWidget_ids.clear()
        self._path_id=id
        dprint('on_group_path_clicked: '+str(id))
        
        self.f_conn_bundle_type.clear()
        f_conn_types = getConnBundlesByType(self.cur,self.config,'customer' if id in (1,2,3) else 'energy_plant')
        self.add_combo_items(self.f_conn_bundle_type,f_conn_types)
        if id==2:
            f_conn_types = getConnBundlesByType(self.cur,self.config,'energy_plant')
            self.add_combo_items(self.f_conn_bundle_type,f_conn_types)
    
    def f_conn_bundle_type_changed(self,s):
        dprint('f_conn_bundle_type changed: '+str(s))
        if self.f_conn_bundle_type.currentText():
            self.f_conn_type.clear() 
            self.f_conn_type.addItems(getConnTypesByConnBundleType(self.cur,self.config,self.f_conn_bundle_type.currentText()))    
        
    def network_changed(self,s):
        dprint(s)
        epids=getPlantIds(self.cur,self.config,network=s)
        dprint(epids)
        self.main_plant.clear()
        self.main_plant.addItems(epids)

    def main_plant_changed(self,s):
        dprint(s)
        conn_types=getConnTypesByFeature(self.cur,self.config,'energy_plant',s)
        dprint(conn_types)
        self.conn_type.clear()
        self.conn_type.addItems(conn_types)
        
    def conn_type_changed(self,s):
        dprint(s)
        sequences=getConnSequencesByConnType(self.cur,s)
        dprint(sequences)
        self.sup_sequence.clear()
        self.sup_sequence.addItems(sequences)
        self.ret_sequence.clear()
        self.ret_sequence.addItems(sequences)
        if sequences:
            self.ret_sequence.setCurrentText(sequences[-1])
        
    def update_progress(self,progress):
        self.progress.setValue(progress)
        
    def show_error_message(self, message):
        # Show the error message in a messageBar
        iface.messageBar().pushMessage(tr_msg("Error"), message, level=MessageCritical)
        
    def update_finished(self,message):
        if str(message)=='finished':
            self.showplot()
            #select lids in lines
            lines_layer=QgsProject.instance().mapLayersByName(tr('@default','lines'))   
            if lines_layer:             
                lines_layer[0].selectByExpression("id in {}".format(tuple([lid[0] for lid in self.lids])))
        
        self.dlg_main.statusMessage.setText(tr_msg(message))        
        self.process_running=False
        
    def showplot(self):
        dprint('show plot')
        if self.dp_recalc.isChecked() and self.rbtn_pathPressure.isChecked():
            if debug_enabled(): dprint(self.dp_min_recalc.text())
            ddp=self.weak_point['sup_f'] - self.weak_point['ret_f']-Decimal(self.dp_min_recalc.text())*100000
        else:
            ddp=0
        dprint(ddp)

        dprint(self.weak_point)
        dprint(self.line_data)
        quantity_data_sup=[self.weak_point['sup_ep']-ddp]+[lid['var1']-ddp for lid in self.line_data]+[self.weak_point['sup_f']-ddp]
        quantity_data_ret=[self.weak_point['ret_ep']]+[lid['var2'] for lid in self.line_data]+[self.weak_point['ret_f']]
        height=[self.weak_point['height_ep']]+[lid['height_j'] for lid in self.line_data]+[self.weak_point['height_f']]
        
        if not self.geodetic_p.isChecked() and self.rbtn_pathPressure.isChecked():
            network_info=getNetworkInfo(self.cur,self.config,self.network.currentText())
            dprint(network_info)
            estimator = MelinderFluidEstimator()
            res = estimator.solve_properties(network_info['liquid'], float(network_info['t_ref']), float(network_info['t_freeze']))
            dprint(res)
            DENSITY=Decimal(res['density'])
            GRAVITY = Decimal('9.80665')         # g in m/s^2

            # Set the first height element as the reference height
            h0 = Decimal(str(height[0]))

            # Lists to store corrected data
            sup_corrected = []
            ret_corrected = []

            # Process supply and return pressures
            for h, p_sup, p_ret in zip(height, quantity_data_sup, quantity_data_ret):
                # Calculate elevation delta relative to the first point
                delta_h = Decimal(str(h)) - h0
                
                # Calculate geodetic pressure component
                p_geodetic = DENSITY * GRAVITY * delta_h
                
                # Exclude geodetic pressure by adding it back to the measured value
                sup_corrected.append(p_sup + p_geodetic)
                ret_corrected.append(p_ret + p_geodetic)

            # Output results
            dprint("Corrected Supply Pressure:", sup_corrected)
            dprint("Corrected Return Pressure:", ret_corrected)
            quantity_data_sup=sup_corrected
            quantity_data_ret=ret_corrected
        
        if self.rbtn_pathPressure.isChecked():
            #show values in bar
            quantity_data_sup[:] = [x / 100000 for x in quantity_data_sup]
            quantity_data_ret[:] = [x / 100000 for x in quantity_data_ret]
        
        dprint(height)
        dprint(quantity_data_sup)
        dprint(quantity_data_ret)
        dprint(self.path)      
        
        # 1. Convert only the Y Decimals to floats
        y_float = [float(quantity_data_ret[0]), float(quantity_data_sup[0])]
        
        center_x = 0.0
        center_y = (y_float[0] + y_float[1]) / 2  # ~2.985

        # Calculate differential pressure (dp) at the end of the pipeline
        dp = quantity_data_sup[-1] - quantity_data_ret[-1]

        # --- SEPARATED MARKERS FOR HOLLOW CIRCLE + FILLED TRIANGLE ---
        # Marker 1: Perfect Outer Circle
        angles = np.linspace(0, 2 * np.pi, 25)
        circle_verts = [(np.cos(a), np.sin(a)) for a in angles]
        circle_codes = [Path.MOVETO] + [Path.LINETO] * (len(angles) - 2) + [Path.CLOSEPOLY]
        circle_marker = Path(circle_verts, circle_codes)

        # Marker 2: Internal Triangle (90° CCW / Pointing UP)
        top_v = (0.0, 1.0)
        bot_l = (-np.cos(np.radians(30)), -np.sin(np.radians(30)))
        bot_r = (np.cos(np.radians(30)), -np.sin(np.radians(30)))
        
        tri_verts = [top_v, bot_l, bot_r, top_v]
        tri_codes = [Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY]
        triangle_marker = Path(tri_verts, tri_codes)

        # --- VALVE MARKER SETUP (Vertical Hourglass) ---
        show_valve = float(dp) > 0.0
        if show_valve:
            # Center the valve vertically between the last data points
            y_float_end = [float(quantity_data_ret[-1]), float(quantity_data_sup[-1])]
            valve_x = self.path[-1]
            valve_y = (y_float_end[0] + y_float_end[1]) / 2

            # Two triangles touching at the center point (0.0, 0.0)
            valve_verts = [
                (0.0, 0.0), (-0.8, 1.0), (0.8, 1.0), (0.0, 0.0),   # Top triangle
                (0.0, 0.0), (-0.8, -1.0), (0.8, -1.0), (0.0, 0.0)  # Bottom triangle
            ]
            valve_codes = [
                Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY,
                Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY
            ]
            valve_marker = Path(valve_verts, valve_codes)
        # -------------------------------------------------------------
        
        SMALL_SIZE = 15
        MEDIUM_SIZE = 20
        BIGGER_SIZE = 25

        plt.rc('font', size=SMALL_SIZE)          
        plt.rc('axes', titlesize=SMALL_SIZE)     
        plt.rc('axes', labelsize=MEDIUM_SIZE)    
        plt.rc('xtick', labelsize=SMALL_SIZE)    
        plt.rc('ytick', labelsize=SMALL_SIZE)    
        plt.rc('legend', fontsize=SMALL_SIZE)    
        plt.rc('figure', titlesize=MEDIUM_SIZE)  
        plt.rc('figure', figsize=(30.0, 20.0))  
        
        fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True)
        fig.suptitle(self.title)
        
        ax1.plot(self.path, quantity_data_sup, linewidth=4.0)
        ax1.plot(self.path, quantity_data_ret, linewidth=4.0)
        ax1.plot([0, 0], y_float, linewidth=4.0, color='gray', linestyle='--', label='Pipeline Data')
        ax1.plot([self.path[-1], self.path[-1]], [quantity_data_sup[-1],quantity_data_ret[-1]], linewidth=4.0, color='gray', linestyle='--', label='Pipeline Data')
        
        # Layer the pump components cleanly on the left side
        ax1.plot(center_x, center_y, marker=circle_marker, markersize=40, 
                 markeredgecolor='black', markerfacecolor='white', markeredgewidth=2, zorder=4)
        ax1.plot(center_x, center_y, marker=triangle_marker, markersize=40, 
                 markeredgecolor='black', markerfacecolor='black', markeredgewidth=1, zorder=5)

        # Conditional placement of the valve on the right side
        if show_valve:
            ax1.plot(valve_x, valve_y, marker=valve_marker, markersize=35,
                     markeredgecolor='black', markerfacecolor='white', markeredgewidth=2, zorder=4)

        # 5. Set View Limits dynamically based on data ranges
        x_span = max(self.path) - min(self.path)
        if x_span == 0:
            x_span = 1.0 
            
        # 5% margin on both sides keeps icons completely visible inside plot bounds
        left_padding = x_span * 0.05
        right_padding = x_span * 0.05
        
        ax1.set_xlim(min(self.path) - left_padding, max(self.path) + right_padding)
        
        # --- FIX: DYNAMIC Y-LIMITS BASED ON ALL DATA ---
        # Convert the full datasets to floats to find the true min and max peaks
        all_sup_floats = [float(y) for y in quantity_data_sup]
        all_ret_floats = [float(y) for y in quantity_data_ret]
        
        # Combine them to find the absolute highest and lowest values on the whole graph
        absolute_min_y = min(min(all_sup_floats), min(all_ret_floats))
        absolute_max_y = max(max(all_sup_floats), max(all_ret_floats))
        
        # Calculate a vertical span to add a 10% breathing buffer at the top and bottom
        y_span = absolute_max_y - absolute_min_y
        if y_span == 0:
            y_span = 1.0  # Fallback if lines are perfectly flat
            
        y_padding = y_span * 0.10  # 10% margin
        
        # Apply the new dynamically scaled vertical limits
        ax1.set_ylim(absolute_min_y - y_padding, absolute_max_y + y_padding)

        ax1.grid(True)
        
        if self.rbtn_pathPressure.isChecked():
            ax1.set_ylabel(self.tr("pressure_bar"))
        else:
            ax1.set_ylabel(self.tr('Temperature')+', °C')
            
        ax2.plot(self.path, height, linewidth=3.0)    
        ax2.set_xlabel(self.tr("trench_m"))
        ax2.set_ylabel(self.tr("elevation_level_m"))
        ax2.grid(True)
        
        # Label x-axis only on the bottom-most subplot since they now share axes
        if self.rbtn_pathPressure.isChecked():
            ax1.set_ylabel(self.tr("pressure_bar"))
        else:
            ax1.set_ylabel(self.tr('Temperature')+', °C')
            
        ax2.plot(self.path, height, linewidth=3.0)    
        ax2.set_xlabel(self.tr("trench_m"))
        ax2.set_ylabel(self.tr("elevation_level_m"))
        ax2.grid(True)
        
        manager = plt.get_current_fig_manager()
        manager.window.showMaximized()
        plt.show() 
        
class LoadResultsDialog(QDialog):
    def __init__(self,dlg_main):
        """Constructor."""
        super().__init__()
        self.setWindowTitle(self.tr("load_simulation_results")) 
        self.dlg_main=dlg_main
        self.process_running=False
        
        #submodels
        layout_submodels=QVBoxLayout()
        label_submodels =QLabel(self.tr("submodels"))
        font=label_submodels.font()
        font.setPointSize(12)
        label_submodels.setFont(font)
        self.combo_submodels = CheckableComboBox()
        layout_submodels.addWidget(label_submodels)
        layout_submodels.addWidget(self.combo_submodels)
        
        #interpolate timestep
        layout_interpolation=QVBoxLayout()
        self.checkbox_timestep=QCheckBox(tr('@default','data_interpolation_s'))
        self.checkbox_timestep.stateChanged.connect(self.interpolation_dt_state)
        layout_interpolation.addWidget(self.checkbox_timestep)
        self.interpolation_dt=QLineEdit('')
        self.interpolation_dt.setHidden(True)
        layout_interpolation.addWidget(self.interpolation_dt)
        
        #buttons     
        layout_buttons = QHBoxLayout()
        self.btn_loadResults=QPushButton(self.tr("load_results"))
        layout_buttons.addWidget(self.btn_loadResults)
        self.btn_cancel=QPushButton(tr('@default',"cancel"))
        layout_buttons.addWidget(self.btn_cancel)
        
        #progress bar
        self.progress=QProgressBar()
        
        #---------------set layouts together-------------------
        self.text_info=infoTextEdit(['load_results_info'],160)
        layout_win = QVBoxLayout()
        layout_win.addWidget(self.text_info)
        #layout_win.addLayout(layout_submodels)
        layout_win.addLayout(layout_interpolation)
        layout_win.addLayout(layout_buttons)
        layout_win.addWidget(self.progress)
        
        self.setLayout(layout_win)
        
    def interpolation_dt_state(self,s):
        if checkState()==s:
            self.interpolation_dt.setHidden(False)
        else:
            self.interpolation_dt.setHidden(True)
    
    def update_progress(self,progress):
        self.progress.setValue(progress)

    def update_finished(self,message):
        self.process_running=False
        self.dlg_main.statusMessage.setText(message)