from qgis.core import QgsProperty, QgsVectorLayer, QgsProject, QgsApplication, QgsAuthMethodConfig, QgsDataSourceUri, Qgis, QgsMessageLog, QgsStyle
from qgis.PyQt.QtWidgets import QButtonGroup

from qgis.PyQt.QtCore import QRunnable, QThreadPool
from qgis.utils import iface
from qgis.PyQt.QtGui import QColor, QStandardItem

import os
import psycopg2
import psycopg2.sql
from qgis.PyQt import uic
from qgis.PyQt.QtWidgets import QDialog
from .utility_functions.compat import (
    MessageCritical, MessageInfo, MessageSuccess, MessageWarning, PolygonPropertyExtrusionHeight, PolygonPropertyHeight,
)
from .utility_functions.height_check import HEIGHT_CHECK_LAYERS, heightConsistency, heightGraduated
from .utility_functions.zeta import ZETA_LAYER_NAMES, ZETA_LAYERS, showZetaValues
from .utility_functions.db import (
    checkDBName, checkDBVersionConnected, copy_schema, dbConnect, getParentVersion, getProjectVersionNames, getTableAttr,
    getTableNumericAttr, setDistrictsModelerVersion2DB,
)
from .utility_functions.dialog import closeDialog, closeOtherDistrictsDialogs, infoTextEdit
from .utility_functions.files import createDir, districtsModelerTempDir, loadProjectConfig, writeProjectConfig
from .utility_functions.layer_visualization import (
    extract_group_fields, loadBoreholesLayer, loadLayersConfig, loadProjectLayers, loadTopologyLayers, on_form_changed,
    removeLayers, setupCustomerGFAValue, setupCustomerLoadValue, setupFeatureLayerDialog, setupHeightCheckActions,
    setupPipeDiameterStyleAction, setupZetaActions,
    setupVersionForm, stylePipeDiameter, updateTableSrid, valueRelationPipeBundleType, versionLayersAliasNames,
    writeLayersConfig,
)
from .utility_functions.reports import setupCustomerDataSheet
from .utility_functions.show_on_map import dropResultVisTables
from .utility_functions.translations import tr, tr_msg
from .utility_functions.utility import (
    checkString, copy_tree_filter_extensions_and_folders, get_districts_plugin_dir, load_plugin_settings,
    write_plugin_settings, zoomToLayer,
)
from .utility_functions.workers import (
    closeConnectionOnFinish,
    APISignals, WorkerCopyProject, WorkerExportProject, WorkerImportProject, WorkerLoadVersion, startWorkers,
)

import datetime
import tempfile
import shutil
import traceback
from collections import deque

from qgis._3d import (
    QgsVectorLayer3DRenderer,
    QgsPolygon3DSymbol,
    QgsPhongMaterialSettings
)
from .utility_functions.debug_log import dprint, debug_enabled

class ShowLoadAttributeDialog:
    def __init__(self,fid):
        self.dlg=LoadAttributeDialog()

        self.dlg.btn_ok.clicked.connect(lambda: setLoadAttribute(self.dlg,fid))
        self.dlg.btn_cancel.clicked.connect(lambda: closeDialog(self.dlg))
        self.dlg.show()
        
class ShowGFAAttributeDialog:
    def __init__(self,fid):
        self.dlg=GFAAttributeDialog()

        self.dlg.btn_ok.clicked.connect(lambda: setGFAAttribute(self.dlg,fid))
        self.dlg.btn_cancel.clicked.connect(lambda: closeDialog(self.dlg))
        self.dlg.show()
    
class ShowPipeDiameterStyleDialog:
    def __init__(self):
        self.dlg=PipeDiameterStyleDialog()

        self.dlg.btn_ok.clicked.connect(lambda: setPipeDiameterStyle(self.dlg))
        self.dlg.btn_cancel.clicked.connect(lambda: closeDialog(self.dlg))
        self.dlg.exec()

def setPipeDiameterStyle(dlg):
    if not stylePipeDiameter(dlg.cur, sequence=dlg.spinBox_sequence.value(), only_used=dlg.checkBox_onlyUsed.isChecked(),
                             show_labels=dlg.checkBox_showLabels.isChecked(), ramp_name=dlg.comboBox_colorRamp.currentText(),
                             invert_ramp=dlg.checkBox_invertRamp.isChecked(),
                             compare_version=dlg.parent_version if dlg.checkBox_compareParent.isChecked() else None,
                             version=dlg.config['versionName']):
        iface.messageBar().pushMessage(tr('@default','style_pipe_diameter'), tr('@default','no_pipe_bundles_found'), level=MessageInfo, duration=5)
        return
    closeDialog(dlg)

class ShowHeightCheckDialog:
    """action of the lines, customers and energy_plants layers: visualize the heights or check their consistency"""
    def __init__(self):
        self.dlg=HeightCheckDialog()

        self.dlg.btn_ok.clicked.connect(lambda: runHeightCheck(self.dlg))
        self.dlg.btn_cancel.clicked.connect(lambda: closeDialog(self.dlg))
        self.dlg.exec()

def runHeightCheck(dlg):
    layer_names=dlg.selectedLayers()
    if not layer_names:
        iface.messageBar().pushMessage(tr('@default','height_check'), tr('@default','no_layer_selected'), level=MessageWarning, duration=5)
        return
    title=tr('@default','height_check')
    dlg.btn_ok.setEnabled(False)
    try:
        if dlg.radioButton_graduated.isChecked():
            result=heightGraduated(dlg.cur, dlg.config['versionName'], layer_names, ramp_name=dlg.comboBox_colorRamp.currentText(),
                                   invert_ramp=dlg.checkBox_invertRamp.isChecked(), n_classes=dlg.spinBox_classes.value(),
                                   zero_is_missing=dlg.checkBox_zeroMissing.isChecked())
            if result is None:
                iface.messageBar().pushMessage(title, tr('@default','no_heights_found'), level=MessageWarning, duration=10)
            else:
                text=', '.join('{}: {} {}'.format(tr('@default',name), n_missing, tr('@default','z_missing'))
                               for name,(n,n_missing) in result.items() if n_missing)
                iface.messageBar().pushMessage(title, text or tr('@default','no_height_issues'),
                                               level=MessageWarning if text else MessageSuccess, duration=10)
        else:
            counts=heightConsistency(dlg.cur, dlg.config['versionName'], layer_names, dz_tolerance=dlg.spinBox_dzTolerance.value(),
                                     max_slope_pct=dlg.spinBox_maxSlope.value(), zero_is_missing=dlg.checkBox_zeroMissing.isChecked())
            text=', '.join('{}: {}'.format(tr('@default',issue), n) for issue,n in counts.items())
            iface.messageBar().pushMessage(title, text or tr('@default','no_height_issues'),
                                           level=MessageWarning if text else MessageSuccess, duration=10)
    except Exception:
        QgsMessageLog.logMessage(traceback.format_exc(), "Districts", MessageCritical)
        iface.messageBar().pushMessage(title, tr('@default','height_check_failed'), level=MessageCritical, duration=10)
        dlg.btn_ok.setEnabled(True)
        return
    closeDialog(dlg)

def setLoadAttribute(dlg,fid):
    title=tr('@default','set_load_attribute')
    try:
        specific_load=float(dlg.lineEdit_specificLoad.text().strip().replace(',','.'))
    except ValueError:
        iface.messageBar().pushMessage(title, tr_msg("The specific load '{}' is not a number!").format(
            dlg.lineEdit_specificLoad.text()), level=MessageCritical, duration=10)
        return
    writeCustomerAreaAttribute(dlg,fid,specific_load,title)

