# coding=utf-8
"""'Save project as' (button next to + and - of the project handling): copy of the active project's database and
project folder under a new name, loaded with the same version.

    python -m pytest test/test_project_save_as.py -v -s   (--keep-projects)
"""
import os
from types import SimpleNamespace

import pytest

from districts.ida_ph import addBaseVersion, saveProjectAs
from districts.ida_ph_dialog import IDA_Districts_NameDialog, ProjectSaveAsDialog
from districts.utility_functions.translations import tr

from .conftest import wait, wait_for_process
from .test_workflow import DB_DEFAULTS, create_project, delete_project, project_name_for

pytestmark = [pytest.mark.e2e]


@pytest.fixture(scope='class')
def copy(request, districts_plugin, errors):
    state = SimpleNamespace(plugin=districts_plugin, source=project_name_for('saveas'))
    state.target = state.source + '_copy'
    yield state
    if not request.config.getoption('--keep-projects'):
        delete_project(districts_plugin, errors, state.target)
        delete_project(districts_plugin, errors, state.source)


def table_count(plugin):
    plugin.cur.execute("SELECT count(*) AS n FROM information_schema.tables WHERE table_schema IN ('public', %s);",
                       (plugin.config['versionName'],))
    return plugin.cur.fetchone()['n']


@pytest.mark.incremental
class TestProjectSaveAs:
    def test_create_project(self, copy, errors):
        plugin = copy.plugin
        create_project(plugin, errors, copy.source, DB_DEFAULTS)
        plugin.dlg_addBase = IDA_Districts_NameDialog(tr('@default', 'add_base_version'), tr('@default', 'add_base_version'), '', '')
        plugin.dlg_addBase.input.setText('base1')
        addBaseVersion(plugin.dlg_addBase, plugin)
        wait(500)
        errors.check()
        assert plugin.config['versionName'] == 'base1'
        copy.tables = table_count(plugin)
        copy.pipes = self.pipes(plugin)
        with open(os.path.join(plugin.config['pathProjects'], copy.source, 'save_as_marker.txt'), 'w') as f:
            f.write('marker')

    @staticmethod
    def pipes(plugin):
        plugin.cur.execute("SELECT count(*) AS n FROM public.pipes;")
        return plugin.cur.fetchone()['n']

    def test_existing_name_refused(self, copy, errors):
        plugin = copy.plugin
        dlg = ProjectSaveAsDialog(copy.source)
        dlg.project_name.setText(copy.source)
        saveProjectAs(dlg, plugin)
        assert not dlg.process_running and plugin.config['projectName'] == copy.source
        errors.clear()

    def test_save_as(self, copy, errors):
        plugin = copy.plugin
        dlg = ProjectSaveAsDialog(copy.source)
        assert dlg.project_name.text() == copy.source + '_copy'
        dlg.show()
        saveProjectAs(dlg, plugin)
        assert not dlg.btn_ok.isEnabled()  # no second copy while the first is running
        wait_for_process(dlg, timeout=120)
        errors.check()
        assert not dlg.isVisible()
        assert plugin.config['projectName'] == copy.target
        assert plugin.config['versionName'] == 'base1'
        assert plugin.conn.info.dbname == copy.target
        assert copy.target in plugin.dlg.projectNames
        assert plugin.dlg.selectProject.currentText() == copy.target
        assert table_count(plugin) == copy.tables
        assert self.pipes(plugin) == copy.pipes
        assert os.path.isfile(os.path.join(plugin.config['pathProjects'], copy.target, 'save_as_marker.txt'))
        # the source is unchanged and still listed
        assert copy.source in plugin.dlg.projectNames
        assert os.path.isfile(os.path.join(plugin.config['pathProjects'], copy.source, 'save_as_marker.txt'))
