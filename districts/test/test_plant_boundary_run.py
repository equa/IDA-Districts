# coding=utf-8
"""Spike of change plant-concepts (task 1.1): a plant invoked with the latest simulation run as boundary on every
connection reproduces the network run it was fed from. Runs the sample hc_network for one day (as
test_hc_network.py), invokes plant 1 with the boundary source 'run' forced, simulates it standalone and compares its
mass flows and supply temperatures with the network results.
    python -m pytest test/test_plant_boundary_run.py -v -s
"""
import glob
import os

import numpy as np
import pytest

from districts.utility_functions.feature_boundaries import (
    applyBoundarySources, connectionIdent, featureConnections, hourOfYear, invokedWrapperPath, readModel,
)
from districts.utility_functions.invoke import invokeOneFeature
from districts.utility_functions.network_pumps import prnColumns
from districts.utility_functions.workers import WorkerSimulateFilesAPI

from . import test_hc_network
from .test_hc_network import hc  # noqa: F401  (the class fixture of the sample)

pytestmark = [pytest.mark.e2e, pytest.mark.ida]


def output_file(folder):
    found = [p for p in glob.glob(os.path.join(folder, '**', 'Connection type sequence_1*.prn'), recursive=True)]
    assert found, 'no connection output of the standalone plant under {}'.format(folder)
    return max(found, key=os.path.getmtime)


def network_series(plugin, table, column, fid):
    plugin.cur.execute('SELECT time, "{}" AS v FROM "{}"."{}" WHERE fid = %s ORDER BY time;'.format(  # nosec B608
        column, plugin.config['versionName'], table), (fid,))
    rows = plugin.cur.fetchall()
    return np.array([hourOfYear(r['time']) for r in rows]), np.array([float(r['v']) for r in rows])


def standalone_check(plugin, errors):
    """plant 1 invoked with the latest run on every connection, simulated standalone, against the network run"""
    cur, config = plugin.cur, plugin.config
    fid = '1'
    invokeOneFeature(False, fid, cur, config, 'energy_plant', False)
    conns = featureConnections(cur, config, 'energy_plant', fid)
    wrapper, folder, name = invokedWrapperPath(config, 'energy_plant', fid)
    if os.environ.get('DISTRICTS_TEST_NO_BOUNDARY') == '1':
        # diagnosis: the invoked plant as it is, with its constant boundary
        worker = WorkerSimulateFilesAPI([wrapper], plugin.plugin_dir, config, hidden=True)
        messages: list = []
        worker.signals.error.connect(messages.append)
        worker.run()
        assert not messages, messages
        return
    files = applyBoundarySources(cur, config, 'energy_plant', fid, force_run=True, plugin_dir=plugin.plugin_dir)
    assert set(files) == {connectionIdent(c) for c in conns}
    assert 'SOURCE-CONSTANT' not in readModel(wrapper)[0]

    worker = WorkerSimulateFilesAPI([wrapper], plugin.plugin_dir, config, hidden=True)
    messages = []
    worker.signals.error.connect(messages.append)
    worker.run()
    errors.check()
    assert not messages, messages

    path = output_file(os.path.join(folder, name))
    with open(path) as handle:
        columns = prnColumns(handle.readline())
    data = np.loadtxt(path, skiprows=1, ndmin=2)
    hours = data[:, 0]
    peak = max(np.max(np.abs(data[:, columns['mdot_{}'.format(c['conn_seq'])]])) for c in conns)
    checked = 0
    for conn in conns:
        ident, seq = connectionIdent(conn), conn['conn_seq']
        # at the standalone output's times: it saves more sparsely than the network run that fed it
        t_net, m_net = network_series(plugin, 'energy_plant_s_mdot$' + ident, '$mdot', fid)
        m_alone = data[:, columns['mdot_{}'.format(seq)]]
        assert np.max(np.abs(m_alone - np.interp(hours, t_net, m_net))) < 0.02 * max(1e-3, np.max(np.abs(m_net))), ident
        # the supply temperature is the plant's answer, not the boundary; without flow it is not the plant's either
        if conn['type'] == 1 and np.max(np.abs(m_net)) > 0.01 * peak:
            t_net, temp_net = network_series(plugin, 'energy_plant_s_temp$' + ident, '$temp', fid)
            temp_alone = data[:, columns['temp_{}'.format(seq)]]
            assert np.mean(np.abs(temp_alone - np.interp(hours, t_net, temp_net))) < 0.5, ident
            checked += 1
    assert checked, 'no supply with flow to compare'


@pytest.mark.incremental
class TestPlantBoundaryRun(test_hc_network.TestHcNetwork):
    def test_standalone_plant_reproduces_the_run(self, hc, errors):
        standalone_check(hc.plugin, errors)

    def test_concept_estimate_reproduces_the_run(self, hc):
        concept_check(hc.plugin)


@pytest.mark.skipif(not os.environ.get('DISTRICTS_TEST_KEPT_PROJECT'), reason='DISTRICTS_TEST_KEPT_PROJECT names a kept hc_network project')
def test_standalone_plant_of_a_kept_project(districts_plugin, errors):
    """the same check on a project kept by an earlier run (--keep-projects): no new network simulation"""
    plugin = districts_plugin
    plugin.config['projectName'] = os.environ['DISTRICTS_TEST_KEPT_PROJECT']
    plugin.config['versionName'] = 'base1'
    plugin.loadProject()
    plugin.config['versionName'] = 'base1'
    standalone_check(plugin, errors)


