# coding=utf-8
"""Change result-ui-fixes: measurement import without a version, OSM preview offline, sub-model selection."""
import os
from types import SimpleNamespace

from qgis.PyQt.QtWidgets import QLabel

from .. import districts as districts_module
from .. import ida_rv, osm
from ..utility_functions.translations import tr, tr_msg


def no_worker(*args, **kwargs):
    raise AssertionError('no DB connection without a loaded version')


def fake_iface(monkeypatch, module):
    messages = []
    bar = SimpleNamespace(pushMessage=lambda title, text, **kwargs: messages.append(text))
    monkeypatch.setattr(module, 'iface', SimpleNamespace(messageBar=lambda: bar))
    return messages


def test_measurement_import_needs_a_version(monkeypatch):
    messages = fake_iface(monkeypatch, ida_rv)
    monkeypatch.setattr(ida_rv, 'newWorker', no_worker)
    assert ida_rv.importMeasurementData(None, {'versionName': ''}, '') is False
    assert messages == [tr('@default', 'no_version_loaded')]


def test_tiles_unreachable(monkeypatch):
    # port 9 (discard) is closed on the test machines: the request fails at once
    monkeypatch.setattr(osm, 'OSM_TILE_TEST_URL', 'http://127.0.0.1:9/0/0/0.png')
    assert osm.osmTilesReachable(timeout_ms=1000) is False


def test_preview_offline_shows_placeholder(monkeypatch, errors):
    monkeypatch.setattr(districts_module, 'osmTilesReachable', lambda: False)
    label = QLabel()
    tab = SimpleNamespace(objectName=lambda: 'tab_import')
    plugin = SimpleNamespace(dlg=SimpleNamespace(tabWidget=SimpleNamespace(widget=lambda index: tab),
                                                 labelOsmPreview=label))
    districts_module.Districts.on_tab_changed(plugin, 0)  # type: ignore[arg-type]
    assert label.text() == tr_msg('OSM preview not available offline')
    errors.check()


class RecordingCursor:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append(sql)


def test_customer_connections_are_shortest_way_for_any_mode():
    # the loop-in mode was removed; a stale mode value must still connect the customers
    from ..PipeLayingAlgorithm import WorkerPipeLaying
    for mode in ('shortest-way-connection', 'loop-in-connection'):
        cur = RecordingCursor()
        worker = SimpleNamespace(cur=cur, network=1, customer_connection_mode=mode,
                                 customerConnConstr=lambda m: '')
        WorkerPipeLaying.connectCustomersStreet(worker, 'v1', 'heating')  # type: ignore[arg-type]
        assert len(cur.statements) == 1
        assert 'INSERT INTO temp.streets_help(geom)' in cur.statements[0]
        assert 'ORDER BY st.geom <-> ST_Force2D(c.geom) LIMIT 1' in cur.statements[0]


class FakeWorker:
    started = []

    def __init__(self, fname, config, submodel=None):
        self.fname = fname
        signal = SimpleNamespace(connect=lambda slot: None)
        self.signals = SimpleNamespace(error=signal, progress=signal, finished=signal)

    @classmethod
    def reset(cls):
        cls.started = []


class FakePool:
    def start(self, worker):
        FakeWorker.started.append(worker.fname)


def open_model(monkeypatch, tmp_path, submodels):
    from .. import ida_mosim
    version_dir = tmp_path / 'p' / 'versions' / 'v1'
    version_dir.mkdir(parents=True)
    for submodel in submodels:
        (version_dir / 'network_{}.idm'.format(submodel)).write_text('')
    FakeWorker.reset()
    for module in (districts_module, ida_mosim):
        monkeypatch.setattr(module, 'WorkerOpenModelCmd', FakeWorker)
        monkeypatch.setattr(module, 'QThreadPool', SimpleNamespace(globalInstance=lambda: FakePool()))
    monkeypatch.setattr(districts_module, 'checkIDADistrictsInstallation', lambda config: True)
    monkeypatch.setattr(districts_module, 'getNetworkFileSubmodels', lambda path: list(submodels))
    monkeypatch.setattr(ida_mosim, 'loadRequestedOutputs', lambda plugin_dir, config: {})
    config = {'pathProjects': os.path.join(str(tmp_path), ''), 'projectName': 'p', 'versionName': 'v1'}
    signal_slot = lambda *args: None
    plugin = SimpleNamespace(conn=object(), config=config, plugin_dir='', iface=None,
                             dlg=SimpleNamespace(update_progress=signal_slot, update_finished=signal_slot))
    assert districts_module.Districts.showOpenModel(plugin, mode='network') is True  # type: ignore[arg-type]
    return plugin, version_dir


def test_one_submodel_opens_directly(monkeypatch, tmp_path, errors):
    plugin, version_dir = open_model(monkeypatch, tmp_path, ['1'])
    assert [os.path.normpath(p) for p in FakeWorker.started] == [os.path.normpath(str(version_dir / 'network_1.idm'))]
    assert not hasattr(plugin, 'dlg_openModel')


def test_several_submodels_open_the_checked_ones(monkeypatch, tmp_path, errors):
    plugin, version_dir = open_model(monkeypatch, tmp_path, ['1', '2'])
    dlg = plugin.dlg_openModel
    try:
        combo = dlg.combo_submodels
        assert [combo.itemText(i) for i in range(1, combo.count())] == ['1', '2']
        assert FakeWorker.started == []
        combo.setItemChecked(1, True)
        combo.setItemChecked(2, True)
        dlg.btn_openModel.click()
        assert [os.path.normpath(p).lower() for p in FakeWorker.started] == \
            [os.path.normpath(str(version_dir / 'network_{}.idm'.format(i))).lower() for i in ('1', '2')]
    finally:
        dlg.close()
    errors.check()


def test_no_submodel_checked_is_refused(monkeypatch, tmp_path):
    from .. import ida_mosim
    plugin, _ = open_model(monkeypatch, tmp_path, ['1', '2'])
    messages = fake_iface(monkeypatch, ida_mosim)
    try:
        plugin.dlg_openModel.btn_openModel.click()
    finally:
        plugin.dlg_openModel.close()
    assert messages == [tr_msg('Please select one or more submodels!')]
    assert FakeWorker.started == []


def test_kpi_convention_file(tmp_path):
    from ..utility_functions.files import PLANT_KPI_SIGN, loadKpiConvention, writeKpiConvention
    (tmp_path / 'p' / 'versions' / 'v1').mkdir(parents=True)
    config = {'pathProjects': os.path.join(str(tmp_path), ''), 'projectName': 'p', 'versionName': 'v1'}
    assert loadKpiConvention(config) == 1
    writeKpiConvention(config)
    assert loadKpiConvention(config) == PLANT_KPI_SIGN


def test_plant_kpi_notes():
    from ..utility_functions.files import PLANT_KPI_SIGN
    from ..utility_functions.reports import plantKpiNotes
    customers_only = [{'qsup_heat_c': 10.0}, {'qsup_cold_c': -1.0}]
    with_plants = customers_only + [{'qsup_heat_ep': 12.0}, {'qsup_cold_ep': 0.0}]
    convention = tr_msg('Energy plants: heat fed into the network counts as heating, heat taken out of the network as cooling.')
    assert plantKpiNotes(customers_only, 1) == []
    assert plantKpiNotes(with_plants, PLANT_KPI_SIGN) == [convention]
    old = plantKpiNotes(with_plants, 1)
    assert old[0] == convention and len(old) == 2 and 'old sign convention' in old[1]
