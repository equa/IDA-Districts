## 1. Switch "Free database queries"

- [x] 1.1 `ai/access.py`: column `sql_query boolean NOT NULL DEFAULT false` in `AI_SETTINGS_SQL` and `ensureAiSettingsTable` (`ADD COLUMN IF NOT EXISTS`), in `emptySettings` and `loadAiSettings` (false without the column), `saveSqlQuery(cur, on)` with `changed_by`/`changed_at`
- [x] 1.2 `ai/access.py`: `SQL_TOOLS = ('sql_query', 'db_schema')`, `toolAllowed` false for them while the switch is off; `isSuperuser(cur)` (`pg_roles.rolsuper` of `current_user`)
- [x] 1.3 `mcp/tools.py` `checkPermission`: error "free database queries are switched off in project …" with the place to switch them on, before the generic "switched off" message
- [x] 1.4 `ai/chat_widget.py`: checkbox "Free database queries" beside "Read only" (tooltip, enabled like "Read only", saves at once), superuser question before saving (unchecked again on "No"), status line, the two tools disabled in the Permission dialog while off

## 2. Tools

- [x] 2.1 `mcp/tools.py`: `ToolContext.cursor(config, readOnly=False, plain=False)`: `READ ONLY` transaction before the first statement, plain tuple cursor for `sql_query`; rollback and close as now
- [x] 2.2 `sql_query`: trailing `;` stripped, any other `;` refused, `SET LOCAL statement_timeout`/`lock_timeout`/`search_path` (`"<version>", public`), `DECLARE … NO SCROLL CURSOR FOR` and `FETCH limit + 1`; answer `columns`, `rows` (arrays, `jsonValue`), `row_count`, `cut`, `cut_columns`, `version`, `job_running`; PostgreSQL errors as `ToolError`
- [x] 2.3 `sql_query`: constants for the timeouts, the row limits and the cell cut (2000 characters); log line per call in the message log "Districts" (client, project, version, statement cut at 2000 characters, row count or error; no values)
- [x] 2.4 `db_schema`: overview (schemas `public` and versions with table counts; tables of `public` and the loaded version with kind and row estimate), `schema`, `table` (columns, primary key, foreign keys, geometry type and SRID); error for an unknown table
- [x] 2.5 `project_state` reports `free_queries`; `mcp/tools_snapshot.json` regenerated
- [x] 2.6 Guidance: tool descriptions, MCP instructions (`mcp/guidance.py` / `mcp/server.py`) and the system prompt in `ai/conversation.py` (fixed tools first, `db_schema` first, few columns, aggregates, no stored geometry)

## 3. Tests

- [x] 3.1 `test/test_ai_sql.py` (no DB): semicolon rule, `toolAllowed`/`allowedTools`/`checkPermission` with the switch off and on, independence of "Read only", provider not allowed, cell cut and `cut_columns`, log line without values (fake cursor)
- [x] 3.2 `test/test_ai_sql.py` (marker e2e): query with and without version prefix, row limit and `cut`, duplicate column names, `DELETE`/`UPDATE`/`nextval`/data-modifying `WITH` refused with the table unchanged, `SELECT pg_sleep` cancelled by a shortened timeout, unknown version; `db_schema` overview, one table with keys and geometry, unknown table
- [x] 3.3 `test/test_ai_tab.py`: checkbox saved and seen by another connection, superuser question (No: unchecked and not saved; Yes: saved; normal login: no question), tools disabled in the Permission dialog while off; e2e: old `ai_settings` without the column gets it with false at upgrade
- [x] 3.4 `test/test_mcp_server.py`: snapshot equals the registry with the two tools

## 4. Translation, docs, validation

- [x] 4.1 Translation: checkbox, tooltip, superuser question and status line with `tr_msg`, translated in every language of `districts/i18n/languages.json`, every translation compiled
- [x] 4.2 Docs: README.md (AI connection: the two tools, the switch, what leaves the database, the gap for superuser logins and the recommended normal login, the query log) and CLAUDE.md (AI connection: change ai-sql-query)
- [ ] 4.3 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (`-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py
- [ ] 4.4 CI validation: commit, push to dev, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
