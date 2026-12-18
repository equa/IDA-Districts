from .utility_functions.translations import tr_msg
from qgis.PyQt import QtWidgets, QtCore, uic
from qgis.PyQt.QtCore import QSettings,QObject,pyqtSignal
import os
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QSize,QRectF
from qgis.PyQt.QtGui import QIcon,QPixmap
from qgis.PyQt.QtWidgets import QSizePolicy


from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QWidget
from qgis.PyQt.QtGui import QPainter

from qgis.utils import iface
from .utility_functions.compat import MessageCritical, get_event_pos
from .utility_functions.utility import getAuthNames, load_plugin_settings
from .utility_functions.debug_log import log_dir as debug_log_dir, log_file as debug_log_file
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
import sys

current_dir = os.path.dirname(__file__)
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from svg_label import SvgLabel

class SvgWidget(QWidget):
    def __init__(self, svg_file, parent=None):
        super().__init__(parent)
        self.renderer = QSvgRenderer(svg_file, self)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        rect = self.rect()
        svg_size = self.renderer.defaultSize()
        if svg_size.width() == 0 or svg_size.height() == 0:
            return
        
        scale = min(rect.width() / svg_size.width(), rect.height() / svg_size.height())
        w = svg_size.width() * scale
        h = svg_size.height() * scale
        x = (rect.width() - w) / 2
        y = (rect.height() - h) / 2
        
        self.renderer.render(painter, QRectF(x, y, w, h))
        
class FloatingTabDialog(QtWidgets.QDialog):
    """Floating window holding a detached tab"""

    def __init__(self, title, widget, parent_dialog):
        super().__init__(parent_dialog)
        self.setWindowTitle(title.replace("&&", "&"))
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.parent_dialog = parent_dialog
        self.content_widget = widget

        # Set widget parent to this dialog and show it
        widget.setParent(self)
        widget.show()

    def closeEvent(self, event):
        # Return tab to the main dialog
        self.parent_dialog.return_tab(self.content_widget, self.windowTitle().replace("&", "&&"))
        super().closeEvent(event)


class DistrictsSettingsDialog(QtWidgets.QDialog):
    def addAiKeyBox(self, config):
        layout = self.layout()
        layout.insertWidget(max(0, layout.count() - 1), aiKeyBox(self, config))

    def __init__(self,main):
        super().__init__()

        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_settings_dialog.ui")
        uic.loadUi(ui_path, self)
        
        config=load_plugin_settings()
        self.lineEdit_pathProjects.setText(config["pathProjects"].replace('////','//'))
        self.lineEdit_pathDistricts.setText(config["pathDistricts"].replace('////','//'))
        self.lineEdit_pathPostgresql.setText(config["pathPostgresql"].replace('////','//'))
        self.checkBox_debug.setChecked(config["debug"])
        self.checkBox_debug_console.setChecked(config["debug_console"])
        self.checkBox_debug_console.setEnabled(config["debug"])
        self.checkBox_debug.toggled.connect(self.checkBox_debug_console.setEnabled)
        self.lineEdit_debugLogFile.setText(debug_log_file())
        self.btn_openDebugLogFolder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(debug_log_dir())))
        self.groupBox_autosave.setChecked(config["autosave"])
        self.lineEdit_autosave_dt.setText(config["autosave_dt"])
        self.checkBox_exportInvokedFeatures.setChecked(config["exportInvokedFeatures"])
        self.checkBox_exportPrn.setChecked(config["exportPrn"])
        self.checkBox_exportDbResults.setChecked(config["exportDbResults"])
        self.lineEdit_host.setText(config["host"])
        self.lineEdit_port.setText(config["port"])
        
        self.btn_fileChoserIDADistrictsPath.clicked.connect(lambda: main.folderDialog(self, self.lineEdit_pathDistricts.text(),self.lineEdit_pathDistricts))
        self.btn_fileChoserPostgresqlPath.clicked.connect(lambda: main.folderDialog(self, self.lineEdit_pathPostgresql.text(),self.lineEdit_pathPostgresql))
        self.btn_fileChoserProjectPath.clicked.connect(lambda: main.folderDialog(self, self.lineEdit_pathProjects.text(),self.lineEdit_pathProjects))
        
        self.addAiKeyBox(config)
        self.auth_dict=getAuthNames()
        self.comboBox_AuthId.addItems(self.auth_dict)
        auth_name=[i for i in config["auth_id"] if i==config["auth_id"]]
        if auth_name:
            self.comboBox_AuthId.setCurrentText(auth_name)   

