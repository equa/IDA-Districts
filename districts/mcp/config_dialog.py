# coding=utf-8
"""Dialog 'MCP configuration' (OpenSpec change ai-mcp-connection, D4): the registration of the MCP server for the chosen
AI client (radio button), with the paths of this computer: the Claude Code CLI (one command), Claude Desktop (JSON for
the Chat tab, .mcp.json for the Code tab and the VS Code extension) and ChatGPT / Codex (desktop app settings, the
shared ~/.codex/config.toml)."""
import json
import os

from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtGui import QFontDatabase
from qgis.PyQt.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QRadioButton, QVBoxLayout, QWidget,
)

from ..utility_functions.translations import tr_msg
from .bridge import (
    claudeCli, claudeCodeCommand, claudeDesktopConfig, codexCli, codexCommand, codexConfigPath, codexToml, mcpConfiguration, writeMcpJson,
)

CLAUDE_CODE_INSTALL = 'irm https://claude.ai/install.ps1 | iex'
CLIENTS = ('claude_code', 'claude_desktop', 'chatgpt')
SETTING = 'districts/ai/mcp_client'


class McpConfigDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr_msg('MCP configuration'))
        self.resize(820, 600)
        layout = QVBoxLayout(self)
        cli = claudeCli()
        self.code_command = claudeCodeCommand(cli=cli)
        self.desktop_json = json.dumps(mcpConfiguration(), indent=2)
        self.codex_toml = codexToml()
        entry = mcpConfiguration()['mcpServers']['districts']

        row = QHBoxLayout()
        row.addWidget(QLabel(tr_msg('AI client:')))
        self.radio = {'claude_code': QRadioButton(tr_msg('Claude Code')), 'claude_desktop': QRadioButton(tr_msg('Claude Desktop')),
                      'chatgpt': QRadioButton(tr_msg('ChatGPT / Codex'))}
        self.group = QButtonGroup(self)
        for key in CLIENTS:
            self.group.addButton(self.radio[key])
            row.addWidget(self.radio[key])
        row.addStretch()
        layout.addLayout(row)

        # Claude Code (command line)
        self.box_code, box = self.section()
        box.addWidget(self.heading(tr_msg('Claude Code (command line): run this command once in a terminal (PowerShell)')))
        self.edit_code = self.textBox(self.code_command, 70)
        box.addWidget(self.edit_code)
        if cli and cli[1]:
            status = tr_msg('The claude command is found: {}').format(cli[0])
        elif cli:
            status = tr_msg('Claude Code is installed ({}) but not on the PATH of a terminal opened before the installation: '
                            'the command calls it with its full path.').format(cli[0])
        else:
            status = tr_msg('The claude command is not installed. Claude Desktop (also its Code tab) and the VS Code extension do not need it: '
                            'use the sections below. To install the command line: {} (then open a new terminal).').format(CLAUDE_CODE_INSTALL)
        self.label_cli = QLabel(status)
        self.label_cli.setWordWrap(True)
        box.addWidget(self.label_cli)
        box.addLayout(self.buttonRow(self.copyButton(self.code_command, tr_msg('Copy command'))))

        # Claude Desktop: Chat tab and Code tab / VS Code extension
        self.box_desktop, box = self.section()
        box.addWidget(self.heading(tr_msg('Claude Desktop, Chat tab: Settings → Developer → Edit Config, add the entry "districts" under "mcpServers", '
                                          'then quit Claude Desktop completely and start it again')))
        box.addWidget(QLabel(tr_msg('Configuration file: {}').format(claudeDesktopConfig())))
        self.edit_desktop = self.textBox(self.desktop_json, 160)
        box.addWidget(self.edit_desktop)
        box.addLayout(self.buttonRow(self.copyButton(self.desktop_json, tr_msg('Copy JSON'))))
        box.addWidget(self.heading(tr_msg('Claude Desktop, Code tab, and the VS Code extension: a file .mcp.json in the folder you open there')))
        note = QLabel(tr_msg('Writes the entry "districts" into .mcp.json of the chosen folder (other entries are kept). Claude Code asks once '
                             'whether to use the servers of that folder. The file holds paths of this computer: do not commit it to a repository.'))
        note.setWordWrap(True)
        box.addWidget(note)
        self.btn_write = QPushButton(tr_msg('Write .mcp.json ...'))
        self.btn_write.clicked.connect(self.chooseFolder)
        box.addLayout(self.buttonRow(self.btn_write))

        # ChatGPT desktop app and Codex share ~/.codex/config.toml; ChatGPT on the web cannot start a local server
        self.box_chatgpt, box = self.section()
        box.addWidget(self.heading(tr_msg('ChatGPT desktop app: Settings → MCP servers → add a server, type STDIO, with these values, then Restart')))
        self.chatgpt_values = [(tr_msg('Name'), 'districts'), (tr_msg('Command'), entry['command'])] + \
            [(tr_msg('Argument {}').format(k + 1), arg) for k, arg in enumerate(entry['args'])]
        for label, value in self.chatgpt_values:
            line = QHBoxLayout()
            name = QLabel(label)
            name.setMinimumWidth(90)
            text = QLabel(value)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            line.addWidget(name)
            line.addWidget(text, 1)
            line.addWidget(self.copyButton(value, tr_msg('Copy')))
            box.addLayout(line)
        box.addWidget(self.heading(tr_msg('Or Codex (CLI, IDE extension) and the ChatGPT desktop app: this table in {}').format(codexConfigPath())))
        self.edit_toml = self.textBox(self.codex_toml, 90)
        box.addWidget(self.edit_toml)
        box.addLayout(self.buttonRow(self.copyButton(self.codex_toml, tr_msg('Copy TOML'))))
        if codexCli():
            self.codex_command = codexCommand()
            box.addWidget(QLabel(tr_msg('or run this command once in a terminal (the codex command is found):')))
            box.addWidget(self.textBox(self.codex_command, 50))
            box.addLayout(self.buttonRow(self.copyButton(self.codex_command, tr_msg('Copy command'))))
        web = QLabel(tr_msg('ChatGPT in the browser cannot start a server on this computer: use the desktop app or Codex.'))
        web.setWordWrap(True)
        box.addWidget(web)

        for widget in (self.box_code, self.box_desktop, self.box_chatgpt):
            layout.addWidget(widget)
        layout.addStretch()
        self.label_send = self.heading('')
        layout.addWidget(self.label_send)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        saved = QSettings().value(SETTING, '')
        self.radio[saved if saved in CLIENTS else ('claude_code' if cli else 'claude_desktop')].setChecked(True)
        self.group.buttonToggled.connect(lambda button, checked: checked and self.showClient())
        self.showClient()

    def client(self):
        return next(key for key in CLIENTS if self.radio[key].isChecked())

    def showClient(self):
        client = self.client()
        self.box_code.setVisible(client == 'claude_code')
        self.box_desktop.setVisible(client == 'claude_desktop')
        self.box_chatgpt.setVisible(client == 'chatgpt')
        provider = tr_msg('OpenAI') if client == 'chatgpt' else tr_msg('Anthropic')
        self.label_send.setText(tr_msg('Then switch on Plugins → Districts Modeler → AI connection (MCP) in every QGIS session. Everything a tool '
                                       'returns is sent to {}: the project must allow this provider (tab AI assistant, Permission ...).').format(provider))
        QSettings().setValue(SETTING, client)

    def section(self):
        widget = QWidget()
        box = QVBoxLayout(widget)
        box.setContentsMargins(0, 0, 0, 0)
        return widget, box

    def heading(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        return label

    def textBox(self, text, height):
        edit = QPlainTextEdit(text)
        edit.setReadOnly(True)
        edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        edit.setMinimumHeight(height)
        return edit

    def copyButton(self, text, label):
        button = QPushButton(label)
        button.clicked.connect(lambda: QApplication.clipboard().setText(text))
        return button

    def buttonRow(self, button):
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button)
        return row

    def chooseFolder(self):
        folder = QFileDialog.getExistingDirectory(self, tr_msg('Folder you open in Claude Code'), os.path.expanduser('~'))
        if folder:
            self.writeTo(folder)

    def writeTo(self, folder):
        """writes .mcp.json and tells the result; returns the path or None"""
        try:
            path = writeMcpJson(folder)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, tr_msg('MCP configuration'), tr_msg('.mcp.json was not written: {}').format(e))
            return None
        QMessageBox.information(self, tr_msg('MCP configuration'), tr_msg('Written: {}. Open this folder in Claude Code and allow the server districts.').format(path))
        return path
