## ADDED Requirements

### Requirement: One read-only query
The tool `sql_query` (kind `read`) SHALL run one SQL query on the project database with the login QGIS uses, as a server-side cursor in a transaction that is `READ ONLY` and rolled back at the end. It SHALL remove one trailing `;` and SHALL refuse a text that still contains `;`, with an error naming this rule. A statement PostgreSQL does not accept as a cursor query or that writes SHALL end as a tool error with PostgreSQL's message and SHALL NOT change the database. No answer SHALL contain database credentials.

#### Scenario: Query
- **WHEN** `sql_query` is called with `SELECT type, type_name FROM line_types ORDER BY type`
- **THEN** the answer holds the columns `type`, `type_name` and the rows of the table

#### Scenario: Statement that writes
- **WHEN** `sql_query` is called with `DELETE FROM line_types` or `UPDATE line_types SET type_name = 'x'`
- **THEN** the tool answers with an error and `line_types` is unchanged

#### Scenario: Second statement
- **WHEN** `sql_query` is called with `SELECT 1; DELETE FROM line_types`
- **THEN** the tool refuses it without sending anything to the database, and the error says a query must not contain a semicolon

#### Scenario: Writing function
- **WHEN** `sql_query` is called with a `SELECT` that calls `nextval` on a sequence of the project
- **THEN** the tool answers with PostgreSQL's read-only error and the sequence is unchanged

### Requirement: Limits of a query
A query SHALL be cancelled after a statement timeout of 15 s and SHALL wait at most 2 s for a lock. The answer SHALL hold at most `limit` rows (default 100, at most 1000) and SHALL say with `cut` whether more exist. A cell longer than 2000 characters SHALL be cut, and the answer SHALL name the columns that were cut.

#### Scenario: More rows than the limit
- **WHEN** a query that returns 5000 rows is called with `limit` 10
- **THEN** the answer holds 10 rows and `cut` is true

#### Scenario: Slow query
- **WHEN** `sql_query` is called with `SELECT pg_sleep(60)`
- **THEN** the tool answers with a timeout error after about 15 s and QGIS responds again

#### Scenario: Geometry column
- **WHEN** a query selects the geometry of a long line as it is stored
- **THEN** the cell is cut at 2000 characters and its column is listed in `cut_columns`

### Requirement: Version of a query
`sql_query` SHALL take an optional `version` (default: the loaded version). With a version, the tables of that version and of `public` SHALL be found without a schema prefix; without a loaded version only those of `public`. A version that does not exist SHALL be refused. The answer SHALL give the columns by name, the rows as arrays in column order, the row count, the version and whether a job is running.

#### Scenario: Version table without prefix
- **WHEN** version `v1` is loaded and `sql_query` is called with `SELECT count(*) FROM lines`
- **THEN** the answer is the number of lines of `v1`

#### Scenario: Two columns of one name
- **WHEN** a query joins two tables and returns the column `id` of both
- **THEN** both values are in each row and `columns` lists `id` twice

### Requirement: Query log
Every call of `sql_query` SHALL write one line to the QGIS message log "Districts" with the client's name, the project, the version, the statement (cut at 2000 characters) and the row count or the error. The log SHALL NOT contain values of the result.

#### Scenario: Logged query
- **WHEN** an MCP client runs a query that returns 12 rows
- **THEN** the message log "Districts" holds a line with the client's name, the statement and "12 rows", and no value of the result

#### Scenario: Refused query
- **WHEN** a query is refused or fails
- **THEN** the log line holds the statement and the error

### Requirement: Database structure
The tool `db_schema` (kind `read`) SHALL describe the project database without returning rows of its tables. Without arguments it SHALL list the schema `public` and the version schemas with their table counts, and the tables (name, table or view, row estimate) of `public` and of the loaded version. With `schema` it SHALL list the tables of that schema. With `table` it SHALL give the columns (name, type, nullable), the primary key, the foreign keys and, for a geometry column, its geometry type and SRID; a table that does not exist SHALL be an error that points to the list.

#### Scenario: Overview
- **WHEN** `db_schema` is called without arguments while version `v1` is loaded
- **THEN** the answer lists `public` and every version with its table count, and the tables of `public` and `v1`

#### Scenario: One table
- **WHEN** `db_schema` is called with `table` `lines` while `v1` is loaded
- **THEN** the answer holds the columns of `v1.lines` with their types, its primary key, and the geometry type and SRID of its geometry column

#### Scenario: Unknown table
- **WHEN** `db_schema` is called with a table that does not exist
- **THEN** the tool answers with an error that says to call `db_schema` without `table`

### Requirement: Guidance for free queries
The tool descriptions, the MCP server's instructions and the AI tab's system prompt SHALL tell the AI to use a fixed tool where one covers the question, to call `db_schema` before its first query, to select only the columns it needs, to aggregate result tables in SQL and not to select a geometry as it is stored. `project_state` SHALL report whether free database queries are switched on in the project.

#### Scenario: Switched off
- **WHEN** free database queries are off and the AI calls `project_state`
- **THEN** the answer says so, and the AI can tell the user where to switch them on
