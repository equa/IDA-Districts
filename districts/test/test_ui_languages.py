"""Languages of the user interface: English fallback, translators removed on unload, draft notice, languages.json
against the files in i18n/ (OpenSpec translations-sv-fi-fr-es)."""
import glob
import json
import os
import shutil

from qgis.PyQt.QtCore import QCoreApplication, QSettings

from districts.utility_functions.compat import MessageInfo
from districts.utility_functions.translations import (
    SUPPORT_EMAIL, installTranslators, languageCode, languageFiles, loadLanguages, removeTranslators, showDraftNotice)

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(PLUGIN_DIR, 'i18n')


class FakeMessageBar:
    def __init__(self):
        self.messages = []

    def pushMessage(self, title, text, level=None, duration=None):
        self.messages.append((title, text, level, duration))


def names(files):
    return [os.path.basename(f) for f in files]


def test_language_code():
    assert languageCode('sv_SE') == 'sv'
    assert languageCode('fr_CH') == 'fr'
    assert languageCode('uk_UA') == 'uk'
    assert languageCode('') == 'en'
    assert languageCode(None) == 'en'


def test_language_files():
    assert names(languageFiles(PLUGIN_DIR, 'de_AT')) == ['districts_en.qm', 'districts_de.qm']
    assert names(languageFiles(PLUGIN_DIR, 'en_GB')) == ['districts_en.qm']
    assert names(languageFiles(PLUGIN_DIR, '')) == ['districts_en.qm']
    # a language without translation gets the English
    assert names(languageFiles(PLUGIN_DIR, 'it_IT')) == ['districts_en.qm']
    for code in loadLanguages(PLUGIN_DIR):
        if code != 'en':
            assert names(languageFiles(PLUGIN_DIR, f'{code}_XX')) == ['districts_en.qm', f'districts_{code}.qm']


def test_english_fallback_and_unload():
    key = 'dynamic_pipe_sizing_info'
    # a plugin loaded by an earlier test of the session keeps its own translators: compare with that state
    before = QCoreApplication.translate('@default', key)
    translators = installTranslators(PLUGIN_DIR, 'it_IT')
    try:
        text = QCoreApplication.translate('@default', key)
        assert text != key and 'Hydraulic balancing' in text
    finally:
        removeTranslators(translators)
    assert QCoreApplication.translate('@default', key) == before


def test_reload_keeps_only_the_new_translators():
    before = QCoreApplication.translate('Messages', 'Error')
    first = installTranslators(PLUGIN_DIR, 'de_DE')
    removeTranslators(first)
    second = installTranslators(PLUGIN_DIR, 'de_DE')
    try:
        assert QCoreApplication.translate('Messages', 'Error') == 'Fehler'
    finally:
        removeTranslators(second)
    assert QCoreApplication.translate('Messages', 'Error') == before


def test_languages_json_matches_the_files():
    codes = set(loadLanguages(PLUGIN_DIR))
    ts = {os.path.basename(f)[len('districts_'):-3] for f in glob.glob(os.path.join(I18N, 'districts_*.ts'))}
    qm = {os.path.basename(f)[len('districts_'):-3] for f in glob.glob(os.path.join(I18N, 'districts_*.qm'))}
    assert codes == ts == qm
    for code, language in loadLanguages(PLUGIN_DIR).items():
        assert language['status'] in ('source', 'reviewed', 'draft'), code
        assert language.get('name'), code


def plugin_copy(tmp_path, status):
    """plugin folder with i18n/languages.json (Swedish with the given status) and metadata.txt"""
    os.makedirs(tmp_path / 'i18n')
    languages = {'en': {'name': 'English', 'status': 'source'}, 'sv': {'name': 'Svenska', 'status': status}}
    (tmp_path / 'i18n' / 'languages.json').write_text(json.dumps(languages), encoding='utf-8')
    shutil.copy(os.path.join(PLUGIN_DIR, 'metadata.txt'), tmp_path / 'metadata.txt')
    return str(tmp_path)


def test_draft_notice_once(tmp_path):
    plugin = plugin_copy(tmp_path, 'draft')
    settings = QSettings(str(tmp_path / 'settings.ini'), QSettings.Format.IniFormat)
    bar = FakeMessageBar()
    assert showDraftNotice(bar, plugin, 'sv_SE', MessageInfo, settings)
    assert len(bar.messages) == 1
    title, text, level, duration = bar.messages[0]
    assert SUPPORT_EMAIL in text and 'Svenska' in text and 'Districts_Known-bugs' in text
    assert duration == 0
    assert not showDraftNotice(bar, plugin, 'sv_SE', MessageInfo, settings)
    assert len(bar.messages) == 1


def test_no_notice_for_reviewed_or_other_languages(tmp_path):
    plugin = plugin_copy(tmp_path, 'reviewed')
    settings = QSettings(str(tmp_path / 'settings.ini'), QSettings.Format.IniFormat)
    bar = FakeMessageBar()
    assert not showDraftNotice(bar, plugin, 'sv_SE', MessageInfo, settings)
    assert not showDraftNotice(bar, plugin, 'en_GB', MessageInfo, settings)
    assert not showDraftNotice(bar, plugin, 'it_IT', MessageInfo, settings)
    assert bar.messages == []
