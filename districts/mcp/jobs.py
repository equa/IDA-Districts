# coding=utf-8
"""Jobs the AI starts (OpenSpec change ai-modelling-jobs J3-J5): each runs through the dialog its button opens, set
by the tool's few options, started with the dialog's own start function and followed by a timer in the main thread.
"Run on a copy" first creates the child version <version>_ai<k> and loads it, as the cost optimization does."""
import time
import traceback

from qgis.core import QgsApplication, QgsMessageLog
from qgis.PyQt.QtCore import QObject, QThreadPool, QTimer

from ..utility_functions.compat import MessageCritical
from ..utility_functions.translations import tr_msg

POLL_MS = 500
# a dialog that refused to start (a message in its bar) never sets process_running: give it this long
START_GRACE_S = 3.0
MAX_MESSAGES = 200
STATES = ('copying', 'running', 'saving', 'finished', 'failed', 'stopped')
JOBS: dict = {}
CURRENT: list = []


def levelOf(level):
    """a message level as a number: a plain int on QGIS 3, an enum on QGIS 4"""
    return int(getattr(level, 'value', level))


def currentJob():
    """the job that is not yet over, None without one"""
    job = CURRENT[0] if CURRENT else None
    return job if job is not None and job.state in ('copying', 'running', 'saving') else None


def checkedItems(combo):
    """item texts checked in a CheckableComboBox (item 0 is "check all")"""
    return [combo.itemText(i) for i in range(1, combo.count()) if combo.itemChecked(i)]


def setChecked(combo, names, what):
    """checks exactly the items named; an unknown name is an error the AI can act on"""
    from .tools import ToolError
    texts = [combo.itemText(i) for i in range(1, combo.count())]
    unknown = [str(n) for n in names if str(n) not in texts]
    if unknown:
        raise ToolError('unknown {}: {} (available: {})'.format(what, ', '.join(unknown), ', '.join(texts) or 'none'))
    for i, text in enumerate(texts, 1):
        combo.setItemChecked(i, text in [str(n) for n in names])


def freeCopyName(cur, version):
    cur.execute("SELECT name FROM public.versionhandling WHERE name LIKE %s;", (version + '\\_ai%',))
    taken = {r['name'] for r in cur.fetchall()}
    k = 1
    while '{}_ai{}'.format(version, k) in taken:
        k += 1
    return '{}_ai{}'.format(version, k)


# ---------------- the job kinds ----------------
class JobKind:
    """one job: how its dialog opens, takes the tool's options, starts, ends and saves"""
    name = ''
    saves = False

    def title(self):
        raise NotImplementedError

    def open(self, plugin):
        """opens the dialog as its button does and returns it"""
        raise NotImplementedError

    def configure(self, dlg, args):
        pass

    def overwrites(self, plugin, dlg):
        """what the job replaces in the version, for the question"""
        raise NotImplementedError

    def start(self, plugin, dlg):
        raise NotImplementedError

    def done(self, dlg):
        return not getattr(dlg, 'process_running', False) and QThreadPool.globalInstance().activeThreadCount() == 0

    def succeeded(self, dlg):
        """None: no verdict of the dialog, the messages decide"""
        return None

    def save(self, plugin, dlg):
        pass

    def result(self, plugin, dlg):
        return {}


def lineCount(plugin, where=''):
    cur = plugin.cur
    cur.execute('SELECT count(*) AS n FROM "{}".lines {};'.format(plugin.config['versionName'], where))  # nosec B608
    return cur.fetchone()['n']


def resultTableCount(plugin):
    plugin.cur.execute("""SELECT count(*) AS n FROM information_schema.tables WHERE table_schema = %s
        AND (table_name LIKE 'line\\_s\\_%%' OR table_name LIKE 'customer\\_s\\_%%');""", (plugin.config['versionName'],))
    return plugin.cur.fetchone()['n']


