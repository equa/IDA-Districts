# coding=utf-8
"""Renaming a version: a name that belongs to another version is refused and leaves that version's description alone."""
from types import SimpleNamespace

from .. import ida_ph


class FakeCursor:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append((sql, params))


def rename(monkeypatch, old, new, exists):
    monkeypatch.setattr(ida_ph, 'checkIfVersionIsNew', lambda cur, name: not exists)
    closed = []
    monkeypatch.setattr(ida_ph, 'closeDialog', closed.append)
    monkeypatch.setattr(ida_ph, 'getVersionData', lambda cur: [])
    monkeypatch.setattr(ida_ph, 'importData', lambda model, data: None)
    monkeypatch.setattr(ida_ph, 'highlight_item', lambda *args: None)
    monkeypatch.setattr(ida_ph, 'get_item_by_text', lambda *args: None)
    # the real message bar would carry the refusal into the next test's error collector
    messages = []
    bar = SimpleNamespace(pushMessage=lambda title, text, **kwargs: messages.append(text))
    monkeypatch.setattr(ida_ph, 'iface', SimpleNamespace(messageBar=lambda: bar))
    cur = FakeCursor()
    text = lambda value: SimpleNamespace(text=lambda: value)
    main = SimpleNamespace(
        cur=cur,
        dlg_renameVersion=SimpleNamespace(input=text(new), input_description=text('new description')),
        model=SimpleNamespace(itemFromIndex=lambda idx: text(old), invisibleRootItem=lambda: None),
        config={'versionName': 'other', 'pathProjects': '', 'projectName': 'p'},
        dlg=SimpleNamespace(treeViewVersions=SimpleNamespace(expandAll=lambda: None),
                            statusMessage=SimpleNamespace(setText=lambda t: None)))
    ida_ph.treeItem_rename(1, None, main, 'dialog')
    return cur.statements, closed, messages


def test_existing_name_of_another_version_is_refused(monkeypatch):
    statements, closed, messages = rename(monkeypatch, 'v1', 'v2', exists=True)
    assert statements == []
    assert closed == []
    assert len(messages) == 1 and 'v2' in messages[0]


def test_same_name_updates_only_the_description(monkeypatch):
    statements, closed, messages = rename(monkeypatch, 'v1', 'v1', exists=True)
    assert messages == []
    assert statements == [('UPDATE public.versionhandling SET description = %s WHERE name = %s;',
                           ('new description', 'v1'))]
    assert closed == ['dialog']
