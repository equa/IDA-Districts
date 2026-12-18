# coding=utf-8
"""Tab 'AI assistant' of the main dialog (OpenSpec change ai-chat-panel, D4, D5): the conversation runs in a worker
thread; every tool call is handed to the main thread (QGIS API and layers), and the worker waits for its result."""
import html
import json
import threading
import traceback

from qgis.core import QgsMessageLog
from qgis.PyQt.QtCore import QProcess, QSettings, QThread, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)
from qgis.PyQt.QtCore import Qt

from ..utility_functions.compat import MessageCritical
from ..utility_functions.translations import tr_msg
from . import access
from .conversation import DEFAULT_EFFORT, EFFORTS, NO_KEY_TEXT, Callbacks, Conversation, errorText
from .costs import DEFAULT_LIMIT_USD, DEFAULT_MODEL, MODELS, PRICES_DATE, SessionCosts

SETTINGS_GROUP = 'districts/ai'
MODEL_LABELS = {'claude-opus-5-5': 'Claude Opus 5.5', 'claude-sonnet-5-5': 'Claude Sonnet 5.5', 'claude-haiku-5-5': 'Claude Haiku 5.5'}
TOOL_DATA = {
    'project_state': 'project and version names, feature counts, template names',
    'layers': 'names and fields of the QGIS layers',
    'features': 'attribute values and geometries of the chosen features',
    'render_map': 'an image of the visible map (base map, streets, network)',
    'result_tables': 'names and sizes of the result tables',
    'result_series': 'simulation results of chosen features',
    'run_log': 'errors and the end of the IDA run log',
    'template_components': 'component names and variables of the IDA templates',
    'run_checks': 'findings with feature ids and measured values',
    'workflow_state': 'which workflow steps are done',
    'version_kpis': 'key figures: heat, losses, pump energy, costs, NPV',
    'compare_versions': 'key figures of two versions',
    'compare_version_chain': 'a version against its ancestors: extension, customers, NPV per version',
    'sql_query': 'the rows of any query on the project database',
    'db_schema': 'table and column names of the project database',
}


def noKeyText():
    # the same text as conversation.NO_KEY_TEXT (no Qt there), as a literal so that it is translated
    return tr_msg('No API key found: enter a key from an Anthropic Console account (platform.claude.com) in the Districts Modeler settings, group AI assistant. '
                  'A Claude subscription (Pro, Max, Team) does not include the API: with a subscription, use the MCP connection instead '
                  '(Plugins → Districts Modeler → MCP configuration ...).')


class Worker(QThread):
    """one question; the signals cross to the main thread, the worker waits on an event for tool results and answers"""
    text = pyqtSignal(str)
    toolDone = pyqtSignal(object)
    note = pyqtSignal(str)
    cost = pyqtSignal(object)
    toolRequest = pyqtSignal(str, object)
    askContinue = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, conversation, question, context, tools, key_source):
        super().__init__()
        self.conversation, self.question, self.context, self.tools, self.key_source = conversation, question, context, tools, key_source
        self.stop_requested = False
        self.event = threading.Event()
        self.reply = None

    def wait_for_main(self):
        self.event.wait()
        self.event.clear()
        return self.reply

    def answer(self, reply):
        self.reply = reply
        self.event.set()

    def run(self):
        worker = self

        class Hooks(Callbacks):
            def text(self, delta):
                worker.text.emit(delta)

            def tool(self, entry):
                worker.toolDone.emit(entry)

            def note(self, text):
                worker.note.emit(text)

            def cost(self, costs):
                worker.cost.emit(costs)

            def confirmContinue(self, costs):
                worker.askContinue.emit(costs)
                return bool(worker.wait_for_main())

            def stopped(self):
                return worker.stop_requested

        def run_tool(name, args):
            worker.toolRequest.emit(name, args)
            return worker.wait_for_main()

        try:
            self.conversation.ask(self.question, self.context, self.tools, run_tool, Hooks())
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            self.failed.emit(errorText(e, self.key_source))