class PipeLaying(JobKind):
    name, saves = 'run_pipe_laying', True

    def title(self):
        return tr_msg('Pipe laying')

    def open(self, plugin):
        plugin.pipeLayingAlgorithm()
        return plugin.dlg_pipeLayingAlgorithm

    def configure(self, dlg, args):
        from .tools import ToolError
        for key, check in (('heating', dlg.check_heating_network), ('cooling', dlg.check_cooling_network)):
            if args.get(key) is not None:
                check.setChecked(bool(args[key]))
        if args.get('network') is not None:
            if dlg.combo_network.findText(str(args['network'])) < 0:
                raise ToolError('unknown network {}'.format(args['network']))
            dlg.combo_network.setCurrentText(str(args['network']))
        for key, combo in (('heating_customer_template', dlg.heating_template_customer),
                           ('cooling_customer_template', dlg.cooling_template_customer)):
            if args.get(key):
                index = combo.findText(str(args[key]))
                if index < 0:
                    raise ToolError('unknown template {} ({})'.format(args[key], key))
                combo.setCurrentIndex(index)
        if not (dlg.check_heating_network.isChecked() or dlg.check_cooling_network.isChecked()):
            raise ToolError('neither a heating nor a cooling network is to be laid')

    def overwrites(self, plugin, dlg):
        return tr_msg('It replaces the lines, junctions, connections and energy plants of the version ({} lines now).').format(lineCount(plugin))

    def start(self, plugin, dlg):
        dlg.execute()

    def succeeded(self, dlg):
        return dlg.run_result == 'finished'

    def save(self, plugin, dlg):
        dlg.saveResults()

    def result(self, plugin, dlg):
        return {'lines': lineCount(plugin)}


class Topology(JobKind):
    name, saves = 'run_topology', True
    SWITCHES = ('delete_network_ends', 'connect_customers', 'connect_plants', 'delete_unconnected_customers', 'delete_unconnected_lines')

    def title(self):
        return tr_msg('Network topology')

    def open(self, plugin):
        plugin.generateNetworkTopology()
        return plugin.window_topology

    def configure(self, dlg, args):
        from .tools import ToolError
        checks = dict(zip(self.SWITCHES, (dlg.check_del_network_ends, dlg.check_connectCustomers, dlg.check_connectPlants,
                                          dlg.check_deleteUnconnectedCustomers, dlg.check_deleteUnconnectedLines)))
        for key, check in checks.items():
            if args.get(key) is not None:
                check.setChecked(bool(args[key]))
        if args.get('networks'):
            setChecked(dlg.combo_network_models, args['networks'], 'network')
        if not checkedItems(dlg.combo_network_models):
            raise ToolError('no network checked; pass networks')

    def overwrites(self, plugin, dlg):
        return tr_msg('It replaces the lines and junctions of networks {} ({} lines now).').format(
            ', '.join(checkedItems(dlg.combo_network_models)), lineCount(plugin))

    def start(self, plugin, dlg):
        dlg.execute()

    def succeeded(self, dlg):
        return dlg.run_result == 'finished'

    def save(self, plugin, dlg):
        dlg.saveResults()

    def result(self, plugin, dlg):
        cur = plugin.cur
        cur.execute('SELECT count(*) AS n FROM "{}".junctions;'.format(plugin.config['versionName']))  # nosec B608
        return {'lines': lineCount(plugin), 'junctions': cur.fetchone()['n']}


