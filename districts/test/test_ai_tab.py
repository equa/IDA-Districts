# coding=utf-8
"""Tab 'AI assistant' (OpenSpec change ai-chat-panel, spec ai-chat): a question with a tool call through the worker thread
and back to the main thread, Stop, the model change, the install box without the SDK. The project permission and the
tools are replaced here; test_ai_e2e.py runs them on a project.

    python -m pytest test/test_ai_tab.py -v
"""
from types import SimpleNamespace

import pytest
from qgis.PyQt.QtWidgets import QMessageBox

from districts.ai import access, chat_widget
from districts.mcp import tools as mcp_tools

from .conftest import wait_until
from .test_ai_chat import FakeBackend, message, text, tool_use

ALLOWED = {'allowed': True, 'providers': ['anthropic'], 'disabled_tools': [], 'changed_by': None, 'changed_at': None}


def clear_choices():
    from qgis.PyQt.QtCore import QSettings
    QSettings().remove(chat_widget.SETTINGS_GROUP)


@pytest.fixture
def tab(monkeypatch):
    clear_choices()
    plugin = SimpleNamespace(config={'projectName': 'p', 'versionName': 'v', 'ai_auth_id': ''}, cur=None, plugin_dir='', process_running=False)
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(ALLOWED))
    monkeypatch.setattr(mcp_tools, 'allowedTools', lambda ctx: mcp_tools.listTools())
    calls = []

    def call(ctx, name, args):
        calls.append((name, args))
        return {'findings': []}

    monkeypatch.setattr(mcp_tools, 'callTool', call)
    backend = FakeBackend([])
    widget = chat_widget.AiAssistantTab(plugin, backend_factory=lambda config: backend)
    widget.calls, widget.script = calls, backend.script
    yield widget
    if widget.worker is not None:
        widget.worker.wait(5000)
    widget.close()
    clear_choices()


def ask(widget, question):
    widget.input.setPlainText(question)
    widget.send()
    wait_until(lambda: widget.worker is None, 30, 'the answer of the fake backend')


def test_question_with_a_tool_call(tab):
    tab.script += [message([tool_use('t1', 'run_checks', {'scope': 'qgis'})], 'tool_use'), message([text('No findings.')], 'end_turn')]
    ask(tab, 'Check the version')
    assert tab.calls == [('run_checks', {'scope': 'qgis'})]
    assert [e['role'] for e in tab.conversation.transcript] == ['user', 'tool', 'assistant']
    page = tab.view.toPlainText()
    assert 'Check the version' in page and 'run_checks' in page and 'No findings.' in page
    assert 'session' in tab.label_cost.text() and tab.btn_export.isEnabled()
    # the result is collapsed until its line is clicked
    from qgis.PyQt.QtCore import QUrl
    assert '"findings"' not in page
    tab.toggleTool(QUrl('tool:1'))
    assert '"findings"' in tab.view.toPlainText()


def test_conversation_is_kept_and_continued(tab):
    tab.script += [message([text('First.')], 'end_turn'), message([text('Second.')], 'end_turn')]
    ask(tab, 'one')
    tab.hide()
    tab.show()
    ask(tab, 'two')
    assert [e['text'] for e in tab.conversation.transcript if e['role'] == 'assistant'] == ['First.', 'Second.']


def test_model_change_asks_and_starts_anew(tab, monkeypatch):
    tab.script.append(message([text('hi')], 'end_turn'))
    ask(tab, 'q')
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.StandardButton.No)
    tab.combo_model.setCurrentIndex(1)
    assert tab.combo_model.currentData() == 'claude-opus-5-5' and tab.conversation.transcript
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.StandardButton.Yes)
    tab.combo_model.setCurrentIndex(2)
    assert tab.conversation.model == 'claude-haiku-5-5' and not tab.conversation.transcript


def test_not_allowed_project_disables_send(tab, monkeypatch):
    # allowed for OpenAI only: the tab, which sends to Anthropic, stays off
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(ALLOWED, providers=['openai']))
    tab.refresh()
    assert not tab.btn_send.isEnabled() and 'not allowed' in tab.label_status.text()