def setGFAAttribute(dlg,fid):
    writeCustomerAreaAttribute(dlg,fid,1.0,tr('@default','set_gfa_attribute'))

def writeCustomerAreaAttribute(dlg,fid,factor,title):
    """write the buildings' footprint area of each customer times factor into a numeric customer attribute"""
    version=dlg.config['versionName']
    new_attribute=dlg.radioButton_newAttribute.isChecked()
    if new_attribute:
        attribute_name=dlg.lineEdit_newAttribute.text().strip()
        if not checkString(attribute_name):
            return
        if attribute_name in getTableAttr(dlg.cur,dlg.config,'customer'):
            iface.messageBar().pushMessage(title, tr_msg("The attribute '{}' does already exist! Choose it as existing attribute or enter another name.").format(
                attribute_name), level=MessageCritical, duration=10)
            return
    else:
        attribute_name=dlg.comboBox_attribute.currentData()
        if not attribute_name:
            iface.messageBar().pushMessage(title, tr_msg("Please select an attribute!"), level=MessageCritical, duration=10)
            return
        if attribute_name not in getTableNumericAttr(dlg.cur,dlg.config,'customer'):
            iface.messageBar().pushMessage(title, tr_msg("The attribute '{}' is not numeric! Choose a numeric attribute or create a new one.").format(
                tr('@default',attribute_name)), level=MessageCritical, duration=10)
            return

    query=psycopg2.sql.SQL("")
    if new_attribute:
        query+=psycopg2.sql.SQL("ALTER TABLE {}.customers ADD COLUMN {} NUMERIC;\n").format(
            psycopg2.sql.Identifier(version),psycopg2.sql.Identifier(attribute_name))
    query+=psycopg2.sql.SQL("""WITH sub AS(
    SELECT substation_id,sum(ST_Area(geom))*%(factor)s AS area FROM {}.buildings GROUP BY substation_id
)
UPDATE {}.customers c SET {} = sub.area
    FROM sub
    WHERE c.id=sub.substation_id""").format(
        psycopg2.sql.Identifier(version),psycopg2.sql.Identifier(version),psycopg2.sql.Identifier(attribute_name))
    params={'factor':factor}
    if not dlg.checkBox_allCustomers.isChecked():
        query+=psycopg2.sql.SQL(" AND c.id = %(fid)s")
        params['fid']=fid
    try:
        # one statement string: on autocommit the ALTER and the UPDATE fail together
        dlg.cur.execute(query,params)
    except psycopg2.Error as e:
        QgsMessageLog.logMessage(traceback.format_exc(), "Districts", MessageCritical)
        iface.messageBar().pushMessage(title, tr_msg("Writing the attribute '{}' has failed: {}").format(
            attribute_name,str(e).strip()), level=MessageCritical, duration=10)
        return

    if new_attribute:
        layersConfig=loadLayersConfig(dlg.config,get_districts_plugin_dir(),dlg.config['projectName'])
        layer =QgsProject.instance().mapLayersByName(tr('@default','customers'))
        if layer:
            layer_name=layer[0].customProperty("original_layer_name") or 'customers'
            data = extract_group_fields(layer[0], layersConfig, layer_name)
            data.setdefault('physical_data',[]).append(attribute_name)
            layersConfig[layer_name]=data
            writeLayersConfig(dlg.config,dlg.config['projectName'],layersConfig)
        setupFeatureLayerDialog('customers',dlg.cur,dlg.config,get_districts_plugin_dir())

    closeDialog(dlg)
    
class LoadAttributeDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.config=load_plugin_settings()
        self.conn=dbConnect(self.config,True)
        closeConnectionOnFinish(self)
        if self.conn:
            self.cur=self.conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
        
        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_setLoadAttribute.ui")
        uic.loadUi(ui_path, self)
        self.lineEdit_specificLoad.setText('30')
        self.group_attribute=QButtonGroup(self)
        self.group_attribute.addButton(self.radioButton_existingAttribute) 
        self.radioButton_existingAttribute.setChecked(True)
        self.label_newAttribute.setHidden(True)
        self.lineEdit_newAttribute.setHidden(True)
        self.group_attribute.addButton(self.radioButton_newAttribute) 
        self.group_attribute.buttonClicked.connect(self.attributeChanged)
        

        existing_attributes=getTableNumericAttr(self.cur,self.config,'customer',withoutID=True)
        items={attribute : tr("@default",attribute) for attribute in existing_attributes}
        
        # Add items to the combobox, storing the original key as user data
        for original_key, translated_text in items.items():
            self.comboBox_attribute.addItem(translated_text, original_key) # The second argument is the userData
                    
        self.comboBox_attribute

    def attributeChanged(self,radioButton):
        if self.radioButton_existingAttribute.isChecked():
            showExistingAttribute=True
        else:
            showExistingAttribute=False
        self.label_attribute.setHidden(not showExistingAttribute)
        self.comboBox_attribute.setHidden(not showExistingAttribute)
        self.label_newAttribute.setHidden(showExistingAttribute)
        self.lineEdit_newAttribute.setHidden(showExistingAttribute)
        
class PipeDiameterStyleDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.config=load_plugin_settings()
        self.conn=dbConnect(self.config,True)
        closeConnectionOnFinish(self)
        if self.conn:
            self.cur=self.conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)

        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_stylePipeDiameter.ui")
        uic.loadUi(ui_path, self)

        ramp_names=QgsStyle.defaultStyle().colorRampNames()
        if 'Turbo' not in ramp_names:
            ramp_names=['Turbo']+ramp_names
        self.comboBox_colorRamp.addItems(ramp_names)
        self.comboBox_colorRamp.setCurrentText('Turbo')

        # limit the sequence to the pipe sequences existing in the pipe bundles
        self.cur.execute("""SELECT min(sequence) AS min, max(sequence) AS max FROM public.bundle_pipes;""")
        row=self.cur.fetchone()
        if row and row['max'] is not None:
            self.spinBox_sequence.setRange(int(row['min']),int(row['max']))

        # comparison with the parent version (difference of the inner diameter to the partner line, matched by geometry)
        self.parent_version=getParentVersion(self.cur,self.config['versionName'])
        self.checkBox_compareParent.setText('{} ({})'.format(tr('@default','compare_with_parent_version'),
                                                             self.parent_version or tr('@default','no_parent_version')))
        self.checkBox_compareParent.setEnabled(bool(self.parent_version))
        self.checkBox_compareParent.toggled.connect(self.compareParentToggled)

    def compareParentToggled(self,checked):
        """diverging color ramp for the differences (smaller blue, larger red), the previous one without comparison"""
        if checked:
            self.ramp_before=(self.comboBox_colorRamp.currentText(),self.checkBox_invertRamp.isChecked())
            if self.comboBox_colorRamp.findText('RdBu')>=0:
                self.comboBox_colorRamp.setCurrentText('RdBu')
                self.checkBox_invertRamp.setChecked(True)
        else:
            self.comboBox_colorRamp.setCurrentText(self.ramp_before[0])
            self.checkBox_invertRamp.setChecked(self.ramp_before[1])
        self.checkBox_onlyUsed.setEnabled(not checked)

class HeightCheckDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.config=load_plugin_settings()
        self.conn=dbConnect(self.config,True)
        closeConnectionOnFinish(self)
        if self.conn:
            self.cur=self.conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)

        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_heightCheck.ui")
        uic.loadUi(ui_path, self)

        ramp_names=QgsStyle.defaultStyle().colorRampNames()
        if 'Turbo' not in ramp_names:
            ramp_names=['Turbo']+ramp_names
        self.comboBox_colorRamp.addItems(ramp_names)
        self.comboBox_colorRamp.setCurrentText('Turbo')

        # layers which are not loaded can not be selected
        for layer_name in HEIGHT_CHECK_LAYERS:
            if not QgsProject.instance().mapLayersByName(tr('@default',layer_name)):
                checkbox=getattr(self,'checkBox_'+layer_name)
                checkbox.setChecked(False)
                checkbox.setEnabled(False)

        self.radioButton_graduated.toggled.connect(self.modeChanged)
        self.modeChanged()

    def modeChanged(self,*args):
        graduated=self.radioButton_graduated.isChecked()
        self.groupBox_graduated.setEnabled(graduated)
        self.groupBox_consistency.setEnabled(not graduated)

    def selectedLayers(self):
        return [layer_name for layer_name in HEIGHT_CHECK_LAYERS if getattr(self,'checkBox_'+layer_name).isChecked()]

class ShowZetaDialog:
    """action of the lines and junctions layers: visualize the zeta values used in the network model"""
    def __init__(self):
        self.dlg=ZetaDialog()

        self.dlg.btn_ok.clicked.connect(lambda: runZetaVisualization(self.dlg))
        self.dlg.btn_cancel.clicked.connect(lambda: closeDialog(self.dlg))
        self.dlg.exec()

def runZetaVisualization(dlg):
    layer_names=dlg.selectedLayers()
    title=tr('@default','zeta_values')
    if not layer_names:
        iface.messageBar().pushMessage(title, tr('@default','no_layer_selected'), level=MessageWarning, duration=5)
        return
    dlg.btn_ok.setEnabled(False)
    try:
        result=showZetaValues(dlg.cur, dlg.config['versionName'], layer_names, ramp_name=dlg.comboBox_colorRamp.currentText(),
                              invert_ramp=dlg.checkBox_invertRamp.isChecked(), n_classes=dlg.spinBox_classes.value(),
                              labels=dlg.checkBox_labels.isChecked(), friction=dlg.friction(),
                              color_by_share=dlg.checkBox_colorByShare.isChecked())
        text=', '.join('{}: {}/{} {} (max {:.2f})'.format(tr('@default',ZETA_LAYER_NAMES[name]), values[1], values[0],
                                                          tr('@default','with_zeta'), values[2])
                       for name,values in result.items() if name in ZETA_LAYER_NAMES)
        if 'local_share_median' in result:
            text+=', {}: {:.0f} %'.format(tr('@default','zeta_local_share_median'), result['local_share_median'])
        iface.messageBar().pushMessage(title, text, level=MessageSuccess, duration=10)
    except Exception:
        QgsMessageLog.logMessage(traceback.format_exc(), "Districts", MessageCritical)
        iface.messageBar().pushMessage(title, tr('@default','zeta_values_failed'), level=MessageCritical, duration=10)
        dlg.btn_ok.setEnabled(True)
        return
    closeDialog(dlg)

class ZetaDialog(QDialog):
    def __init__(self):
        super().__init__()
        from qgis.PyQt.QtWidgets import (
            QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout,
        )

        self.config=load_plugin_settings()
        self.conn=dbConnect(self.config,True)
        closeConnectionOnFinish(self)
        if self.conn:
            self.cur=self.conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)

        self.setWindowTitle(tr('@default','zeta_values'))
        self.text_info=infoTextEdit(['zeta_values_info','zeta_reference_info'],220)

        group_layers=QGroupBox(tr('@default','layers'))
        layout_layers=QVBoxLayout(group_layers)
        for layer_name in ZETA_LAYERS:
            checkbox=QCheckBox(tr('@default',ZETA_LAYER_NAMES[layer_name]))
            checkbox.setChecked(True)
            setattr(self,'checkBox_'+layer_name,checkbox)
            layout_layers.addWidget(checkbox)
        # layers which are not loaded can not be selected (connections need lines and junctions)
        for layer_name,names in [('lines',['lines','connections']),('junctions',['connections'])]:
            if not QgsProject.instance().mapLayersByName(tr('@default',layer_name)):
                for name in names:
                    getattr(self,'checkBox_'+name).setChecked(False)
                    getattr(self,'checkBox_'+name).setEnabled(False)

        group_style=QGroupBox(tr('@default','style'))
        layout_style=QFormLayout(group_style)
        self.comboBox_colorRamp=QComboBox()
        ramp_names=QgsStyle.defaultStyle().colorRampNames()
        if 'Turbo' not in ramp_names:
            ramp_names=['Turbo']+ramp_names
        self.comboBox_colorRamp.addItems(ramp_names)
        self.comboBox_colorRamp.setCurrentText('Turbo')
        layout_style.addRow(tr('@default','color_ramp'),self.comboBox_colorRamp)
        self.checkBox_invertRamp=QCheckBox(tr('@default','invert_color_ramp'))
        layout_style.addRow(self.checkBox_invertRamp)
        self.spinBox_classes=QSpinBox()
        self.spinBox_classes.setRange(2,20)
        self.spinBox_classes.setValue(5)
        layout_style.addRow(tr('@default','classes'),self.spinBox_classes)
        self.checkBox_labels=QCheckBox(tr('@default','zeta_labels'))
        self.checkBox_labels.setChecked(True)
        layout_style.addRow(self.checkBox_labels)

        # pipe friction of the lines as zeta (lambda * L / d) to compare the local losses with
        self.groupBox_friction=QGroupBox(tr('@default','zeta_pipe_friction'))
        self.groupBox_friction.setCheckable(True)
        self.groupBox_friction.setChecked(False)
        self.groupBox_friction.setToolTip(tr('@default','zeta_pipe_friction_tooltip'))
        layout_friction=QFormLayout(self.groupBox_friction)
        self.spinBox_velocity=QDoubleSpinBox()
        self.spinBox_velocity.setRange(0.05,5.0)
        self.spinBox_velocity.setSingleStep(0.1)
        self.spinBox_velocity.setDecimals(2)
        self.spinBox_velocity.setValue(1.0)
        self.spinBox_velocity.setSuffix(' m/s')
        layout_friction.addRow(tr('@default','flow_velocity'),self.spinBox_velocity)
        self.spinBox_viscosity=QDoubleSpinBox()
        self.spinBox_viscosity.setRange(0.1,10.0)
        self.spinBox_viscosity.setSingleStep(0.05)
        self.spinBox_viscosity.setDecimals(3)
        self.spinBox_viscosity.setValue(0.41)  # water at 70 Â°C (40 Â°C: 0.66)
        self.spinBox_viscosity.setSuffix(' mmÂ²/s')
        layout_friction.addRow(tr('@default','zeta_kinematic_viscosity'),self.spinBox_viscosity)
        self.checkBox_colorByShare=QCheckBox(tr('@default','zeta_color_by_share'))
        layout_friction.addRow(self.checkBox_colorByShare)
        if not self.checkBox_lines.isEnabled():
            self.groupBox_friction.setChecked(False)
            self.groupBox_friction.setEnabled(False)

        self.btn_ok=QPushButton(tr('@default','ok'))
        self.btn_cancel=QPushButton(tr('@default','cancel'))
        layout_buttons=QHBoxLayout()
        layout_buttons.addStretch()
        layout_buttons.addWidget(self.btn_ok)
        layout_buttons.addWidget(self.btn_cancel)

        layout=QVBoxLayout(self)
        layout.addWidget(self.text_info)
        layout.addWidget(group_layers)
        layout.addWidget(group_style)
        layout.addWidget(self.groupBox_friction)
        layout.addLayout(layout_buttons)

    def selectedLayers(self):
        return [layer_name for layer_name in ZETA_LAYERS if getattr(self,'checkBox_'+layer_name).isChecked()]

    def friction(self):
        """pipe friction settings or None"""
        if not self.groupBox_friction.isChecked():
            return None
        return {'velocity':self.spinBox_velocity.value(),'viscosity':self.spinBox_viscosity.value()*1e-6}

class GFAAttributeDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.config=load_plugin_settings()
        self.conn=dbConnect(self.config,True)
        closeConnectionOnFinish(self)
        if self.conn:
            self.cur=self.conn.cursor(cursor_factory = psycopg2.extras.RealDictCursor)
        
        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_setGFAAttribute.ui")
        uic.loadUi(ui_path, self)
        self.group_attribute=QButtonGroup(self)
        self.group_attribute.addButton(self.radioButton_existingAttribute) 
        self.radioButton_existingAttribute.setChecked(True)
        self.label_newAttribute.setHidden(True)
        self.lineEdit_newAttribute.setHidden(True)
        self.group_attribute.addButton(self.radioButton_newAttribute) 
        self.group_attribute.buttonClicked.connect(self.attributeChanged)
        

        existing_attributes=getTableNumericAttr(self.cur,self.config,'customer',withoutID=True)
        items={attribute : tr("@default",attribute) for attribute in existing_attributes}
        
        # Add items to the combobox, storing the original key as user data
        for original_key, translated_text in items.items():
            self.comboBox_attribute.addItem(translated_text, original_key) # The second argument is the userData
                    
        self.comboBox_attribute

    def attributeChanged(self,radioButton):
        if self.radioButton_existingAttribute.isChecked():
            showExistingAttribute=True
        else:
            showExistingAttribute=False
        self.label_attribute.setHidden(not showExistingAttribute)
        self.comboBox_attribute.setHidden(not showExistingAttribute)
        self.label_newAttribute.setHidden(showExistingAttribute)
        self.lineEdit_newAttribute.setHidden(showExistingAttribute)
        
def loadBuildingsLayer(uri,config,view,username,plugin_dir):
    uri.setDataSource(config['versionName'], "buildings", "geom")
    vlayer = QgsVectorLayer(uri.uri(False), tr('@default',"buildings"), "postgres")
        
    QgsProject.instance().addMapLayer(vlayer)
    """
    target_layer = QgsProject.instance().mapLayersByName('room_units')[0]
    config_layer = {'AllowMulti': False,
              'AllowNull': True,
              'FilterExpression': '',
              'Key': 'id',
              'Layer': target_layer.id(),
              'NofColumns': 1,
              'OrderByValue': False,
              'UseCompleter': False,
              'Value': 'name'}
    widget_setup = QgsEditorWidgetSetup('ValueRelation',config_layer)
    fields=vlayer.fields()
    field_idx = fields.indexOf('room_unit')
    vlayer.setEditorWidgetSetup(field_idx, widget_setup) 

    target_layer = QgsProject.instance().mapLayersByName('building_construction_standard')[0]
    config_layer = {'AllowMulti': False,
              'AllowNull': True,
              'FilterExpression': '',
              'Key': 'id',
              'Layer': target_layer.id(),
              'NofColumns': 1,
              'OrderByValue': False,
              'UseCompleter': False,
              'Value': 'construction_standard_name'}
    widget_setup = QgsEditorWidgetSetup('ValueRelation',config_layer)
    fields=vlayer.fields()
    field_idx = fields.indexOf('z_construction')
    vlayer.setEditorWidgetSetup(field_idx, widget_setup) 

    target_layer = QgsProject.instance().mapLayersByName('zone_templates')[0]
    config_layer = {'AllowMulti': False,
              'AllowNull': True,
              'FilterExpression': '',
              'Key': 'id',
              'Layer': target_layer.id(),
              'NofColumns': 1,
              'OrderByValue': False,
              'UseCompleter': False,
              'Value': 'name'}
    widget_setup = QgsEditorWidgetSetup('ValueRelation',config_layer)
    fields=vlayer.fields()
    field_idx = fields.indexOf('z_template')
    vlayer.setEditorWidgetSetup(field_idx, widget_setup) 
    """
    single_symbol_renderer = vlayer.renderer()
    symbol = single_symbol_renderer.symbol()
    symbol.setColor(QColor.fromRgb(25, 25, 25))
    
    vlayer.triggerRepaint()  # Refresh the layer to apply the changes
    view.refreshLayerSymbology(vlayer.id())
    
    # Create the 3D symbol
    symbol = QgsPolygon3DSymbol()

    # Set height offset and extrusion based on attribute fields
    ddp = symbol.dataDefinedProperties()
    ddp.setProperty(PolygonPropertyHeight, QgsProperty.fromField('z_bh_m'))
    ddp.setProperty(PolygonPropertyExtrusionHeight, QgsProperty.fromField('z_height_m'))
    symbol.setDataDefinedProperties(ddp)

    # Create material and set color
    material = QgsPhongMaterialSettings()
    material.setDiffuse(QColor('lightgray'))
    symbol.setMaterialSettings(material)

    # Create renderer (no layer argument anymore!)
    renderer3d = QgsVectorLayer3DRenderer(symbol)

    # Apply the 3D renderer to the layer
    vlayer.setRenderer3D(renderer3d)
    
    vlayer.editFormConfigChanged.connect(lambda layer=vlayer: on_form_changed(config,plugin_dir,config['projectName'],layer))

    # Refresh the map canvas to apply changes
    iface.mapCanvas().refresh()
    
    target_action_name = "New &3D Map View"
    
    #open 3D map view
    """
    for action in iface.mainWindow().findChildren(QAction):
        if action.text() == target_action_name:
            action.trigger()
            break
    else:
    """
    
def treeItem_add(level, mdlIdx,dlg,main):
    """Function to add new project version and add child item to treeview"""
    main.dlg.update_progress(0)
    versionName=dlg.input.text()
    description=dlg.input_description.text()
    dprint('****************add version*****************')
    if versionName:
        newVersionName=checkIfVersionIsNew(main.cur,versionName)
        if newVersionName:
            if checkString(versionName):
                main.dlg.update_progress(1)
                item = main.model.itemFromIndex(mdlIdx)
                if not item:
                    return
                #Creating version --> new schema in project, copied in a worker so QGIS does not block
                auth_cfg = QgsAuthMethodConfig()
                QgsApplication.authManager().loadAuthenticationConfig(main.config["auth_id"], auth_cfg, True)
                main.worker_addVersion = WorkerAddChildVersion(cur=main.cur,config=main.config,plugin_dir=main.plugin_dir,baseName=item.text(),versionName=versionName,description=description,
                    username=auth_cfg.config("username"),password=auth_cfg.config("password"))
                main.worker_addVersion.signals.progress.connect(main.dlg.update_progress)
                main.worker_addVersion.signals.error.connect(lambda message: finishedAddChildVersionError(message,main))
                main.worker_addVersion.signals.finished.connect(lambda: finishedAddChildVersion(versionName,dlg,main))
                startWorkers([main.worker_addVersion],dlg.btn_ok)
        else:
            main.dlg.update_progress(0)
            iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Base version {} does already exist!").format(versionName), level=MessageInfo)
    else:
        main.dlg.update_progress(0)
        iface.messageBar().pushMessage(tr_msg("Info"), tr_msg("Please enter a version name!"), level=MessageInfo)