class PipeSizing(JobKind):
    name, saves = 'run_pipe_sizing', True

    def title(self):
        return tr_msg('Pipe sizing')

    def open(self, plugin):
        plugin.pipeSizing()
        return plugin.dlg_pipeSizing

    def configure(self, dlg, args):
        from .tools import ToolError
        if args.get('circuits'):
            state = dlg.sizingState()
            circuits = [{'supply': c.get('supply'), 'supply_temperature': c.get('supply_temperature'), 'return': c.get('return'),
                         'return_temperature': c.get('return_temperature'), 'load_column': c.get('load_column')} for c in args['circuits']]
            # pipes of a sequence not remembered: all of them, as "check all" in the dialog
            pipes = {s: state['pipes'].get(s, list(dlg.pipes_list)) for c in circuits for s in (c['supply'], c['return'])}
            dlg.applySizingState({'network': args.get('network') or state['network'], 'circuits': circuits, 'pipes': pipes})
        state = dlg.sizingState()
        if not state['circuits']:
            raise ToolError('the pipe sizing has no circuits: pass circuits, or set them once in the pipe sizing dialog')
        for k, c in enumerate(state['circuits'], 1):
            if not c['supply'] or not c['return'] or not c['load_column']:
                raise ToolError('circuit {}: supply, return or load column not found in this version: {}'.format(k, c))

    def overwrites(self, plugin, dlg):
        circuits = '; '.join('{} {} °C → {} {} °C, {}'.format(c['supply'], c['supply_temperature'], c['return'], c['return_temperature'],
                                                             c['load_column']) for c in dlg.sizingState()['circuits'])
        return tr_msg('It replaces the pipes of {} lines that have one now. Circuits: {}.').format(
            lineCount(plugin, 'WHERE pipe_bundle_type_id IS NOT NULL'), circuits)

    def start(self, plugin, dlg):
        # like the user: startPipeSizing through runWithButtonDisabled
        dlg.btn_start.pressed.emit()

    def done(self, dlg):
        return super().done(dlg) and dlg.btn_start.isEnabled()

    def save(self, plugin, dlg):
        from ..pipe_sizing import savePipeSizingResults
        savePipeSizingResults(plugin.config, plugin.conn, dlg)

    def result(self, plugin, dlg):
        cur = plugin.cur
        cur.execute('SELECT count(*) AS n, count(pipe_bundle_type_id) AS sized FROM "{}".lines;'.format(plugin.config['versionName']))  # nosec B608
        row = cur.fetchone()
        return {'lines': row['n'], 'lines_with_pipe': row['sized']}


class BuildModel(JobKind):
    name = 'build_model'

    def title(self):
        return tr_msg('Build network model')

    def open(self, plugin):
        plugin.showBuildModel()
        return plugin.dlg_buildModel

    def configure(self, dlg, args):
        from .tools import ToolError
        if args.get('networks'):
            setChecked(dlg.combo_network_models, args['networks'], 'network')
        if args.get('submodels'):
            setChecked(dlg.combo_submodels, args['submodels'], 'submodel')
        if not checkedItems(dlg.combo_network_models) or not checkedItems(dlg.combo_submodels):
            raise ToolError('no network or no submodel checked; pass networks and submodels')

    def overwrites(self, plugin, dlg):
        return tr_msg('It replaces the network model files of networks {}, submodels {}.').format(
            ', '.join(checkedItems(dlg.combo_network_models)), ', '.join(checkedItems(dlg.combo_submodels)))

    def start(self, plugin, dlg):
        from ..ida_mosim import buildModel
        buildModel(dlg, plugin)

    def result(self, plugin, dlg):
        return {'networks': checkedItems(dlg.combo_network_models), 'submodels': checkedItems(dlg.combo_submodels)}


class RunSimulation(JobKind):
    name = 'run_simulation'

    def title(self):
        return tr_msg('Simulation')

    def open(self, plugin):
        plugin.showRunModel()
        return plugin.dlg_runModel

    def configure(self, dlg, args):
        from .tools import ToolError
        if args.get('submodels'):
            setChecked(dlg.combo_submodels, args['submodels'], 'submodel')
        if not checkedItems(dlg.combo_submodels):
            raise ToolError('no built submodel checked; build the network model first or pass submodels')

    def overwrites(self, plugin, dlg):
        return tr_msg('It replaces the simulation results (files) of submodels {}; IDA Districts runs for a while.').format(
            ', '.join(checkedItems(dlg.combo_submodels)))

    def start(self, plugin, dlg):
        from ..ida_mosim import runModel
        runModel(dlg, plugin.plugin_dir, plugin.config)

    def succeeded(self, dlg):
        # a failed IDA simulation is shown only in the dialog's status bar
        return dlg.status_bar.currentMessage() == tr_msg('Simulation finished')

    def result(self, plugin, dlg):
        return {'submodels': checkedItems(dlg.combo_submodels), 'status': dlg.status_bar.currentMessage()}