def test_without_sdk_the_install_box(monkeypatch):
    monkeypatch.setattr(access, 'sdkVersion', lambda: None)
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(ALLOWED))
    plugin = SimpleNamespace(config={'projectName': 'p', 'versionName': 'v', 'ai_auth_id': ''}, cur=None, plugin_dir='', process_running=False)
    widget = chat_widget.AiAssistantTab(plugin)
    widget.show()
    try:
        assert widget.install_box.isVisible() and not widget.btn_send.isEnabled()
        assert 'pip install --user --upgrade anthropic' in widget.label_install.text()
    finally:
        widget.close()


def test_permission_dialog_lists_the_data_of_each_tool():
    dlg = chat_widget.PermissionDialog(dict(ALLOWED, disabled_tools=['render_map']), 'p')
    names = {dlg.list_tools.item(k).text().split(' – ')[0] for k in range(dlg.list_tools.count())}
    assert 'render_map' in names and 'search_help' not in names
    assert dlg.disabledTools() == ['render_map'] and dlg.providers() == ['anthropic']
    dlg.check_providers['openai'].setChecked(True)
    assert dlg.providers() == ['anthropic', 'openai']


def test_no_key_text_is_the_translatable_copy():
    from districts.ai.conversation import NO_KEY_TEXT
    from qgis.PyQt.QtCore import QCoreApplication
    assert QCoreApplication.translate('Messages', NO_KEY_TEXT) == chat_widget.noKeyText()
    assert 'platform.claude.com' in NO_KEY_TEXT and 'MCP configuration' in NO_KEY_TEXT


# ---------------- "Read only" and the AI's jobs (OpenSpec ai-modelling-jobs) ----------------
def test_read_only_checkbox_saves_for_the_project(tab, monkeypatch):
    state = dict(ALLOWED, read_only=True)
    saved = []

    def save(cur, read_only):
        saved.append(read_only)
        state['read_only'] = read_only
        return True
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(state))
    monkeypatch.setattr(access, 'saveReadOnly', save)
    tab.plugin.cur = object()
    tab.refresh()
    assert tab.check_read_only.isChecked() and tab.check_read_only.isEnabled()
    assert 'read only' in tab.label_status.text()
    tab.check_read_only.setChecked(False)
    assert saved == [False] and not tab.check_read_only.isChecked() and 'read only' not in tab.label_status.text()


def test_read_only_needs_an_allowed_project(tab, monkeypatch):
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(ALLOWED, allowed=False, providers=[]))
    tab.plugin.cur = object()
    tab.refresh()
    assert tab.check_read_only.isChecked() and not tab.check_read_only.isEnabled()


def test_writing_tools_greyed_out_in_the_permission_dialog():
    from qgis.PyQt.QtCore import Qt

    dialogs = []

    def items(read_only):
        dlg = chat_widget.PermissionDialog(dict(ALLOWED, read_only=read_only), 'p')
        dialogs.append(dlg)  # the items live as long as their dialog
        return {dlg.list_tools.item(k).data(Qt.ItemDataRole.UserRole): dlg.list_tools.item(k) for k in range(dlg.list_tools.count())}
    on, off = items(True), items(False)
    for name in ('solver_debug', 'build_model', 'run_pipe_sizing'):
        assert not on[name].flags() & Qt.ItemFlag.ItemIsEnabled and off[name].flags() & Qt.ItemFlag.ItemIsEnabled, name
    assert on['run_checks'].flags() & Qt.ItemFlag.ItemIsEnabled


def test_running_job_shown_with_stop(tab, monkeypatch):
    from districts.mcp import jobs
    stopped = []
    job = SimpleNamespace(state='running', kind=SimpleNamespace(title=lambda: 'Build network model'), version='v_ai1', id='job7',
                          stop=lambda: stopped.append(True))
    monkeypatch.setattr(jobs, 'currentJob', lambda: job)
    tab.show()
    tab.jobChanged(job)
    assert tab.job_box.isVisible() and 'v_ai1' in tab.label_job.text() and 'job7' in tab.label_job.text()
    tab.btn_stop_job.click()
    assert stopped and not tab.job_box.isVisible()
    job.state = 'finished'
    tab.jobChanged(job)
    assert not tab.job_box.isVisible()


