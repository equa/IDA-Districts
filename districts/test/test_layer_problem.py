# coding=utf-8
"""An invalid layer of a version is reported with the reason QGIS logged (loadProjectLayers): QGIS adds no invalid layer
to the project, and the plugin failed later with an IndexError on the missing layer 'lines'.

    python -m pytest test/test_layer_problem.py -v
"""
import pytest
from qgis.core import QgsDataSourceUri, QgsMessageLog, QgsProject, QgsVectorLayer

from districts.utility_functions import layer_visualization as lv
from districts.utility_functions.compat import MessageWarning


def unreachable_uri():
    uri = QgsDataSourceUri()
    # nothing listens on port 1: refused at once
    uri.setConnection('127.0.0.1', '1', 'no_database', 'nobody', 'x')
    return uri


def test_messages_of_the_layer_creation_are_kept(qgis_app):
    with lv.LayerMessages() as messages:
        QgsMessageLog.logMessage('no primary key', 'PostGIS', MessageWarning)
    QgsMessageLog.logMessage('later', 'PostGIS', MessageWarning)
    assert messages.texts == ['PostGIS: no primary key']
    uri = unreachable_uri()
    uri.setDataSource('v', 'lines', 'geom')
    layer = QgsVectorLayer(uri.uri(False), 'lines', 'postgres')
    assert not layer.isValid()
    assert 'PostGIS: no primary key' in lv.layerProblem(layer, messages.texts)
    assert lv.layerProblem(layer)


def test_invalid_version_layer_is_reported(qgis_app, monkeypatch):
    monkeypatch.setattr(lv, 'featureLayerGroups', lambda *a: {})
    monkeypatch.setattr(lv, 'featureLayerGroupIds', lambda *a: [])
    before = len(QgsProject.instance().mapLayers())
    with pytest.raises(RuntimeError, match=r'layer v\.energy_plants could not be loaded: .+'):
        lv.loadProjectLayers('v', unreachable_uri(), {'versionName': 'v'}, '', None, 'nobody')
    assert len(QgsProject.instance().mapLayers()) == before
