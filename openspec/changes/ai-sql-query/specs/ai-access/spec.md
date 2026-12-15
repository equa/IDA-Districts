## ADDED Requirements

### Requirement: Free database queries per project
`public.ai_settings` SHALL have the column `sql_query` (false by default); `upgrade.py` SHALL add it with false to the table of an old project at the next version load. The AI tab SHALL show a checkbox "Free database queries" beside "Read only" with the project's value; its tooltip SHALL say that any table of the project database can then be sent to the allowed AI provider. Changing it SHALL save at once with `changed_by` and `changed_at`, and SHALL be possible only in a project that allows the assistant. While it is off, the tools `sql_query` and `db_schema` SHALL NOT be offered to the AI of the tab, SHALL be refused for the tab and the bridge alike with an error that names the switch, and SHALL be shown disabled in the Permission dialog. (An MCP client reads the fixed tool list once at its start, as for every tool; it learns of the switch from the refusal and from `project_state`.) While it is on, the provider permission and the list of switched-off tools SHALL still apply to them, and the tab's status line SHALL name it. The switch SHALL be independent of "Read only".

#### Scenario: Old project
- **WHEN** a version of a project whose `ai_settings` has no `sql_query` is loaded
- **THEN** the column exists with false, the checkbox is unchecked and the tab offers the AI neither `sql_query` nor `db_schema`

#### Scenario: Call while off
- **WHEN** an MCP client calls `sql_query` in a project where the switch is off
- **THEN** the call is refused without a database query of the tool, and the error says free database queries are switched off and where the user can switch them on

#### Scenario: Switched on by a colleague
- **WHEN** one user checks "Free database queries" in a project
- **THEN** another user of the same project database sees it checked, with the name of the user who changed it, and the tab offers the AI both tools

#### Scenario: Read only stays on
- **WHEN** "Free database queries" is on and "Read only" is on
- **THEN** `sql_query` and `db_schema` are allowed and the tools of kind `writes` are refused

#### Scenario: Provider not allowed
- **WHEN** the switch is on and a client of a provider the project does not allow calls `sql_query`
- **THEN** the call is refused as for every other tool

### Requirement: Warning for a superuser login
When "Free database queries" is checked and the database login of the user is a superuser, the plugin SHALL ask before saving, naming that a query of such a login can read files of the database server, read password hashes and end other sessions, and recommending a login without superuser rights. The switch SHALL be saved only on "Yes"; otherwise the checkbox SHALL return to unchecked. A login without superuser rights SHALL NOT be asked. Unchecking SHALL never ask.

#### Scenario: Superuser declines
- **WHEN** a user connected as a superuser checks the box and answers "No"
- **THEN** the box is unchecked again and `sql_query` in `public.ai_settings` stays false

#### Scenario: Superuser accepts
- **WHEN** a user connected as a superuser checks the box and answers "Yes"
- **THEN** the switch is saved as on

#### Scenario: Normal login
- **WHEN** a user connected with a login without superuser rights checks the box
- **THEN** the switch is saved without a question
