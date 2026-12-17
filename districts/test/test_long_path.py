"""Project export and import with template folders whose path exceeds 260 characters (WinError 206 at import)."""
import os
import shutil
import zipfile

import pytest

from districts.utility_functions.files import replace_in_folder
from districts.utility_functions.utility import (
    copy_tree_filter_extensions_and_folders, extract_zip_long_path, long_path, rmtree_long_path,
)

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows path limit')

NESTED = '\\'.join(['8_pufferspeicher und heizkessel Version 1.0'] * 7)
MEMBER = 'energy_plant_templates/' + NESTED.replace('\\', '/') + '/model.idm'


def test_long_path_prefix():
    assert long_path('C:\\a\\b\\') == '\\\\?\\C:\\a\\b'
    assert long_path('C:/a/./b') == '\\\\?\\C:\\a\\b'
    assert long_path('\\\\server\\share\\a') == '\\\\?\\UNC\\server\\share\\a'
    assert long_path('\\\\?\\C:\\a') == '\\\\?\\C:\\a'


def test_export_import_round_trip(tmp_path):
    archive = str(tmp_path / 'project.zip')
    with zipfile.ZipFile(archive, 'w') as zip_ref:
        zip_ref.writestr(MEMBER, '$plugins_path$')
        zip_ref.writestr('configProject.txt', '{}')
    extracted = str(tmp_path / 'extracted') + '\\'
    deep = extracted + 'energy_plant_templates\\' + NESTED
    assert len(deep) > 300

    extract_zip_long_path(archive, extracted)
    assert os.path.isfile(long_path(deep + '\\model.idm'))

    copied = str(tmp_path / 'copied')
    copy_tree_filter_extensions_and_folders(extracted, copied)
    target = long_path(copied + '\\energy_plant_templates\\' + NESTED + '\\model.idm')
    assert os.path.isfile(target)
    assert os.path.isfile(copied + '\\configProject.txt')

    replace_in_folder(copied, '$plugins_path$', 'C:\\plugins', file_extensions=['.idm'])
    with open(target, encoding='utf-8') as f:
        assert f.read() == 'C:\\plugins'

    # the export's archive of the temp folder
    shutil.make_archive(str(tmp_path / 'exported'), 'zip', long_path(copied + '\\'))
    with zipfile.ZipFile(str(tmp_path / 'exported.zip')) as zip_ref:
        assert {MEMBER, 'configProject.txt'} <= set(zip_ref.namelist())

    rmtree_long_path(extracted)
    assert not os.path.exists(long_path(extracted))