# ---------------- "Free database queries" (OpenSpec ai-sql-query) ----------------
@pytest.fixture
def sql_switch(tab, monkeypatch):
    """the tab on a project whose switch is saved into state; answers: what a superuser's question gets"""
    state = dict(ALLOWED, read_only=True, sql_query=False)
    env = SimpleNamespace(tab=tab, state=state, saved=[], asked=[], superuser=False, answer=QMessageBox.StandardButton.No)

    def save(cur, on):
        env.saved.append(on)
        state['sql_query'] = on
        return True

    def question(parent, title, text, *args):
        env.asked.append(text)
        return env.answer
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(state))
    monkeypatch.setattr(access, 'saveSqlQuery', save)
    monkeypatch.setattr(access, 'isSuperuser', lambda cur: env.superuser)
    monkeypatch.setattr(QMessageBox, 'question', question)
    tab.plugin.cur = object()
    tab.refresh()
    return env


def test_free_queries_checkbox_saves_for_the_project(sql_switch):
    tab = sql_switch.tab
    assert not tab.check_sql_query.isChecked() and tab.check_sql_query.isEnabled() and 'free database queries' not in tab.label_status.text()
    assert 'AI provider' in tab.check_sql_query.toolTip()
    tab.check_sql_query.setChecked(True)
    assert sql_switch.saved == [True] and not sql_switch.asked, 'a normal login is not asked'
    assert tab.check_sql_query.isChecked() and 'free database queries' in tab.label_status.text()
    # independent of "Read only"
    assert tab.check_read_only.isChecked()
    tab.check_sql_query.setChecked(False)
    assert sql_switch.saved == [True, False] and not tab.check_sql_query.isChecked()


def test_free_queries_superuser_is_asked(sql_switch):
    tab = sql_switch.tab
    sql_switch.superuser = True
    tab.check_sql_query.setChecked(True)
    assert len(sql_switch.asked) == 1 and 'superuser' in sql_switch.asked[0]
    assert sql_switch.saved == [] and not tab.check_sql_query.isChecked(), 'declined: unchecked again, nothing saved'
    sql_switch.answer = QMessageBox.StandardButton.Yes
    tab.check_sql_query.setChecked(True)
    assert sql_switch.saved == [True] and tab.check_sql_query.isChecked()
    tab.check_sql_query.setChecked(False)
    assert len(sql_switch.asked) == 2 and sql_switch.saved == [True, False], 'switching off never asks'


def test_free_queries_need_an_allowed_project(tab, monkeypatch):
    monkeypatch.setattr(chat_widget.AiAssistantTab, 'projectSettings', lambda self: dict(ALLOWED, allowed=False, providers=[]))
    tab.plugin.cur = object()
    tab.refresh()
    assert not tab.check_sql_query.isChecked() and not tab.check_sql_query.isEnabled()


def test_query_tools_greyed_out_in_the_permission_dialog():
    from qgis.PyQt.QtCore import Qt

    dialogs = []

    def items(on):
        dlg = chat_widget.PermissionDialog(dict(ALLOWED, sql_query=on), 'p')
        dialogs.append(dlg)
        return {dlg.list_tools.item(k).data(Qt.ItemDataRole.UserRole): dlg.list_tools.item(k) for k in range(dlg.list_tools.count())}
    on, off = items(True), items(False)
    for name in access.SQL_TOOLS:
        assert on[name].flags() & Qt.ItemFlag.ItemIsEnabled and not off[name].flags() & Qt.ItemFlag.ItemIsEnabled, name
        assert chat_widget.TOOL_DATA[name] in on[name].text()
    assert off['run_checks'].flags() & Qt.ItemFlag.ItemIsEnabled
