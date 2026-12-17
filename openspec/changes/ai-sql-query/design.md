## Context

The tool registry (`districts/mcp/tools.py`) serves the AI tab and the MCP bridge; every call runs in the QGIS main
thread and passes `checkPermission` (provider allowed, tool not in `public.ai_settings.disabled_tools`, a `writes`
tool not while `read_only`). A `read` tool gets `ToolContext.cursor`: an own connection (`dbConnect`, the login of
the QGIS authentication database), autocommit off, rolled back and closed at the end. All database access so far is
SQL the plugin wrote; the tool arguments only fill parameters.

Change ai-modelling-jobs set the pattern for a per-project switch: a column of `public.ai_settings` added by
`ensureAiSettingsTable`, a checkbox in the tab's first row that saves at once, `toolAllowed` reading it, the
Permission dialog showing the affected tools disabled.

QGIS versions: 3.44 and 4.2. Qt APIs touched: a `QCheckBox` and a `QMessageBox.question` with scoped enums, as the
"Read only" checkbox and `ToolContext.confirm` use them; no Qt5/Qt6 difference beyond what that code already handles.

## Goals / Non-Goals

**Goals:** the AI answers a question the fixed tools do not cover with one query on the project database; it cannot
change the project's data through it; a project sends nothing more than today until someone switches it on; what ran
is traceable.

**Non-Goals:** writing through SQL (stage 2 of ai-modelling-jobs is the place for edits); other databases of the
server; a separate database login or role for the AI; a tight sandbox for superuser logins (S5); running the query
off the main thread.

## Decisions

- **S1 One statement, as a cursor** (T2, T3). `sql_query` strips the text and one trailing `;`, refuses a text that
  still contains `;` (anywhere: also in a literal or a comment; the error says so), then runs
  `DECLARE districts_ai NO SCROLL CURSOR FOR <text>` and `FETCH <limit + 1>`. PostgreSQL accepts only
  `SELECT`/`VALUES`/`WITH` queries in `DECLARE`, and refuses a data-modifying `WITH` there, so `COMMIT`, `SET`, `COPY`,
  DDL and DML fail in the server's parser; no keyword filter. The semicolon rule is what makes this hold: psycopg2
  sends the simple protocol, where `COMMIT; DELETE …` in one text would leave the transaction.
  *Alternatives:* a keyword denylist (never complete, refuses harmless texts); a SQL parser (a new dependency in the
  QGIS Python); splitting on semicolons outside literals (own tokenizer for dollar quoting and nested comments: more
  code to get wrong than the rule it replaces).
- **S2 Read-only transaction, rolled back.** `ToolContext.cursor(config, readOnly=True)` sets the transaction
  `READ ONLY` before the tool's statement (psycopg2 `set_session(readonly=True)` before the first statement of the
  connection) and keeps the rollback. A function that writes, `nextval`, `SELECT … FOR UPDATE` then fail with
  PostgreSQL's own message, which the tool returns as a `ToolError`. The other read tools keep the plain cursor (some
  helpers write temp tables).
- **S3 Limits.** `SET LOCAL statement_timeout` 15 s and `lock_timeout` 2 s (the call blocks the QGIS main thread;
  constants in `tools.py`). Rows: argument `limit`, default 100, at most 1000 (`MAX_FEATURES`); `cut: true` when more
  exist. A cell longer than 2000 characters (geometries, JSON, long texts) is cut and the answer says which columns
  were cut, with the hint to select `ST_AsText(ST_Centroid(geom))`, `ST_Length` or `left(…)`. Values go through
  `jsonValue`.
- **S4 Arguments and answer.** `sql` (required), `version` (optional, default the loaded one), `limit`. With a
  version, `search_path` is `"<version>", public` for the call (`SET LOCAL`), so the version's tables need no schema
  prefix; without a loaded version only `public`. Answer: `{columns: [name, …], rows: [[…], …], row_count, cut,
  cut_columns, version, job_running}`; rows as arrays, since a query may return two columns of one name. A plain
  cursor (no `RealDictCursor`) for this tool.
