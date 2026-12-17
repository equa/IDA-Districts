"""Messages for the user (state messages, info, warnings, errors) are translated with tr_msg (utility_functions/translations.py):
the english text is the source, the translations are in the context 'Messages' of i18n/districts_<xx>.ts.
Every language of i18n/languages.json except English must translate every tr_msg text and every entry of
districts_en.ts (keys of @default, dialog texts) (OpenSpec translations-sv-fi-fr-es)."""
import ast
import collections
import os
import re
import xml.etree.ElementTree as ET

import pytest
from qgis.PyQt.QtCore import QCoreApplication, QTranslator

from districts.utility_functions.translations import loadLanguages, tr_msg

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'test', 'simulation_tests', 'test_functions', '__pycache__', '.git'}
LANGUAGES = sorted(code for code in loadLanguages(PLUGIN_DIR) if code != 'en')

# one sample per language, checked through its .qm
SAMPLES = {
    'de': {'Simulation finished': 'Simulation abgeschlossen', 'Error': 'Fehler'},
    'sv': {'Simulation finished': 'Simuleringen är klar', 'Error': 'Fel'},
    'fi': {'Simulation finished': 'Simulointi valmis', 'Error': 'Virhe'},
    'fr': {'Simulation finished': 'Simulation terminée', 'Error': 'Erreur'},
    'es': {'Simulation finished': 'Simulación finalizada', 'Error': 'Error'},
    'uk': {'Simulation finished': 'Симуляцію завершено', 'Error': 'Помилка'},
}

VOID_TAGS = {'br', 'hr', 'img', 'meta', 'input', 'col', 'area', 'base', 'link', 'wbr'}
# a translation may stress other words than the English
EMPHASIS_TAGS = {'b', 'strong', 'i', 'em', 'u'}
TAG = re.compile(r'<(/?)([a-zA-Z][a-zA-Z0-9]*)[^>]*?(/?)>')


def message_literals():
    """{text: file} of the literal texts passed to tr_msg in the plugin sources"""
    literals = {}
    for folder, dirs, files in os.walk(PLUGIN_DIR):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if not name.endswith('.py'):
                continue
            with open(os.path.join(folder, name), encoding='utf-8-sig') as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'tr_msg' and node.args
                        and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                    literals.setdefault(node.args[0].value, name)
    return literals


def ts_entries(code):
    """{(context, source, comment): translation} of i18n/districts_<code>.ts without obsolete entries; entries with the
    source '@default' are left out: pylupdate's reading of tr(context, key), never looked up at runtime"""
    root = ET.parse(os.path.join(PLUGIN_DIR, 'i18n', f'districts_{code}.ts')).getroot()
    entries = {}
    for context in root.iter('context'):
        for message in context.iter('message'):
            translation = message.find('translation')
            if translation is None or translation.get('type') in ('obsolete', 'vanished') or message.findtext('source') == '@default':
                continue
            key = (context.findtext('name'), message.findtext('source'), message.findtext('comment') or '')
            entries[key] = translation.text or ''
    return entries


def messages(code):
    return {key[1]: text for key, text in ts_entries(code).items() if key[0] == 'Messages'}


def english_text(key, english):
    """the English a translation is made from: the source of a message, else the text of districts_en.ts"""
    return key[1] if key[0] == 'Messages' or not english.get(key) else english[key]


def placeholders(text):
    return sorted(re.findall(r'\{[^}]*\}', text))


def tag_structure(text):
    """(structural tag names, unbalanced tags) of an HTML text"""
    names, balance = set(), collections.Counter()
    for close, name, self_closing in TAG.findall(text or ''):
        name = name.lower()
        if name not in EMPHASIS_TAGS:
            names.add(name)
        if name not in VOID_TAGS and not self_closing:
            balance[name] += -1 if close else 1
    return names, {name for name, count in balance.items() if count}


def short(key):
    return '{} {!r}'.format(key[0], key[1] if len(key[1]) < 90 else '…' + key[1][-80:])


@pytest.fixture(scope='module')
def english():
    return ts_entries('en')


@pytest.mark.parametrize('code', LANGUAGES)
def test_every_message_has_a_translation(code):
    literals = message_literals()
    translated = messages(code)
    assert len(literals) > 200
    missing = sorted('{} ({})'.format(repr(text), name) for text, name in literals.items() if not translated.get(text))
    assert not missing, f'tr_msg texts without translation in i18n/districts_{code}.ts (context Messages):\n' + '\n'.join(missing)


@pytest.mark.parametrize('code', [c for c in LANGUAGES if c != 'de'])
def test_every_english_entry_has_a_translation(code, english):
    """keys of @default and dialog texts: an entry with an English text needs one in every language (German is the
    model of the new files and holds the same entries)"""
    translated = ts_entries(code)
    missing = sorted(short(key) for key, text in english.items() if text and not translated.get(key))
    assert not missing, f'entries of districts_en.ts without translation in districts_{code}.ts:\n' + '\n'.join(missing)


def test_german_has_every_english_entry(english):
    german = ts_entries('de')
    missing = sorted(short(key) for key, text in english.items() if text and not german.get(key))
    assert not missing, 'entries of districts_en.ts without translation in districts_de.ts:\n' + '\n'.join(missing)


@pytest.mark.parametrize('code', LANGUAGES)
def test_placeholders_of_the_translations_match(code):
    wrong = sorted(repr(source) for source, translation in messages(code).items()
                   if translation and placeholders(source) != placeholders(translation))
    assert not wrong, f'placeholders of source and translation differ in districts_{code}.ts:\n' + '\n'.join(wrong)


@pytest.mark.parametrize('code', LANGUAGES)
def test_html_of_the_translations_matches(code, english):
    wrong = []
    for key, translation in ts_entries(code).items():
        if not translation:
            continue
        # unbalanced only as in the English, e.g. the placeholder <k> of a version name
        if tag_structure(english_text(key, english)) != tag_structure(translation):
            wrong.append(short(key))
    assert not wrong, f'HTML tags of the translation differ from the English in districts_{code}.ts:\n' + '\n'.join(sorted(wrong))


@pytest.mark.parametrize('code', LANGUAGES)
def test_tr_msg_with_the_qm(code):
    translator = QTranslator()
    assert translator.load(os.path.join(PLUGIN_DIR, 'i18n', f'districts_{code}.qm'))
    QCoreApplication.installTranslator(translator)
    try:
        for source, expected in SAMPLES[code].items():
            assert tr_msg(source) == expected
        if code == 'de':
            assert tr_msg('Version {} does already exist!').format('v1') == 'Die Version v1 existiert bereits!'
        # texts of variables (e.g. the finished message of a worker) and unknown texts stay as they are
        assert tr_msg('a text without translation') == 'a text without translation'
    finally:
        QCoreApplication.removeTranslator(translator)