class WorkerAddChildVersion(QRunnable):
    """Copies the schema and the version directory of baseName to the new child version versionName."""
    def __init__(self,cur,config,plugin_dir,baseName,versionName,description,username,password):
        super().__init__()
        self.signals=APISignals()
        self.cur=cur
        # the base is the clicked version, not necessarily the loaded one
        self.config=dict(config,versionName=baseName)
        self.plugin_dir=plugin_dir
        self.versionName=versionName
        self.description=description
        self.username=username
        self.password=password

    def run(self):
        from .utility_functions.hydraulic_balancing import createChildVersion
        try:
            self.signals.progress.emit(10)
            createChildVersion(self.cur,self.config,self.plugin_dir,self.versionName,self.description,self.username,self.password)
            self.signals.progress.emit(50)
            self.signals.finished.emit(self.versionName)
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(),"Districts",MessageCritical)
            self.signals.error.emit(str(e))

def finishedAddChildVersion(versionName,dlg,main):
    importData(main.model,getVersionData(main.cur))
    main.dlg.treeViewVersions.expandAll()
    main.config['versionName']=versionName
    write_plugin_settings(main.config)
    loadVersion(main=main)
    item=get_item_by_text(versionName,main)
    highlight_item(item,main.model.invisibleRootItem())
    main.dlg.treeViewVersions.viewport().update()
    main.dlg.statusMessage.setText(tr_msg('New child version created: ')+versionName)
    main.dlg.update_progress(100)
    closeDialog(dlg)

def finishedAddChildVersionError(message,main):
    main.dlg.update_progress(0)
    iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Creating the child version has failed: {} See message log 'Districts' for details.").format(message), level=MessageCritical)

def treeItem_saveAs(level, mdlIdx,main,dlg):
    """Function to save project version As and add base item to treeview"""
    main.dlg.update_progress(0)
    versionName=main.dlg_saveAsVersion.input.text()
    description=main.dlg_saveAsVersion.input_description.text()
    if versionName:
        newVersionName=checkIfVersionIsNew(main.cur,versionName)
        if newVersionName:
            #Creating version --> new schema in project        
            item = main.model.itemFromIndex(mdlIdx)
            baseName=item.text()

            sql = 'INSERT INTO public.versionhandling (name,id_base,description) VALUES (\''+versionName+'\',0,\''+description+'\');' # nosec B608
            dprint(sql)
            main.cur.execute(sql)

            temp_key = QStandardItem(versionName)
            temp_value1 = QStandardItem('')
            main.model.itemFromIndex(mdlIdx).appendRow([temp_key, temp_value1])
                
            auth_cfg = QgsAuthMethodConfig()
            QgsApplication.authManager().loadAuthenticationConfig(main.config["auth_id"], auth_cfg, True)

            copy_schema(baseName,versionName,main.config,main.cur,main.plugin_dir,auth_cfg.config("username"), auth_cfg.config("password"))
            data=getVersionData(main.cur)
            importData(main.model,data)
            
            highlight_item(get_item_by_text(main.config['versionName'],main),main.model.invisibleRootItem())
            
            copyVersionFiles(main.config,main.plugin_dir,baseName,versionName)
            
            main.dlg.treeViewVersions.expandAll()   
            main.dlg.statusMessage.setText(tr_msg('New base version created: ')+versionName)
            main.dlg.update_progress(100)
            closeDialog(dlg)
        else:
            main.dlg.update_progress(0)
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Base version {} does already exist!").format(versionName), level=MessageCritical)
    else:
        main.dlg.update_progress(0)
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Please enter a version name!"), level=MessageCritical)

def getDescription(versionName,cur):
    sql='SELECT description FROM public.versionhandling WHERE name=\''+versionName+'\';' # nosec B608
    cur.execute(sql)
    return cur.fetchone()['description']   
   
def treeItem_rename(level,mdlIdx,main,dlg): 
    """ Renames a project version, if the version name does not exist and is not empty"""
    dprint('Rename')
    versionName=main.dlg_renameVersion.input.text()
    description=main.dlg_renameVersion.input_description.text()
    if versionName:
        try:
            newVersionName=checkIfVersionIsNew(main.cur,versionName)
            item = main.model.itemFromIndex(mdlIdx)
            oldSchemaName=item.text()
            # keeping the name only edits the description; another version's name must not take this description
            if not newVersionName and versionName!=oldSchemaName:
                iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Version {} does already exist!").format(versionName), level=MessageCritical)
                return
            if newVersionName:
                dprint(oldSchemaName)
                newSchemaName=versionName
                dprint(newSchemaName)
                main.model.setData(mdlIdx, versionName)
                sql = 'ALTER SCHEMA "'+oldSchemaName+'" RENAME TO "'+newSchemaName+'";' # nosec B608
                dprint(sql)
                main.cur.execute(sql)
                sql = 'UPDATE public.versionhandling SET name= \''+newSchemaName+'\' WHERE name= \''+oldSchemaName+'\';'# nosec B608
                dprint(sql)
                main.cur.execute(sql)
                os.rename(main.config['pathProjects']+'{}\\versions\\'.format(main.config['projectName'])+oldSchemaName, main.config['pathProjects']+'{}\\versions\\'.format(main.config['projectName'])+newSchemaName)
            main.cur.execute('UPDATE public.versionhandling SET description = %s WHERE name = %s;',(description,versionName))
            data=getVersionData(main.cur)
            importData(main.model,data)
            if oldSchemaName==main.config['versionName']:
                main.config['versionName']=versionName
                write_plugin_settings(main.config)
                loadVersion(main=main)
            highlight_item(get_item_by_text(main.config['versionName'],main),main.model.invisibleRootItem())            
            main.dlg.treeViewVersions.expandAll()
            
            closeDialog(dlg)
            
            main.dlg.statusMessage.setText(tr_msg('Rename version "{}" to "{}" completed!').format(oldSchemaName,versionName))
        except Exception as e:
            main.dlg.statusMessage.setText(tr_msg('Rename version "{}" to "{}" failed!').format(oldSchemaName,versionName))
    else:
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Please enter a version name!"), level=MessageCritical)           
        
def treeItem_delete(item,dlg,main):
    """Function to delete project version and removes it from the tree"""
    dprint('--treeItem_delete--')
    # disable the delete button while the version is deleted (closed on success, re-enabled on error)
    dlg.btn_ok.setEnabled(False)
    dlg.btn_ok.repaint()
    try:
        _treeItem_delete(item,dlg,main)
    except Exception:
        dlg.btn_ok.setEnabled(True)
        raise

def _treeItem_delete(item,dlg,main):
    main.dlg.update_progress(1)
    try:
        sql = 'DROP SCHEMA "'+item.text()+'" CASCADE;'
        dprint(sql)
        main.cur.execute(sql)
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
    try:
        idBase=''
        sql="SELECT id, id_base FROM public.versionhandling WHERE name = '"+item.text()+"';" # nosec B608
        dprint(sql)
        main.cur.execute(sql)
        sql=''
        for base in main.cur.fetchall():
            dprint(base)
            sql += 'UPDATE public.versionhandling SET id_base = {} WHERE id_base ='.format(base['id_base'])+str(base['id'])+';\n' # nosec B608
        dprint(sql)
        main.cur.execute(sql)         
        
        sql = 'DELETE FROM public.versionhandling WHERE name = \''+item.text()+'\';'# nosec B608
        dprint(sql)
        main.cur.execute(sql)
        
        #delete modelling plugin folder if exists
        if os.path.exists(main.config['pathProjects']+'{}\\versions\\{}\\'.format(main.config['projectName'],item.text())):
            shutil.rmtree(main.config['pathProjects']+'{}\\versions\\{}\\'.format(main.config['projectName'],item.text()))
        if item.parent():
            main.config['versionName']=item.parent().text()
        else:
            main.config['versionName']=''
        write_plugin_settings(main.config)
        removeLayers() 
        main.dlg.update_progress(100)
    except Exception:
        main.dlg.update_progress(0)

    if item.parent():
        item.parent().removeRow(item.row())
    else:
        main.model.removeRow(item.row())
    data=getVersionData(main.cur)
    importData(main.model,data)
    main.dlg.treeViewVersions.expandAll() 
    closeDialog(dlg)
        