- **S5 Superuser login** (T5). The tools do not look at the login's rights. A superuser can still call server
  functions inside a query (`pg_read_file`, `lo_export`, `pg_terminate_backend`, reading `pg_authid`); a normal login
  cannot. When the checkbox is ticked and `SELECT rolsuper FROM pg_roles WHERE rolname = current_user` is true, a
  question names this and saves only on "Yes". The README states the gap and recommends a login without superuser
  rights. *Alternatives:* refuse for superusers (unusable where everyone connects as `postgres`); `SET LOCAL ROLE` to
  a weaker role (a query can undo it with `set_config('role', …)`, and the role would have to exist); a function-name
  filter (incomplete, reads as a guarantee).
- **S6 Query log** (T5). After each `sql_query` call, one line in the QGIS message log "Districts" (level info):
  client name, project, version, the statement (cut at 2000 characters), and the row count or the error. Never a
  result value. Not in the database: a log table would be a write on a tool that must not write.
- **S7 Switch "Free database queries"** (T4). `public.ai_settings.sql_query boolean NOT NULL DEFAULT false`, in
  `AI_SETTINGS_SQL` and added to an old table by `ensureAiSettingsTable` (`ALTER TABLE … ADD COLUMN IF NOT EXISTS`),
  which `upgrade.py` already calls at every version load: an old project gets the column with false and behaves as
  before. `loadAiSettings` reads it (a table without the column: false). `access.SQL_TOOLS = ('sql_query',
  'db_schema')`; `toolAllowed` returns false for them while the switch is off, so `allowedTools` (the tab) does not offer them
  and `checkPermission` refuses a call (an MCP client keeps seeing them: the bridge's tool list is fixed, read once
  at the client's start, as for the `writes` tools under "Read only") with "free database queries are switched off in project …; the user can switch
  them on in the Districts Modeler, tab AI assistant". The checkbox sits beside "Read only", is enabled under the
  same conditions, saves at once with `changed_by`/`changed_at` (`access.saveSqlQuery`); the status line names it
  when on; the Permission dialog shows the two tools disabled while off (their own tick keeps its state, as for
  `writes` tools under "Read only"). The two switches are independent: the tools are `read`.
- **S8 `db_schema`** (T6). Without arguments: the schemas that are `public` or a version of
  `public.versionhandling`, each with its table count, and the tables (name, kind table/view, row estimate from
  `pg_class.reltuples`) of `public` and of the loaded version. `schema`: the tables of that schema. `table` (with
  `schema` or `version`, default the loaded version, then `public`): columns (name, type, nullable), primary key,
  foreign keys, and for a geometry column its type and SRID (`geometry_columns`). Fixed SQL with parameters, on the
  read-only cursor; system schemas are not listed (they stay reachable through `sql_query`).
- **S9 Guidance.** Tool descriptions, the MCP instructions (`guidance.py`) and the tab's system prompt: use the fixed
  tools where one covers the question (their figures follow the plugin's conventions, e.g. the sign of plant heat);
  call `db_schema` before the first query; select only the columns needed; result tables are large, aggregate in SQL;
  never ask for geometry as it is stored. `project_state` reports whether free queries are on, so the AI can tell the
  user where to switch them on instead of failing.

## Risks / Trade-offs

- [High: with the switch on, any table of the project database can reach the AI provider, also customer names or
  addresses a project may hold] → off by default per project (S7), its own visible checkbox whose tooltip says this,
  the provider permission still applies, every statement logged (S6), README section. Accepted by the user as T4.
- [High: a superuser login can read server files or end sessions through a query, e.g. after a prompt injection from
  a wiki page or a table cell] → warning and confirmation at switch-on, query log, README recommendation of a normal
  login (S5). The gap stays open; accepted by the user as T5.
- [A slow query freezes QGIS] → 15 s statement timeout, 2 s lock timeout (S3); the guidance asks for aggregates.
- [A query with `;` in a literal is refused] → the error names the rule; `chr(59)` works where it is really needed.
- [The switch-on warning is shown only to the person who ticks the box; a colleague with a superuser login on the
  same project is not asked] → documented; the log is per QGIS session of whoever runs the query.
- [Large answers cost tokens in the assistant tab] → row limit, cell cut, `db_schema` first (S3, S8, S9).

## Migration Plan

The column arrives through `upgrade.py` at the next version load, default false; nothing else changes for an
existing project. Rollback: an older plugin ignores the column (`SELECT *`, read by key).

## Open Questions

None.