class PermissionDialog(QDialog):
    """allowing the assistant in a project per AI provider names what is sent; tools can be switched off"""

    def __init__(self, settings, project, parent=None):
        super().__init__(parent)
        from ..mcp.tools import listTools, toolKind
        self.setWindowTitle(tr_msg('AI assistant in project {}').format(project))
        layout = QVBoxLayout(self)
        text = QLabel(tr_msg('When an AI provider is allowed, everything a tool returns is sent to that provider as part of the '
                             'conversation: only what the tool returns, never the database credentials. The tab AI assistant and Claude '
                             'Desktop / Claude Code send to Anthropic, ChatGPT and Codex to OpenAI; an AI client that gives no known name '
                             'is let in only when every provider is allowed. Allowing it decides for everyone working on this project. '
                             'Check whether your contracts and data protection rules allow it.'))
        text.setWordWrap(True)
        layout.addWidget(text)
        layout.addWidget(QLabel(tr_msg('Allowed AI providers:')))
        self.check_providers = {}
        for key, label in access.PROVIDERS.items():
            check = QCheckBox(label)
            check.setChecked(key in settings['providers'])
            layout.addWidget(check)
            self.check_providers[key] = check
        layout.addWidget(QLabel(tr_msg('Tools and the data they send (uncheck to switch a tool off):')))
        self.list_tools = QListWidget()
        for tool in listTools():
            if tool['name'] in access.ALWAYS_ALLOWED:
                continue
            item = QListWidgetItem('{} – {}'.format(tool['name'], TOOL_DATA.get(tool['name'], '')))
            item.setData(Qt.ItemDataRole.UserRole, tool['name'])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked if tool['name'] in settings['disabled_tools'] else Qt.CheckState.Checked)
            if toolKind(tool['name']) == 'writes' and settings.get('read_only', True):
                # refused anyway while "Read only" is on; its own switch keeps its state for later
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setText(item.text() + ' ' + tr_msg('(read only is on)'))
            if tool['name'] in access.SQL_TOOLS and not settings.get('sql_query'):
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setText(item.text() + ' ' + tr_msg('(free database queries are off)'))
            self.list_tools.addItem(item)
        layout.addWidget(self.list_tools)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def providers(self):
        return [key for key, check in self.check_providers.items() if check.isChecked()]

    def disabledTools(self):
        return [self.list_tools.item(k).data(Qt.ItemDataRole.UserRole) for k in range(self.list_tools.count())
                if self.list_tools.item(k).checkState() != Qt.CheckState.Checked]