def aiKeyBox(dialog, config):
    """group 'AI assistant' of the settings dialog: the Anthropic API key, stored in the QGIS authentication database"""
    from .ai.access import storedApiKey
    box = QtWidgets.QGroupBox(tr_msg('AI assistant'))
    layout = QtWidgets.QFormLayout(box)
    dialog.lineEdit_aiKey = QtWidgets.QLineEdit()
    dialog.lineEdit_aiKey.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
    stored = bool(storedApiKey(config))
    dialog.lineEdit_aiKey.setPlaceholderText(tr_msg('stored (enter a new key to replace it)') if stored else tr_msg('sk-ant-...'))
    dialog.checkBox_aiKeyRemove = QtWidgets.QCheckBox(tr_msg('Remove the stored key'))
    dialog.checkBox_aiKeyRemove.setEnabled(stored)
    note = QtWidgets.QLabel(tr_msg('API key from an Anthropic Console account (platform.claude.com, billed per use) for the tab AI assistant, stored encrypted in the QGIS authentication database. '
                                   'If the field is empty, the tab uses the environment variable ANTHROPIC_API_KEY, if this computer has one. '
                                   'A Claude subscription (Pro, Max, Team) has no API key: with a subscription, use the MCP connection instead (Plugins → Districts Modeler → MCP configuration ...).'))
    note.setWordWrap(True)
    layout.addRow(tr_msg('API key'), dialog.lineEdit_aiKey)
    layout.addRow('', dialog.checkBox_aiKeyRemove)
    layout.addRow(note)
    return box


class CloseSignals(QObject):
    close=pyqtSignal(bool)
        