def getVersionData(cur):
    data=[]
    try:
        sql = 'SELECT id ,id_base ,name ,description FROM public.versionhandling;'
        cur.execute(sql)
        for version in cur.fetchall():
            data.append({'unique_id': version['id'], 'parent_id': version['id_base'], 'name': version['name'], 'description': version['description']})
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
    dprint(data)
    return data
        
def checkIfVersionIsNew(cur,versionName):
    sql='SELECT schema_name FROM information_schema.schemata;'
    cur.execute(sql)
    newVersionName=True
    for schema in cur.fetchall():
        if schema['schema_name']==versionName:
            newVersionName=False   
    return newVersionName
        
def addBaseVersion(dlg,main):
    """add new base version to DB if a version name is entered and version does not exists in DB"""
    main.config['versionName']=dlg.input.text()
    description=dlg.input_description.text()
    if debug_enabled(): dprint(main.config['versionName'])
    if main.config['versionName']:
        #check if version name exists
        newVersionName=checkIfVersionIsNew(main.cur,main.config['versionName'])
        dprint(newVersionName)        
        if newVersionName:
            if checkString(main.config['versionName']):
                main.dlg.update_progress(1)

                #Creating version --> new schema in project      
                sql = 'CREATE SCHEMA IF NOT EXISTS "'+main.config['versionName']+'";'
                dprint(sql)
                main.cur.execute(sql) 

                idBase=0
                sql = 'INSERT INTO public.versionhandling (name,id_base,description) VALUES (\''+main.config['versionName']+'\','+str(idBase)+',\''+description+'\');' # nosec B608
                dprint(sql)
                main.cur.execute(sql) 
                
                #create tables in new schema
                filedata=""
                temp_folder = districtsModelerTempDir()
                if os.path.exists(main.plugin_dir+"\\DB_versionTablesDefault.txt"):
                    with open(main.plugin_dir+"\\DB_versionTablesDefault.txt", "r") as myfile:
                        for line in myfile:
                            filedata=filedata+line
                    newdata = filedata.replace("$versionName$", main.config['versionName'])
                    newdata = newdata.replace("$srid$", main.projectConfig['srid'])
                    newdata = newdata.replace("$plugins_path$", main.plugin_dir)
                    newdata = newdata.replace("$districts_path$", main.config['pathDistricts'])
                    
                    with open(temp_folder+"DB_versionTables.txt",'w') as myfile:
                        myfile.write(newdata)   
                    dprint(newdata)
                    main.cur.execute(newdata)
                    
                #insert data in new schema
                filedata=""
                if os.path.exists(main.plugin_dir+"\\DB_versionTablesDefault_data.txt"):
                    with open(main.plugin_dir+"\\DB_versionTablesDefault_data.txt", "r") as myfile:
                        for line in myfile:
                            filedata=filedata+line
                    newdata = filedata.replace("$versionName$", main.config['versionName'])
                    newdata = newdata.replace("$plugins_path$", main.plugin_dir)
                    
                    with open(temp_folder+"DB_versionTables_data.txt",'w') as myfile:
                        myfile.write(newdata)     
                    main.cur.execute(newdata)
                    
                #create version directory & copy climate files
                createNewVersionFiles(main.config,main.plugin_dir)

                data=getVersionData(main.cur)
                importData(main.model,data)
                main.dlg.treeViewVersions.expandAll() 
                loadVersion(main=main)
                closeDialog(dlg)
        else:
            iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Base version {} does already exist!").format(main.config['versionName']), level=MessageCritical)
    else:
        iface.messageBar().pushMessage(tr_msg("Error"), tr_msg("Please enter a version name!"), level=MessageCritical)

def copyVersionFiles(config,plugin_dir,base_name,new_name):
    versions_dir=config['pathProjects']+'{}\\versions\\'.format(config['projectName'])
    copy_tree_filter_extensions_and_folders(versions_dir+base_name,versions_dir+new_name,exclude_extensions=['prn'])
    
def createNewVersionFiles(config,plugin_dir):
    versions_dir=config['pathProjects']+'{}\\versions'.format(config['projectName'])
    createDir(versions_dir,config['versionName'])             
                
# Function to load version from treeview
def treeItem_load(item, mdlIdx,main):
    main.config['versionName'] = item.text()
    write_plugin_settings(main.config)
    loadVersion(item=item,main=main)
        
def showProjectConfigData(dlg,main):
    """ Show the onfiguration data from file configIDADistricts.txt"""
    dprint('--showProjectConfigData--')
    if main.conn:
        main.projectConfig=loadProjectConfig(main.config)       
        dprint(main.projectConfig)
        if main.projectConfig.get('srid'):
            dlg.srid.setText(main.projectConfig['srid'])
        else:
            iface.messageBar().pushMessage(tr_msg("Warning"), tr_msg("Project config not found!"), level=MessageInfo)        
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_db_connection'), level=MessageInfo)        

def saveProjectConfigSettings(dlg,main):
    """ save project config data to file projectConfig.txt"""
    dprint('saveProjectConfigSettings')    
    srid_old=main.projectConfig['srid']        
    main.projectConfig['srid']=dlg.srid.text()

    if main.conn:
        writeProjectConfig(main.config,main.config['projectName'],main.projectConfig)
        projectVersions=getProjectVersionNames(main.cur)
        
        if srid_old!=main.projectConfig['srid']:
            updateTableSrid(projectVersions,main.cur,main.projectConfig['srid'])
        if checkDBVersionConnected(main.config,False) and srid_old!=main.projectConfig['srid']:
            loadVersionLayers(main.config,main.cur,main.plugin_dir)
        main.dlg.btn_sridProject.setText('EPSG: '+str(main.projectConfig['srid']))

            
    dlg.close()
        
def importData(model, data, root=None):
    dprint(model)
    if model:
        model.setRowCount(0)
        if root is None:
            root = model.invisibleRootItem()
        seen = {}   # List of  QStandardItem
        values = deque(data)
        while values:
            value = values.popleft()
            if value['parent_id'] == 0:
                parent = root
            else:
                pid = value['parent_id']
                if pid not in seen:
                    values.append(value)
                    continue
                parent = seen[pid]
            unique_id = value['unique_id']
            parent.appendRow([
                QStandardItem(value['name']),
                QStandardItem(value['description'])
            ])
            seen[unique_id] = parent.child(parent.rowCount() - 1)
            
def deleteProject(projectName,main_dlg,cur_postgres,plugin_dir,config,model,dlg=None):
    """Drop selected DB """
    if dlg is not None:
        # disable the delete button while the project is deleted (closed on success, re-enabled on error)
        dlg.btn_ok.setEnabled(False)
        dlg.btn_ok.repaint()
    try:
        _deleteProject(projectName,main_dlg,cur_postgres,config,model,dlg)
    except Exception:
        if dlg is not None:
            dlg.btn_ok.setEnabled(True)
        raise