class AiAssistantTab(QWidget):
    def __init__(self, plugin, backend_factory=None, parent=None):
        """backend_factory(config) -> backend with step(params, on_text); default: the anthropic SDK (tests pass a fake)"""
        super().__init__(parent)
        self.plugin = plugin
        self.backend_factory = backend_factory
        self.worker = None
        self.process = None
        self.expanded = set()
        self.streaming = ''
        settings = QSettings()
        settings.beginGroup(SETTINGS_GROUP)
        model = settings.value('model', DEFAULT_MODEL)
        effort = settings.value('effort', DEFAULT_EFFORT)
        self.limit = float(settings.value('limit_usd', DEFAULT_LIMIT_USD))
        settings.endGroup()
        self.conversation = Conversation(None, model if model in MODELS else DEFAULT_MODEL, effort if effort in EFFORTS else DEFAULT_EFFORT,
                                         SessionCosts(self.limit))

        layout = QVBoxLayout(self)
        self.check_read_only = QCheckBox(tr_msg('Read only'))
        self.check_read_only.setToolTip(tr_msg('For everyone working on this project: the AI only reads. Unchecked, it may start '
                                               'jobs (pipe laying, topology, sizing, build, simulation, loading results, the '
                                               "solver's debug run); QGIS asks before each one."))
        self.check_read_only.setChecked(True)
        self.check_sql_query = QCheckBox(tr_msg('Free database queries'))
        self.check_sql_query.setToolTip(tr_msg('For everyone working on this project: the AI may run its own read-only queries on '
                                               'the project database (tools sql_query, db_schema). Any table of the project, also '
                                               'names or addresses it holds, can then be sent to the allowed AI provider. The '
                                               'queries cannot change data; each one is written to the message log "Districts".'))
        switches = QHBoxLayout()
        switches.addWidget(self.check_read_only)
        switches.addWidget(self.check_sql_query)
        switches.addStretch()
        layout.addLayout(switches)
        self.label_status = QLabel()
        self.label_status.setWordWrap(True)
        layout.addWidget(self.label_status)
        # the AI's running job (ai-modelling-jobs J5)
        self.job_box = QWidget()
        job_row = QHBoxLayout(self.job_box)
        job_row.setContentsMargins(0, 0, 0, 0)
        self.label_job = QLabel()
        self.label_job.setWordWrap(True)
        self.btn_stop_job = QPushButton(tr_msg('Stop job'))
        job_row.addWidget(self.label_job, 1)
        job_row.addWidget(self.btn_stop_job)
        self.job_box.setVisible(False)
        layout.addWidget(self.job_box)
        row = QHBoxLayout()
        self.combo_model = QComboBox()
        for m in MODELS:
            self.combo_model.addItem(MODEL_LABELS[m], m)
        self.combo_model.setCurrentIndex(MODELS.index(self.conversation.model))
        self.combo_effort = QComboBox()
        for e in EFFORTS:
            self.combo_effort.addItem(e, e)
        self.combo_effort.setCurrentIndex(EFFORTS.index(self.conversation.effort))
        self.btn_permission = QPushButton(tr_msg('Permission ...'))
        for widget in (QLabel(tr_msg('Model')), self.combo_model, QLabel(tr_msg('Effort')), self.combo_effort):
            row.addWidget(widget)
        row.addStretch()
        row.addWidget(self.btn_permission)
        layout.addLayout(row)

        # without the SDK: install
        self.install_box = QWidget()
        install = QVBoxLayout(self.install_box)
        self.label_install = QLabel(tr_msg('The AI assistant needs the Python package anthropic. Install it with:') + '\n' + access.installCommandText())
        self.label_install.setWordWrap(True)
        self.btn_install = QPushButton(tr_msg('Install AI support'))
        self.text_install = QPlainTextEdit()
        self.text_install.setReadOnly(True)
        self.text_install.setVisible(False)
        for widget in (self.label_install, self.btn_install, self.text_install):
            install.addWidget(widget)
        layout.addWidget(self.install_box)

        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        layout.addWidget(self.view, 1)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(tr_msg('Ask about the loaded project, e.g. "Check the loaded version" (Ctrl+Enter sends)'))
        self.input.setMaximumHeight(90)
        layout.addWidget(self.input)
        buttons = QHBoxLayout()
        self.btn_send, self.btn_stop = QPushButton(tr_msg('Send')), QPushButton(tr_msg('Stop'))
        self.btn_new, self.btn_export = QPushButton(tr_msg('New conversation')), QPushButton(tr_msg('Export ...'))
        self.label_cost = QLabel()
        for widget in (self.btn_send, self.btn_stop, self.btn_new, self.btn_export):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(self.label_cost)
        layout.addLayout(buttons)

        self.btn_send.clicked.connect(self.send)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_new.clicked.connect(self.newConversation)
        self.btn_export.clicked.connect(self.export)
        self.btn_install.clicked.connect(self.install)
        self.btn_permission.clicked.connect(self.editPermission)
        self.check_read_only.toggled.connect(self.readOnlyChanged)
        self.check_sql_query.toggled.connect(self.sqlQueryChanged)
        self.btn_stop_job.clicked.connect(self.stopJob)
        from ..mcp import jobs
        jobs.LISTENERS.append(self.jobChanged)
        self.combo_model.currentIndexChanged.connect(self.modelChanged)
        self.combo_effort.currentIndexChanged.connect(self.effortChanged)
        self.view.anchorClicked.connect(self.toggleTool)
        self.input.installEventFilter(self)
        self.refresh()

    def showEvent(self, event):
        # project, version, key or permission may have changed while the tab was hidden
        self.refresh()
        super().showEvent(event)

    # ---------------- state ----------------
    def sdkReady(self):
        return self.backend_factory is not None or access.sdkVersion() is not None

    def projectSettings(self):
        from ..mcp.tools import ToolContext
        if not self.plugin.config.get('projectName'):
            return None
        try:
            return ToolContext(self.plugin).aiSettings()
        except Exception:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            return None

    def refresh(self):
        """status line and enabled buttons"""
        ready = self.sdkReady()
        self.install_box.setVisible(not ready)
        settings = self.projectSettings()
        source, _ = access.keySource(self.plugin.config)
        parts = [tr_msg('SDK {}').format(access.sdkVersion() or ('test' if self.backend_factory else tr_msg('not installed'))),
                 tr_msg('key: {}').format({'settings': tr_msg('QGIS settings'), 'environment': tr_msg('environment'),
                                           'profile': tr_msg('ant login profile')}.get(source, tr_msg('none')))]
        if settings is None:
            parts.append(tr_msg('no project'))
        elif 'anthropic' not in settings['providers']:
            parts.append(tr_msg('AI assistant not allowed in this project'))
        else:
            parts.append(tr_msg('allowed in this project') + (tr_msg(', switched off: {}').format(', '.join(settings['disabled_tools']))
                                                              if settings['disabled_tools'] else ''))
        if settings is not None and settings.get('read_only', True):
            parts.append(tr_msg('read only'))
        if settings is not None and settings.get('sql_query'):
            parts.append(tr_msg('free database queries'))
        self.label_status.setText(' · '.join(parts))
        busy = self.worker is not None
        # the tab sends to Anthropic
        allowed = bool(settings and 'anthropic' in settings['providers'])
        self.check_read_only.blockSignals(True)
        self.check_read_only.setChecked(settings is None or settings.get('read_only', True))
        self.check_read_only.blockSignals(False)
        # a row of ai_settings exists only once a provider was allowed (saveReadOnly)
        self.check_read_only.setEnabled(bool(settings and settings['allowed']) and not busy and self.plugin.cur is not None)
        self.check_sql_query.blockSignals(True)
        self.check_sql_query.setChecked(bool(settings and settings.get('sql_query')))
        self.check_sql_query.blockSignals(False)
        self.check_sql_query.setEnabled(self.check_read_only.isEnabled())
        self.btn_send.setEnabled(ready and allowed and not busy)
        self.btn_stop.setEnabled(busy)
        self.btn_new.setEnabled(not busy)
        self.btn_export.setEnabled(not busy and bool(self.conversation.transcript))
        self.btn_permission.setEnabled(settings is not None and not busy)
        self.combo_model.setEnabled(not busy)
        self.combo_effort.setEnabled(not busy)
        self.showCost()

    def showCost(self):
        costs = self.conversation.costs
        self.label_cost.setText(tr_msg('this answer {:.2f} USD · session {:.2f} of {:.2f} USD (estimated, prices of {})').format(
            costs.answer, costs.total, costs.limit, PRICES_DATE))

    def eventFilter(self, obj, event):
        from qgis.PyQt.QtCore import QEvent
        if obj is self.input and event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.send()
            return True
        return super().eventFilter(obj, event)

    # ---------------- conversation ----------------
    def context(self):
        config = self.plugin.config
        if config.get('versionName'):
            return 'Loaded in the Districts Modeler: project {}, version {}.'.format(config['projectName'], config['versionName'])
        return 'Loaded in the Districts Modeler: project {}, no version loaded.'.format(config.get('projectName') or '(none)')

    def send(self):
        from ..mcp.tools import ToolContext, allowedTools
        question = self.input.toPlainText().strip()
        if not question or self.worker is not None or not self.btn_send.isEnabled():
            return
        source, _ = access.keySource(self.plugin.config)
        if self.backend_factory is None and source is None:
            self.addNote(noKeyText())
            return
        try:
            tools = allowedTools(ToolContext(self.plugin))
            if self.backend_factory is not None:
                backend = self.backend_factory(self.plugin.config)
            else:
                from .conversation import AnthropicBackend
                backend = AnthropicBackend(access.createClient(self.plugin.config))
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            self.addNote(errorText(e, source))
            return
        self.conversation.backend = backend
        self.input.clear()
        self.streaming = ''
        self.worker = Worker(self.conversation, question, self.context(), tools, source)
        self.worker.text.connect(self.onText)
        self.worker.toolDone.connect(lambda entry: self.render())
        self.worker.note.connect(lambda text: self.render())
        self.worker.cost.connect(lambda costs: self.showCost())
        self.worker.toolRequest.connect(self.onToolRequest)
        self.worker.askContinue.connect(self.onAskContinue)
        self.worker.failed.connect(lambda text: self.addNote(noKeyText() if text == NO_KEY_TEXT else text))
        self.worker.finished.connect(self.onFinished)
        self.render()
        self.worker.start()
        self.refresh()

    def onText(self, delta):
        self.streaming += delta
        self.render()

    def onToolRequest(self, name, args):
        """main thread: the tool with the plugin's tool context (rolled-back transaction, project permission)"""
        from ..mcp.tools import ToolContext, ToolError, callTool
        self.streaming = ''
        try:
            reply = (callTool(ToolContext(self.plugin), name, args or {}), False)
        except ToolError as e:
            reply = (str(e), True)
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            reply = ('{}: {}'.format(type(e).__name__, e) if type(e).__name__ != 'WikiError' else str(e), True)
        if self.worker is not None:
            self.worker.answer(reply)

    def onAskContinue(self, costs):
        button = QMessageBox.question(self, tr_msg('AI assistant'), tr_msg(
            'The estimated cost of this session reached {:.2f} USD (limit {:.2f} USD). Continue, which raises the limit by {:.2f} USD?').format(
            costs.total, costs.limit, costs.step), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if self.worker is not None:
            self.worker.answer(button == QMessageBox.StandardButton.Yes)

    def onFinished(self):
        self.worker = None
        self.streaming = ''
        self.render()
        self.refresh()

    def stop(self):
        if self.worker is not None:
            self.worker.stop_requested = True

    def addNote(self, text):
        self.conversation.transcript.append({'role': 'note', 'text': text})
        self.render()

    def newConversation(self):
        if self.worker is not None:
            return
        self.conversation = Conversation(None, self.combo_model.currentData(), self.combo_effort.currentData(), SessionCosts(self.limit))
        self.expanded.clear()
        self.render()
        self.refresh()

    def modelChanged(self):
        model = self.combo_model.currentData()
        if model == self.conversation.model:
            return
        if self.conversation.transcript:
            button = QMessageBox.question(self, tr_msg('AI assistant'), tr_msg(
                'Another model cannot continue this conversation. Start a new conversation with {}?').format(MODEL_LABELS[model]),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if button != QMessageBox.StandardButton.Yes:
                self.combo_model.blockSignals(True)
                self.combo_model.setCurrentIndex(MODELS.index(self.conversation.model))
                self.combo_model.blockSignals(False)
                return
        self.saveChoice('model', model)
        self.newConversation()

    def effortChanged(self):
        self.conversation.effort = self.combo_effort.currentData()
        self.saveChoice('effort', self.conversation.effort)

    def saveChoice(self, key, value):
        settings = QSettings()
        settings.setValue('{}/{}'.format(SETTINGS_GROUP, key), value)

    # ---------------- view ----------------
    def render(self):
        parts = []
        for k, entry in enumerate(self.conversation.transcript):
            role = entry['role']
            if role == 'user':
                parts.append('<p style="background:#eef3fb;padding:4px"><b>{}</b><br>{}</p>'.format(
                    tr_msg('You'), html.escape(entry['text']).replace('\n', '<br>')))
            elif role == 'assistant':
                parts.append('<p>{}</p>'.format(html.escape(entry['text']).replace('\n', '<br>')))
            elif role == 'tool':
                mark = '▾' if k in self.expanded else '▸'
                color = '#b00' if entry.get('is_error') else '#555'
                parts.append('<p style="color:{}"><a href="tool:{}">{} {}</a> {}</p>'.format(
                    color, k, mark, html.escape(entry['name']), html.escape(json.dumps(entry.get('input') or {}, ensure_ascii=False))))
                if k in self.expanded:
                    result = entry.get('result')
                    shown = '[map image]' if isinstance(result, dict) and 'image_png_base64' in result else \
                        json.dumps(result, ensure_ascii=False, indent=1, default=str)
                    parts.append('<pre style="color:#555">{}</pre>'.format(html.escape(shown[:20000])))
            else:
                parts.append('<p style="color:#777"><i>{}</i></p>'.format(html.escape(entry['text'])))
        if self.streaming:
            parts.append('<p>{}</p>'.format(html.escape(self.streaming).replace('\n', '<br>')))
        if self.worker is not None and not self.streaming:
            parts.append('<p style="color:#777"><i>{}</i></p>'.format(tr_msg('working ...')))
        self.view.setHtml(''.join(parts))
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def toggleTool(self, url):
        text = url.toString()
        if text.startswith('tool:'):
            k = int(text[5:])
            self.expanded.symmetric_difference_update({k})
            self.render()

    # ---------------- permission, install, export ----------------
    def editPermission(self):
        settings = self.projectSettings()
        if settings is None or self.plugin.cur is None:
            return
        dlg = PermissionDialog(settings, self.plugin.config['projectName'], self)
        if dlg.exec():
            access.saveAiSettings(self.plugin.cur, dlg.providers(), dlg.disabledTools())
            self.refresh()

    def jobChanged(self, job):
        active = job.state in ('copying', 'running', 'saving')
        self.job_box.setVisible(active)
        if active:
            self.label_job.setText(tr_msg('AI job: {} in version {} ({})').format(job.kind.title(), job.version, job.id))

    def stopJob(self):
        from ..mcp.jobs import currentJob
        job = currentJob()
        if job is not None:
            job.stop()
        self.job_box.setVisible(False)

    def readOnlyChanged(self, checked):
        if self.plugin.cur is not None:
            try:
                access.saveReadOnly(self.plugin.cur, checked)
            except Exception:
                QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
        self.refresh()

    def sqlQueryChanged(self, checked):
        if self.plugin.cur is not None:
            try:
                if not checked or not access.isSuperuser(self.plugin.cur) or self.confirmSuperuser():
                    access.saveSqlQuery(self.plugin.cur, checked)
            except Exception:
                QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
        # shows the saved value: a declined question leaves the box unchecked
        self.refresh()

    def confirmSuperuser(self):
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        answer = QMessageBox.question(self, tr_msg('Free database queries'), tr_msg(
            'Your database login is a superuser. A query of such a login cannot change the project either, but it can read files of '
            'the database server, read password hashes and end other sessions. A login without superuser rights cannot; use one '
            'where possible. Switch on free database queries with this login?'), buttons, QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def install(self):
        self.text_install.setVisible(True)
        self.text_install.setPlainText(access.installCommandText() + '\n')
        self.btn_install.setEnabled(False)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(
            lambda: self.text_install.appendPlainText(bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace').rstrip()))
        self.process.finished.connect(self.installFinished)
        self.process.start(access.pythonExecutable(), access.installArguments())

    def installFinished(self, code, status=None):
        access.refreshImportPath()
        self.btn_install.setEnabled(True)
        if code == 0 and access.sdkVersion():
            self.text_install.appendPlainText(tr_msg('Installed.'))
        elif code == 0:
            self.text_install.appendPlainText(tr_msg('Installed; restart QGIS to use the AI assistant.'))
        else:
            self.text_install.appendPlainText(tr_msg('The installation failed (exit code {}). Run the command above by hand, or use the MCP connection.').format(code))
        self.refresh()

    def export(self):
        from .export import defaultExportPath, exportConversation
        config = self.plugin.config
        default = defaultExportPath(config) if config.get('versionName') else ''
        path, _ = QFileDialog.getSaveFileName(self, tr_msg('Export conversation'), default, 'HTML (*.html)')
        if path:
            exportConversation(path, self.conversation.transcript, self.conversation.model, self.conversation.costs,
                               config.get('projectName'), config.get('versionName'))