class DistrictsDialog(QtWidgets.QDialog):
    def __init__(self,plugin_dir):
        super().__init__()

        # Load UI
        ui_path = os.path.join(os.path.dirname(__file__), "districts_dialog_base.ui")
        uic.loadUi(ui_path, self)

        # Wrap it in a QIcon
        #project handling icons
        self.btn_settings.setIcon(QIcon(":/images/themes/default/mActionOptions.svg"))
        self.btn_createProject.setIcon(QIcon(":/images/themes/default/symbologyAdd.svg"))
        self.btn_addVersion.setIcon(QIcon(":/images/themes/default/symbologyAdd.svg"))
        self.btn_deleteProject.setIcon(QIcon(":/images/themes/default/symbologyRemove.svg"))
        # the icon of "save as" in the table dialogs (materials, pipes, ...)
        self.btn_saveAsProject.setIcon(QIcon(":/images/themes/default/mActionEditCopy.svg"))
        self.btn_deleteVersion.setIcon(QIcon(":/images/themes/default/symbologyRemove.svg"))
        self.btn_sridProject.setIcon(QIcon(":/images/themes/default/mActionCustomProjection.svg"))
        self.btn_importProject.setIcon(QIcon(":/images/themes/default/mActionSharingImport.svg"))
        self.btn_exportProject.setIcon(QIcon(":/images/themes/default/mActionSharingExport.svg"))
        self.btn_loadVersion.setIcon(QIcon(":/images/themes/default/mActionRefresh.svg"))
        self.btn_help.setIcon(QIcon(":/images/themes/default/mActionHelpContents.svg"))
        
        #resource icons
        self.btn_exportResources.setIcon(QIcon(":/images/themes/default/mActionSharingExport.svg"))
        self.btn_importResources.setIcon(QIcon(":/images/themes/default/mActionSharingImport.svg"))
        
        btn_size=30
        self.btn_manageEnergyPlantTemplates.setIcon(QIcon(os.path.join(plugin_dir, "icons/Plant.png")))
        self.btn_manageEnergyPlantTemplates.setIconSize(QSize(btn_size, btn_size))
        self.btn_manageCustomerTemplates.setIcon(QIcon(os.path.join(plugin_dir, "icons/Customer.png")))
        self.btn_manageCustomerTemplates.setIconSize(QSize(btn_size, btn_size))

        self.btn_defaults_plants.setIcon(QIcon(os.path.join(plugin_dir, "icons/Plant.png")))
        self.btn_defaults_plants.setIconSize(QSize(btn_size, btn_size))
        self.btn_defaults_customers.setIcon(QIcon(os.path.join(plugin_dir, "icons/Customer.png")))
        self.btn_defaults_customers.setIconSize(QSize(btn_size, btn_size))
        self.btn_defaults_lines.setIcon(QIcon(":/images/themes/default/mIconLineLayer.svg"))
        self.btn_defaults_lines.setIconSize(QSize(btn_size, btn_size))
        
        self.btn_connections.setIcon(QIcon(os.path.join(plugin_dir, "icons/Connection.svg")))
        self.btn_connections.setIconSize(QSize(btn_size, btn_size))
        self.btn_connection_types.setIcon(QIcon(os.path.join(plugin_dir, "icons/Connection_type.svg")))
        self.btn_connection_types.setIconSize(QSize(btn_size, btn_size))
        self.btn_conn_bundle_types.setIcon(QIcon(os.path.join(plugin_dir, "icons/Connection_bundle_type.svg")))
        self.btn_conn_bundle_types.setIconSize(QSize(btn_size, btn_size))
        self.label_connBundleImage.set_min_height(200)
        self.label_connBundleImage.set_min_width(300)
        self.label_connBundleImage.load_svg(os.path.join(plugin_dir, "icons/Connections.svg"))
        
        self.btn_materials.setIcon(QIcon(os.path.join(plugin_dir, "icons/materials.png")))
        self.btn_materials.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipe_constructions.setIcon(QIcon(os.path.join(plugin_dir, "icons/Pipe Construction.png")))
        self.btn_pipe_constructions.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipes.setIcon(QIcon(os.path.join(plugin_dir, "icons/pipe.png")))
        self.btn_pipes.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipe_series.setIcon(QIcon(":/images/themes/default/mActionOpenTable.svg"))
        self.btn_pipe_series.setIconSize(QSize(btn_size, btn_size))
        self.btn_ground_collectors.setIcon(QIcon(":/images/themes/default/mIconPolygonLayer.svg"))
        self.btn_ground_collectors.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipe_bundle_types.setIcon(QIcon(os.path.join(plugin_dir, "icons/pipebundle.png")))
        self.btn_pipe_bundle_types.setIconSize(QSize(btn_size, btn_size))


        
        #import icons
        self.btn_importFromOSM.setIcon(QIcon(":/images/themes/default/mActionSharingImport.svg"))
        self.btn_importFromOSM.setIconSize(QSize(20, 20))
        
        btn_size=30
        self.btn_importElevationData.setIcon(QIcon(":/images/themes/default/mActionElevationProfile.svg"))
        self.btn_importElevationData.setIconSize(QSize(btn_size, btn_size))
        self.btn_importPointLayer.setIcon(QIcon(":/images/themes/default/mIconPointLayer.svg"))
        self.btn_importPointLayer.setIconSize(QSize(btn_size, btn_size))
        self.btn_importNetworkTopologyFromLayer.setIcon(QIcon(":/images/themes/default/mIconLineLayer.svg"))
        self.btn_importNetworkTopologyFromLayer.setIconSize(QSize(btn_size, btn_size))
        self.btn_importMeasurements.setIcon(QIcon(":/images/themes/default/mActionMeasure.svg"))  
        self.btn_importMeasurements.setIconSize(QSize(btn_size, btn_size))
        

        #preprocessing
        self.btn_manageNetworks.setIcon(QIcon(os.path.join(plugin_dir, "icons/Manage Networks.png")))
        self.btn_manageNetworks.setIconSize(QSize(200, 200))          
        
        btn_size=150
        self.btn_pipeLayingAlgorithm.setIcon(QIcon(os.path.join(plugin_dir, "icons/Pipe_Laying_Algorithmn.png")))
        self.btn_pipeLayingAlgorithm.setIconSize(QSize(btn_size, btn_size))
        self.btn_mapFeatures.setIcon(QIcon(os.path.join(plugin_dir, "icons/LineMapping.png")))
        self.btn_mapFeatures.setIconSize(QSize(btn_size, btn_size))   
        self.btn_generateTopology.setIcon(QIcon(os.path.join(plugin_dir, "icons/Generate_Topology.png")))
        self.btn_generateTopology.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipeSizing.setIcon(QIcon(os.path.join(plugin_dir, "icons/Pipe_sizing.png")))
        self.btn_pipeSizing.setIconSize(QSize(btn_size, btn_size))        

        #modeling & simulation
        btn_size=100
        self.btn_modellingSettings.setIcon(QIcon(":/images/themes/default/propertyicons/settings.svg"))
        self.btn_modellingSettings.setIconSize(QSize(btn_size, btn_size))   
        self.btn_requestedOutputs.setIcon(QIcon(os.path.join(plugin_dir, "icons/Checkliste.png")))
        self.btn_requestedOutputs.setIconSize(QSize(btn_size, btn_size))   
        self.btn_statics_parameters.setIcon(QIcon(":/images/themes/default/mActionOptions.svg"))
        self.btn_statics_parameters.setIconSize(QSize(btn_size, btn_size))
        
        self.btn_parmMapping.setIcon(QIcon(os.path.join(plugin_dir, "icons/ParameterMapping.png")))
        self.btn_parmMapping.setIconSize(QSize(btn_size, btn_size))   
        self.btn_sensorSignals.setIcon(QIcon(":/images/themes/default/propertyicons/sensor.svg"))
        self.btn_sensorSignals.setIconSize(QSize(btn_size, btn_size))   
        self.btn_supervisory.setIcon(QIcon(os.path.join(plugin_dir, "icons/SupervisoryCTRL.png")))
        self.btn_supervisory.setIconSize(QSize(btn_size, btn_size))   
        self.btn_climateVersionData.setIcon(QIcon(os.path.join(plugin_dir, "icons/climate.png")))  
        self.btn_climateVersionData.setIconSize(QSize(btn_size, btn_size))
        self.btn_boreholeFieldSettings.setIcon(QIcon(os.path.join(plugin_dir, "icons/boreholefield.png")))  
        self.btn_boreholeFieldSettings.setIconSize(QSize(btn_size, btn_size))
        self.btn_calibration.setIcon(QIcon(os.path.join(plugin_dir, "icons/Calibration.png")))  
        self.btn_calibration.setIconSize(QSize(btn_size, btn_size))
        self.btn_statics_model.setIcon(QIcon(":/images/themes/default/mIconLineLayer.svg"))
        self.btn_statics_model.setIconSize(QSize(btn_size, btn_size))
        self.btn_statics_calculate.setIcon(QIcon(":/images/themes/default/mActionCalculateField.svg"))
        self.btn_statics_calculate.setIconSize(QSize(btn_size, btn_size))
        
        self.btn_buildModel.setIcon(QIcon(os.path.join(plugin_dir, "icons/BuildModel.png")))
        self.btn_buildModel.setIconSize(QSize(btn_size, btn_size))   
        self.btn_openModel.setIcon(QIcon(":/images/themes/default/mActionFileOpen.svg"))
        self.btn_openModel.setIconSize(QSize(btn_size, btn_size))   
        self.btn_featureModels.setIcon(QIcon(os.path.join(plugin_dir, "icons/FeatureModels.png")))
        self.btn_featureModels.setIconSize(QSize(btn_size, btn_size))   
        self.btn_runModel.setIcon(QIcon(":/images/themes/default/mTemporalNavigationAnimated.svg"))
        self.btn_runModel.setIconSize(QSize(btn_size, btn_size))
        self.btn_dynamicPipeSizing.setIcon(QIcon(os.path.join(plugin_dir, "icons/HydraulicBalancing.svg")))
        self.btn_dynamicPipeSizing.setIconSize(QSize(btn_size, btn_size))
        self.btn_costOptimization.setIcon(QIcon(os.path.join(plugin_dir, "icons/CostOptimization.svg")))
        self.btn_costOptimization.setIconSize(QSize(btn_size, btn_size))

        #results & visualization
        btn_size=100
        self.btn_loadResults.setIcon(QIcon(":/images/themes/default/dbmanager.svg"))
        self.btn_loadResults.setIconSize(QSize(btn_size, btn_size))   
        
        self.btn_path_reports.setIcon(QIcon(os.path.join(plugin_dir, "icons/pathreport.png")))
        self.btn_path_reports.setIconSize(QSize(btn_size, btn_size))  
        self.btn_plotLoadProfiles.setIcon(QIcon(os.path.join(plugin_dir, "icons/diagrams.png")))
        self.btn_plotLoadProfiles.setIconSize(QSize(btn_size, btn_size))  
        
        self.btn_networkReport.setIcon(QIcon(":/images/themes/default/mIconReport.svg"))
        self.btn_networkReport.setIconSize(QSize(btn_size, btn_size))
        self.btn_versionNpv.setIcon(QIcon(os.path.join(plugin_dir, "icons/VersionNpv.svg")))
        self.btn_versionNpv.setIconSize(QSize(btn_size, btn_size))
        
        self.btn_showDataOnMap.setIcon(QIcon(os.path.join(plugin_dir, "icons/map_plots.png")))
        self.btn_showDataOnMap.setIconSize(QSize(btn_size, btn_size))   
        self.btn_statics_results.setIcon(QIcon(":/images/themes/default/mActionIdentify.svg"))
        self.btn_statics_results.setIconSize(QSize(btn_size, btn_size))
        self.btn_compareVersions.setIcon(QIcon(os.path.join(plugin_dir, "icons/CompareVersions.svg")))
        self.btn_compareVersions.setIconSize(QSize(btn_size, btn_size))
        self.btn_pipePotential.setIcon(QIcon(os.path.join(plugin_dir, "icons/PipePotential.svg")))
        self.btn_pipePotential.setIconSize(QSize(btn_size, btn_size))
        
        # Drag state
        self._drag_start_pos = None
        self._floating_tabs = {}  # title -> (FloatingTabDialog, original_index)

        # Install event filter on tab bar for drag
        self.tabWidget.tabBar().installEventFilter(self)
        self.signals=CloseSignals()
        self.projetNames=[]
        
        font = self.projectNameLabel.font()
        font.setBold(True)
        self.projectNameLabel.setFont(font)
        font = self.versionNameLabel.font()
        font.setBold(True)
        self.versionNameLabel.setFont(font)   
        
    def update_progress(self,progress):
        self.progress.setValue(progress)
        
    def update_finished(self,message):
        self.statusMessage.setText(message)
        
    def show_error_message(self, message):
        # Show the error message in a messageBar
        iface.messageBar().pushMessage(tr_msg("Error"), message, level=MessageCritical)
        
    # ---------------- DRAG TAB TO FLOAT ----------------
    def eventFilter(self, source, event):
        tabbar = self.tabWidget.tabBar()
        if source is tabbar:
            if event.type() == QtCore.QEvent.Type.MouseButtonPress:
                if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
                    self._drag_start_pos = get_event_pos(event)

            elif event.type() == QtCore.QEvent.Type.MouseMove:
                if not self._drag_start_pos:
                    return False
                if not (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
                    return False
                if (get_event_pos(event) - self._drag_start_pos).manhattanLength() \
                        < QtWidgets.QApplication.startDragDistance():
                    return False

                index = self.tabWidget.currentIndex()
                if index < 0:
                    return False

                widget = self.tabWidget.widget(index)
                title = self.tabWidget.tabText(index)

                # --- Remove the tab completely and remember index ---
                self.tabWidget.removeTab(index)

                # --- Create floating window with the same widget ---
                floating = FloatingTabDialog(title, widget, self)
                floating.show()

                self._floating_tabs[title] = (floating, index)
                self._drag_start_pos = None
                return True

        return super().eventFilter(source, event)

    # ---------------- RETURN TAB FROM FLOATING ----------------
    def return_tab(self, widget, title):
        if title not in self._floating_tabs:
            return
        floating, index = self._floating_tabs[title]

        # Reparent the widget back to tabWidget
        widget.setParent(self.tabWidget)
        self.tabWidget.insertTab(index, widget, title)
        self.tabWidget.setCurrentWidget(widget)

        # Close floating window and remove from dict
        floating.close()
        self._floating_tabs.pop(title)