def _deleteProject(projectName,main_dlg,cur_postgres,config,model,dlg):
    index=main_dlg.selectProject.findText(projectName)
    if index!=-1:
        dprint('Delete DB: {}'.format(projectName))
        main_dlg.update_progress(1)
        
        #close open connections
        sql="""SELECT pg_terminate_backend(pg_stat_activity.pid)
FROM pg_stat_activity
WHERE pg_stat_activity.datname = '{}'
  AND pid <> pg_backend_pid();""".format(projectName) # nosec B608
        dprint(sql)
        cur_postgres.execute(sql)

        sql='DROP DATABASE IF EXISTS {};'.format(projectName) # nosec B608
        cur_postgres.execute(sql)
        main_dlg.selectProject.removeItem(index)
        
        #delete folders
        dir = os.path.normpath(os.path.join(config['pathProjects'], projectName))
        dprint(dir)
        try:
            shutil.rmtree(dir)
        except Exception:
            QgsMessageLog.logMessage(
                traceback.format_exc(),
                "Districts",
                MessageCritical
            )
  
        main_dlg.projectNames=[i for i in main_dlg.projectNames if i!=projectName]
        if projectName==config['projectName']:
            config['projectName']=''
            config['versionName']=''
            write_plugin_settings(config)
            removeLayers()
            data=[]
            importData(data,model)
        if dlg is not None:
            dlg.close()
        main_dlg.update_progress(100)
        main_dlg.statusMessage.setText(tr('@default','project_deleted').format(projectName))

            
def loadVersionLayers(config,cur,plugin_dir):
    """Loads the layers in QGIS"""
    removeLayers()    
            
    if debug_enabled(): dprint(config['projectName'])
    
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)

    uri = QgsDataSourceUri()
    uri.setConnection(config['host'], config['port'], config['projectName'], auth_cfg.config("username"), auth_cfg.config("password"))
    dprint(uri)

    view = iface.layerTreeView()
    loadTopologyLayers(config['versionName'],uri,config,auth_cfg.config("username"))   
    loadBuildingsLayer(uri,config,view,auth_cfg.config("username"),plugin_dir)    
    try: 
        #uri.setDataSource(config['versionName'], "submodels", "geom")
        #vlayer = QgsVectorLayer(uri.uri(False), "submodels", "postgres")
        #QgsProject.instance().addMapLayer(vlayer)
        #single_symbol_renderer = vlayer.renderer()
        #symbol = single_symbol_renderer.symbol()
        #symbol.setColor(QColor.fromRgb(255, 0, 0))
        #view.refreshLayerSymbology(vlayer.id())

        uri.setDataSource(config['versionName'], "streets", "geom")
        vlayer = QgsVectorLayer(uri.uri(False), tr('@default',"streets"), "postgres")
        vlayer.setCustomProperty("original_layer_name", 'streets')
        QgsProject.instance().addMapLayer(vlayer) 
        single_symbol_renderer = vlayer.renderer()
        symbol = single_symbol_renderer.symbol()
        symbol.setColor(QColor.fromRgb(131, 131, 131))
        symbol.setWidth(0.75)  
        view.refreshLayerSymbology(vlayer.id())
        vlayer.editFormConfigChanged.connect(lambda layer=vlayer: on_form_changed(config,plugin_dir,config['projectName'],layer))
        
        
    except Exception:
        QgsMessageLog.logMessage(
            traceback.format_exc(),
            "Districts",
            MessageCritical
        )
    
    loadProjectLayers(config['versionName'],uri,config,plugin_dir,cur,"postgres")
    view = iface.layerTreeView()
    #view.setLayerVisible(QgsProject.instance().mapLayersByName('submodels')[0], False)    
    # a layer that failed to load must not stop loading the rest of the version
    for name in ('streets', 'junctions'):
        layers = QgsProject.instance().mapLayersByName(tr('@default', name))
        if layers:
            view.setLayerVisible(layers[0], False)
        else:
            QgsMessageLog.logMessage("Layer {} of version {} not loaded".format(name, config['versionName']), "Districts", MessageWarning)

    
    loadBoreholesLayer(config['versionName'],uri,config,plugin_dir,cur,auth_cfg.config("username"))

   
    versionLayersAliasNames()
    setupVersionForm(cur,plugin_dir,config)
    setupCustomerDataSheet(config,plugin_dir,loadProjectConfig(config))
    setupCustomerLoadValue(config,plugin_dir,loadProjectConfig(config))
    setupCustomerGFAValue(config,plugin_dir,loadProjectConfig(config))
    setupPipeDiameterStyleAction()
    setupHeightCheckActions()
    setupZetaActions()

    valueRelationPipeBundleType()
    zoomToLayer('customers')
    
def finishedImportProject(dlg=None,main=None,projectName=''):
    dprint('+++finished import project+++')
    
    if main:
        dprint(main.config)
        dprint(projectName)
        main.dlg.projectNames.append(main.config['projectName'])
        main.dlg.selectProject.addItem(main.config['projectName'])
        main.dlg.selectProject.setCurrentText(main.config['projectName'])
        main.loadProject()
        # before loadVersion: its worker uses main.cur in another thread, and a psycopg2 cursor is not thread-safe
        setDistrictsModelerVersion2DB(main.cur,main.config)
        if dlg and dlg.selectTemplate.currentData() in ['heating_network','hc_network','secondary_network','dynamic_optimization','network_extension']:
            main.config['versionName']='base1'
            loadVersion(main=main)
        else:
            main.config['versionName']=''
            removeLayers()
        main.dlg.statusMessage.setText(tr_msg('New project created!'))
        main.process_running=False
    if dlg is None:
        main.config['versionName']=''

    write_plugin_settings(main.config)
    
    if dlg:
        dlg.process_running=False
        closeDialog(dlg)

def get_item_by_text(text,main):
    # Iterate over all the items in the model and find the one with the given text
    root_node = main.model.invisibleRootItem()
    
    def find_item_by_text(item, text):
        if item.text() == text:
            return item
        for row in range(item.rowCount()):
            child = item.child(row)
            found = find_item_by_text(child, text)
            if found:
                return found
        return None
    
    return find_item_by_text(root_node, text)  

# Function to highlight a specific item
def highlight_item(item,root_item):
    # Reset background of all items first
    reset_items_background(root_item)
    # Highlight the specific item
    item.setBackground(QColor(211, 211, 211))  # Bright Grey (RGB)

def reset_items_background(item):
    # Set the background of the current item to white
    item.setBackground(QColor(255, 255, 255))  # White color

    # Recursively reset the background of child items
    for row in range(item.rowCount()):
        reset_items_background(item.child(row))    

def finishedLoadVersion(main):
    main.config=load_plugin_settings()
    main.dlg.labelActiveProject.setText(main.config['projectName'])
    main.dlg.label_activeVersion.setText(main.config['versionName'])
    main.dlg.statusMessage.setText(tr('@default','version_loaded').format(main.config['versionName']))


def loadVersion(main=None,item=None):
    dprint('loadVersion')
    if main and main.conn:
        # dialogs opened for the previous version are no longer valid
        closeOtherDistrictsDialogs(main.dlg)
        if item is None:
            item=get_item_by_text(main.config['versionName'],main)
            
        auth_cfg = QgsAuthMethodConfig()
        QgsApplication.authManager().loadAuthenticationConfig(main.config["auth_id"], auth_cfg, True)
  
        uri = QgsDataSourceUri()
        uri.setConnection(main.config['host'], main.config['port'], main.config['projectName'], auth_cfg.config("username"), auth_cfg.config("password"))
        # results of 'show data on map' of the previous version (layers + temp.result_vis_* tables)
        dropResultVisTables(main.cur)
        loadVersionLayers(main.config,main.cur,main.plugin_dir)
        
        highlight_item(item,main.model.invisibleRootItem())
        main.dlg.treeViewVersions.viewport().update()
            
        worker_loadVersion = WorkerLoadVersion(config=main.config,cur=main.cur,dlg=main.dlg)
        worker_loadVersion.signals.error.connect(main.dlg.show_error_message)
        worker_loadVersion.signals.progress.connect(main.dlg.update_progress)      
        worker_loadVersion.signals.finished.connect(lambda: finishedLoadVersion(main))                
                    
        QThreadPool.globalInstance().start(worker_loadVersion)
    else:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_db_connection'), level=MessageInfo)        
    
    