class LoadResults(JobKind):
    name = 'load_results'

    def title(self):
        return tr_msg('Load results')

    def open(self, plugin):
        plugin.showLoadResults()
        return plugin.dlg_loadResults

    def configure(self, dlg, args):
        from .tools import ToolError
        if args.get('submodels'):
            setChecked(dlg.combo_submodels, args['submodels'], 'submodel')
        if not checkedItems(dlg.combo_submodels):
            raise ToolError('no simulated submodel checked; pass submodels')

    def overwrites(self, plugin, dlg):
        return tr_msg('It replaces the result tables of the version ({} now) with those of submodels {}.').format(
            resultTableCount(plugin), ', '.join(checkedItems(dlg.combo_submodels)))

    def start(self, plugin, dlg):
        from ..ida_rv import loadResults
        loadResults(dlg, plugin)

    def result(self, plugin, dlg):
        return {'submodels': checkedItems(dlg.combo_submodels), 'result_tables': resultTableCount(plugin)}


KINDS = {k.name: k for k in (PipeLaying(), Topology(), PipeSizing(), BuildModel(), RunSimulation(), LoadResults())}


# ---------------- running a job ----------------
class Job(QObject):
    """one job of the AI, followed by job_status; lives in JOBS until QGIS closes"""

    def __init__(self, plugin, kind, args, copy, dlg=None):
        """dlg: the dialog the tool opened and set up before asking (used when the job runs in this version)"""
        super().__init__()
        self.plugin, self.kind, self.args = plugin, kind, dict(args)
        self.id = 'job{}'.format(len(JOBS) + 1)
        self.version = plugin.config['versionName']
        self.base_version = self.version
        self.copy = copy
        self.state = 'copying' if copy else 'running'
        self.messages: list = []
        self.result: dict = {}
        self.error = None
        self.started = time.time()
        self.ended = None
        self.dlg = dlg
        self.begun = 0.0
        self.seen_running = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        JOBS[self.id] = self
        CURRENT[:] = [self]
        self.listen(True)

    # messages of the plugin while the job runs: the message log and the message bar
    def listen(self, on):
        log = QgsApplication.messageLog()
        signals: list = [(getattr(log, 'messageReceivedWithFormat', log.messageReceived), self.onLog)]
        added = getattr(self.messageBar(), 'widgetAdded', None)
        if added is not None:
            signals.append((added, self.onBar))
        for signal, slot in signals:
            try:
                signal.connect(slot) if on else signal.disconnect(slot)
            except (TypeError, RuntimeError, AttributeError):
                pass

    @staticmethod
    def messageBar():
        from qgis.utils import iface
        return iface.messageBar() if iface else None

    def note(self, text):
        if len(self.messages) < MAX_MESSAGES:
            self.messages.append(text)

    def onLog(self, message, tag='', level=0, *rest):
        if tag in ('Districts', 'Districts AI') and levelOf(level) >= 1:
            self.note('{}: {}'.format(tag, message))

    def onBar(self, item):
        try:
            self.note(' '.join(t for t in (item.title(), item.text()) if t))
            if levelOf(item.level()) >= levelOf(MessageCritical):
                self.error = self.error or item.text() or item.title()
        except Exception:
            pass

    # the steps
    def begin(self):
        if self.copy:
            self.makeCopy()
        else:
            self.run()

    def makeCopy(self):
        from ..representative_periods import startTask
        from ..utility_functions.hydraulic_balancing import createChildVersion
        config, plugin_dir = dict(self.plugin.config), self.plugin.plugin_dir
        name = freeCopyName(self.plugin.cur, self.version)
        self.version = name
        self.note(tr_msg('Creating the child version {} of {} ...').format(name, self.base_version))
        description = 'AI job {} on a copy of version {}'.format(self.kind.title(), self.base_version)
        startTask(self, config, lambda cur: createChildVersion(cur, config, plugin_dir, name, description), self.onCopied, self.onCopyFailed)

    def onCopyFailed(self, message):
        self.end('failed', 'the copy {} could not be created: {}'.format(self.version, message))

    def onCopied(self, _):
        from ..ida_ph import get_item_by_text, getVersionData, highlight_item, importData, loadVersionLayers
        from ..utility_functions.utility import write_plugin_settings
        from ..utility_functions.workers import WorkerLoadVersion
        main = self.plugin
        try:
            main.config['versionName'] = self.version
            importData(main.model, getVersionData(main.cur))
            main.dlg.treeViewVersions.expandAll()
            item = get_item_by_text(self.version, main)
            if item:
                highlight_item(item, main.model.invisibleRootItem())
            write_plugin_settings(main.config)
            loadVersionLayers(main.config, main.cur, main.plugin_dir)
            self.worker_version = WorkerLoadVersion(config=main.config, cur=main.cur, dlg=main.dlg)
            self.worker_version.signals.error.connect(self.note)
            self.worker_version.signals.finished.connect(self.onLoaded)
            QThreadPool.globalInstance().start(self.worker_version)
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            self.end('failed', 'the copy {} could not be loaded: {}'.format(self.version, e))

    def onLoaded(self, message=None):
        from ..ida_ph import finishedLoadVersion
        try:
            finishedLoadVersion(self.plugin)
        except Exception as e:
            self.end('failed', 'the copy {} could not be loaded: {}'.format(self.version, e))
            return
        self.state = 'running'
        self.run()

    def run(self):
        try:
            if self.dlg is None:
                self.dlg = openConfigured(self.plugin, self.kind, self.args)
            self.error = None
            self.begun = time.time()
            self.kind.start(self.plugin, self.dlg)
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            self.end('failed', str(e))
            return
        self.timer.start(POLL_MS)

    def poll(self):
        if self.state not in ('running',):
            return
        if getattr(self.dlg, 'process_running', False):
            self.seen_running = True
        if not self.kind.done(self.dlg):
            return
        if not self.seen_running and time.time() - self.begun < START_GRACE_S:
            return
        self.timer.stop()
        verdict = self.kind.succeeded(self.dlg)
        if verdict is False or (verdict is None and self.error):
            self.end('failed', self.error or tr_msg('{} did not finish; see its dialog').format(self.kind.title()))
            return
        try:
            if self.kind.saves:
                self.state = 'saving'
                self.kind.save(self.plugin, self.dlg)
            self.result = self.kind.result(self.plugin, self.dlg)
        except Exception as e:
            QgsMessageLog.logMessage(traceback.format_exc(), 'Districts AI', MessageCritical)
            self.end('failed', str(e))
            return
        self.end('finished')

    def stop(self):
        """the user's Stop in the AI tab: the dialog's own stop where it has one"""
        if self.state not in ('copying', 'running'):
            return
        dlg = self.dlg
        for name in ('btn_stop', 'btn_cancelRun', 'btn_kill'):
            button = getattr(dlg, name, None) if dlg is not None else None
            if button is not None and button.isEnabled():
                button.pressed.emit()
                button.clicked.emit()
                break
        worker = getattr(dlg, 'worker', None) if dlg is not None else None
        if worker is not None and hasattr(worker, 'kill'):
            worker.kill()
        self.timer.stop()
        self.end('stopped', tr_msg('stopped by the user'))

    def end(self, state, error=None):
        self.state = state
        if error:
            self.error = error
            self.note(error)
        self.ended = time.time()
        self.timer.stop()
        self.listen(False)
        for callback in list(LISTENERS):
            try:
                callback(self)
            except Exception:
                pass

    def status(self):
        out = {'job': self.id, 'job_kind': self.kind.name, 'title': self.kind.title(), 'state': self.state, 'version': self.version,
               'seconds': round((self.ended or time.time()) - self.started, 1), 'messages': self.messages[-50:]}
        if self.copy:
            out['copy_of'] = self.base_version
        if self.state == 'finished':
            out['result'] = self.result
        if self.state == 'failed':
            out['error'] = self.error
            if self.kind.name == 'run_simulation':
                out['next'] = 'read the solver output with solver_log before anything else'
        return out


# the AI tab's display of the running job
LISTENERS: list = []


def openConfigured(plugin, kind, args):
    """the job's dialog, opened as its button does and set from the tool's options; a ToolError closes it again"""
    from ..utility_functions.dialog import closeDialog
    dlg = kind.open(plugin)
    if dlg is None:
        raise RuntimeError('the dialog did not open (no version loaded, no database connection or no IDA Districts)')
    try:
        kind.configure(dlg, args)
    except Exception:
        closeDialog(dlg)
        raise
    return dlg


def startJob(plugin, kind, args, copy, dlg=None):
    job = Job(plugin, kind, args, copy, dlg)
    for callback in list(LISTENERS):
        try:
            callback(job)
        except Exception:
            pass
    job.begin()
    return job
