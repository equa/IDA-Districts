## Why

The AI connection (MCP bridge and the AI assistant tab) reaches the project database only through fixed tools
(`features`, `result_series`, `version_kpis`, ...). A question they do not cover (a pipe catalogue row, a cost table,
a join of lines with their types, a count by attribute) cannot be answered, and each such question would need a new
tool and a plugin release.

## What Changes

- New tool `sql_query` (kind `read`): one SQL query on the project database, on the login QGIS already uses, in a
  read-only transaction that is rolled back, with a statement timeout and a row limit. Anything that is not a query,
  and any text with more than one statement, is refused.
- New tool `db_schema` (kind `read`): the schemas and tables of the project database, or the columns, types and keys
  of one table, so the AI does not guess names.
- New per-project switch "Free database queries" (`public.ai_settings.sql_query`, default off, checkbox in the AI tab
  beside "Read only"). Both tools are refused, and not offered by the tab, while it is off. Projects that already allow
  the assistant send nothing more than before until someone ticks it.
- Ticking the switch with a superuser database login shows what such a login can reach beyond the project's data and
  asks for confirmation.
- Every statement `sql_query` runs is written to the QGIS message log "Districts" (statement, client, row count;
  never the result).
- Guidance (MCP instructions and the tab's system prompt): the fixed tools first; `db_schema` before the first query.

## Capabilities

### New Capabilities
- `ai-sql-query`: the tools `sql_query` and `db_schema`: what they accept and refuse, their limits, their answers and
  the query log.

### Modified Capabilities
- `ai-access`: a new requirement for the per-project switch "Free database queries" (default off, shared by everyone
  on the project database, the superuser warning at switch-on, the tools hidden and refused while off).

## Impact

- Code: `districts/mcp/tools.py` (two tools, a read-only cursor), `districts/mcp/tools_snapshot.json`,
  `districts/mcp/guidance.py`, `districts/ai/access.py` (column, `toolAllowed`, save function),
  `districts/ai/chat_widget.py` (checkbox, Permission dialog, status line), `districts/ai/conversation.py` (system
  prompt, if the guidance text lives there).
- Database: column `sql_query` in `public.ai_settings`, added by `upgrade.py` at the next version load.
- Data protection: with the switch on, any table of the project database can be sent to the allowed AI provider; the
  README says so, and names the remaining gap for superuser logins.
- No new dependency; the stand-alone MCP server (`server.py`) is unchanged apart from the snapshot.
- Tests: `test_mcp_server.py` (snapshot), `test_ai_chat.py` / `test_ai_tab.py` (permission, checkbox), a new e2e test
  on the test DB for the two tools.