def createNewProject(dlg,main):
    dprint('--create new project--')
    if dlg.process_running:
        return
    # disable the create button while the project is created (re-enabled on invalid input or worker error)
    dlg.btn_ok.setEnabled(False)
    dlg.update_progress(0)
    if not main.cur_postgres or main.dlg.projectNames is None:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_db_connection'), level=MessageInfo)
        dlg.btn_ok.setEnabled(True)
        return
    if not (checkString(dlg.project_name.text()) and checkDBName(dlg.project_name.text(),main.dlg.projectNames)):
        dlg.btn_ok.setEnabled(True)
        return
    dlg.update_progress(1)
    main.config['projectName']=dlg.project_name.text()
    if dlg.selectTemplate.currentData() in ['db_default_values','empty_project']:
        main.config['versionName']=''
        versionNames=[]
    else:
        main.config['versionName']='base1'
        versionNames=['base1']
    dprint(main.plugin_dir)
    project_name=dlg.selectTemplate.currentText().lower().replace(' ','_')
    if os.path.isdir(os.path.join(main.plugin_dir, 'templates', dlg.selectTemplate.currentData())):
        filename=main.plugin_dir+'\\templates\\'+dlg.selectTemplate.currentData()
        filename=filename.replace('/','\\')
    else:
        filename=main.config['pathDistricts']+'samples\\districts\\'+dlg.selectTemplate.currentData()
        filename=filename.replace('/','\\')
    dprint(filename)

    if dlg.checkbox_DBResults.isChecked():
        no_db_results=False
    else:
        no_db_results=True
    if dlg.checkbox_prn.isChecked():
        filter_extensions=[]
    else:
        filter_extensions=['.prn']
    filter_folders=[]
    if not dlg.checkbox_invokedFeatures.isChecked():
        filter_folders.append('invoked_customers')
        filter_folders.append('invoked_energy_plants')
        
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(main.config["auth_id"], auth_cfg, True)  
    dlg.update_progress(10)
    main.worker_newProject = WorkerImportProject(versionNames=versionNames,projectNames=main.dlg.projectNames,project_name=main.config['projectName'],filename=filename,config=main.config,password=auth_cfg.config("password"),username=auth_cfg.config("username"),plugin_dir=main.plugin_dir,cur=main.cur_postgres,dlg=dlg,filter_extensions=filter_extensions,filter_folders=filter_folders,no_db_results=no_db_results)
    main.worker_newProject.signals.progress.connect(dlg.update_progress)
    main.worker_newProject.signals.error.connect(dlg.show_error_message)
    main.worker_newProject.signals.failed.connect(lambda: dlg.btn_ok.setEnabled(True))
    main.worker_newProject.signals.finished.connect(lambda: finishedImportProject(dlg=dlg,main=main))                
    QThreadPool.globalInstance().start(main.worker_newProject)    
    
def saveProjectAs(dlg,main):
    """Copy the active project (database and project folder) under the name of the dialog; the copy is loaded with the
    same version when it is done"""
    if dlg.process_running:
        return
    source=main.config['projectName']
    target=dlg.project_name.text().strip()
    if not source:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_project_selected'), level=MessageInfo)
        return
    if not main.cur_postgres or main.dlg.projectNames is None:
        iface.messageBar().pushMessage(tr_msg("Info"), tr('@default','no_db_connection'), level=MessageInfo)
        return
    if not (checkString(target) and checkDBName(target,main.dlg.projectNames)):
        return
    dlg.process_running=True
    dlg.btn_ok.setEnabled(False)
    auth_cfg = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(main.config["auth_id"], auth_cfg, True)
    main.worker_saveProjectAs = WorkerCopyProject(main.config,source,target,auth_cfg.config("username"),auth_cfg.config("password"))
    main.worker_saveProjectAs.signals.progress.connect(dlg.update_progress)
    main.worker_saveProjectAs.signals.error.connect(dlg.show_error_message)
    main.worker_saveProjectAs.signals.failed.connect(lambda: _failedSaveProjectAs(dlg))
    main.worker_saveProjectAs.signals.finished.connect(lambda: finishedSaveProjectAs(dlg,main,source,target))
    QThreadPool.globalInstance().start(main.worker_saveProjectAs)

def _failedSaveProjectAs(dlg):
    dlg.process_running=False
    dlg.btn_ok.setEnabled(True)
    dlg.update_progress(0)

def finishedSaveProjectAs(dlg,main,source,target):
    versionName=main.config['versionName']
    main.dlg.projectNames.append(target)
    # without the signal the selection would load the copy without its version
    main.dlg.selectProject.blockSignals(True)
    main.dlg.selectProject.addItem(target)
    main.dlg.selectProject.setCurrentText(target)
    main.dlg.selectProject.blockSignals(False)
    main.config['projectName']=target
    write_plugin_settings(main.config)
    removeLayers()
    main.loadProject()
    if versionName and get_item_by_text(versionName,main):
        loadVersion(main=main)
    else:
        main.config['versionName']=''
        write_plugin_settings(main.config)
    dlg.process_running=False
    closeDialog(dlg)
    main.dlg.statusMessage.setText(tr_msg("Project {} saved as {}").format(source,target))

def exportProject(config=None,plugin_dir=None,filename=None,dlg=None,exportPrn=None,exportInvokedFeatures=None,exportDBResults=None,main_dlg=None,autosave=None):
    """Export the DB to a sql file and write the data center and modelling files to the folders + dDB description file --> zip"""
    dprint("Export project")
    dprint(filename)

    if not filename:
        # Get current date and time
        current_datetime = datetime.datetime.now()
        # Format the datetime to 'Year-Month-Day-HourMinuteSecond'
        formatted_datetime = current_datetime.strftime('%Y_%m_%d_%H%M%S')

        filename=tempfile.gettempdir()+'\\ida_districts\\'+config['projectName']+'_'+formatted_datetime
        
    if filename.split('\\') and filename.split('\\')[-1].split('.') and checkString(filename.split('\\')[-1].split('.')[0]):
        filter_extensions=[]
        if not exportPrn:
            filter_extensions.append('.prn')
        filter_folders=[]
        if not exportInvokedFeatures:
            filter_folders.append('invoked_customers')
            filter_folders.append('invoked_energy_plants')
        if not exportDBResults:
            no_db_results=True
        else:
            no_db_results=False

        if filename:
            auth_cfg = QgsAuthMethodConfig()
            QgsApplication.authManager().loadAuthenticationConfig(config["auth_id"], auth_cfg, True)
            worker_export = WorkerExportProject(plugin_dir=plugin_dir, filename=filename,config=config,password=auth_cfg.config("password"),username=auth_cfg.config("username"),filter_extensions=filter_extensions,filter_folders=filter_folders,no_db_results=no_db_results,autosave=autosave)
            if dlg:
                worker_export.signals.progress.connect(dlg.update_progress)
                worker_export.signals.error.connect(dlg.show_error_message)      
            worker_export.signals.finished.connect(lambda: finishedExportProject(config,filename,main_dlg))
            
            QThreadPool.globalInstance().start(worker_export)   
            
def finishedExportProject(config,filename,main_dlg):
    msg=tr_msg("Districts project ({}) saved: ").format(config['projectName'])+filename
    iface.messageBar().pushMessage(tr_msg("Info"), msg, level=MessageInfo)
    if main_dlg:    
        main_dlg.statusMessage.setText(msg)