def concept_check(plugin):
    """the estimate's path for a concept that keeps plant 1 on its own template: invoked into its work folder, fed
    from the base run, simulated, collected; it reproduces the base run, so no deviation is flagged"""
    from districts.utility_functions.plant_concepts import collectConcept, conceptFeature, newConcept, plantTemplates, prepareRun
    cur, config = plugin.cur, plugin.config
    concept = newConcept('same plant')
    concept['features'] = [conceptFeature(1, plantTemplates(cur, config['versionName'])[1])]
    prepared = prepareRun(cur, config, plugin.plugin_dir, 1, concept)
    assert len(prepared) == 1 and os.path.exists(prepared[0][1])
    worker = WorkerSimulateFilesAPI([prepared[0][1]], plugin.plugin_dir, config, hidden=True)
    messages: list = []
    worker.signals.error.connect(messages.append)
    worker.run()
    assert not messages, messages
    evaluation, check = collectConcept(cur, config, 1, concept, [(None, None)])
    assert not check['missing'] and not check['flag'], check
    assert evaluation['plants'][1]['template'].startswith('{}_'.format(concept['features'][0]['template']))


@pytest.mark.skipif(not os.environ.get('DISTRICTS_TEST_KEPT_PROJECT'), reason='DISTRICTS_TEST_KEPT_PROJECT names a kept hc_network project')
def test_concept_estimate_of_a_kept_project(districts_plugin):
    plugin = districts_plugin
    plugin.config['projectName'] = os.environ['DISTRICTS_TEST_KEPT_PROJECT']
    plugin.config['versionName'] = 'base1'
    plugin.loadProject()
    plugin.config['versionName'] = 'base1'
    concept_check(plugin)


@pytest.mark.skipif(not os.environ.get('DISTRICTS_TEST_BOUNDARY_VARIANT'), reason='diagnosis of the boundary mechanism on a kept project')
def test_boundary_variant_of_a_kept_project(districts_plugin, errors):
    """diagnosis (DISTRICTS_TEST_KEPT_PROJECT, DISTRICTS_TEST_BOUNDARY_VARIANT): A the run's period only, B plus the
    source files in the sf-macro without bindings, C everything, D everything with a header in the .prn; IDA is
    stopped after 90 s if it hangs; the test reports whether the model produced outputs"""
    import threading
    from districts.utility_functions import feature_boundaries as fb
    variant = os.environ['DISTRICTS_TEST_BOUNDARY_VARIANT']
    plugin = districts_plugin
    plugin.config['projectName'] = os.environ['DISTRICTS_TEST_KEPT_PROJECT']
    plugin.config['versionName'] = 'base1'
    plugin.loadProject()
    plugin.config['versionName'] = 'base1'
    cur, config = plugin.cur, plugin.config
    fid = '1'
    invokeOneFeature(False, fid, cur, config, 'energy_plant', False)
    wrapper, folder, name = invokedWrapperPath(config, 'energy_plant', fid)
    if variant == 'A':
        text, crlf = fb.readModel(wrapper)
        fb.writeModel(wrapper, fb.withSimulationPeriod(text, fb.runPeriod(config, plugin.plugin_dir)), crlf)
    elif variant == 'B':
        files = fb.applyBoundarySources(cur, config, 'energy_plant', fid, force_run=True, plugin_dir=plugin.plugin_dir)
        invokeOneFeature(False, fid, cur, config, 'energy_plant', False)  # the wrapper again with its constants
        text, crlf = fb.readModel(wrapper)
        fb.writeModel(wrapper, fb.withSimulationPeriod(text, fb.runPeriod(config, plugin.plugin_dir)), crlf)
        sf = os.path.join(folder, name, 'sf-macro')
        (idm, idm_crlf), (idc, idc_crlf) = fb.readModel(sf + '.idm'), fb.readModel(sf + '.idc')
        idm, idc = fb.sfMacroWithSources(idm, idc, {k: (p, 'M') for k, p in files.items()})
        fb.writeModel(sf + '.idm', idm, idm_crlf)
        fb.writeModel(sf + '.idc', idc, idc_crlf)
    else:
        files = fb.applyBoundarySources(cur, config, 'energy_plant', fid, force_run=True, plugin_dir=plugin.plugin_dir)
        if variant == 'D':
            for prn in files.values():
                with open(prn) as handle:
                    body = handle.read()
                with open(prn, 'w', newline='\n') as handle:
                    handle.write('#      time         flow         temp\n' + body)
    for old in glob.glob(os.path.join(folder, name, '**', 'Connection type sequence_*.prn'), recursive=True):
        os.remove(old)
    worker = WorkerSimulateFilesAPI([wrapper], plugin.plugin_dir, config, hidden=True)
    stopped = []

    def watchdog():
        for _ in range(90):
            if getattr(worker, 'done', False):
                return
            threading.Event().wait(1)
        util = getattr(worker, 'util', None)
        if util is not None:
            os.system('taskkill /F /PID {} >NUL 2>&1'.format(util.pid))  # nosec B605 - the pid of this run's IDA
            stopped.append(util.pid)
    thread = threading.Thread(target=watchdog, daemon=True)
    thread.start()
    worker.run()
    worker.done = True
    produced = glob.glob(os.path.join(folder, name, '**', 'Connection type sequence_*.prn'), recursive=True)
    print('variant {}: outputs {}, stopped {}'.format(variant, bool(produced), stopped))
    assert produced and not stopped, 'variant {}: no outputs (IDA stopped: {})'.format(variant, stopped)
