## MODIFIED Requirements

### Requirement: Tool registry
All tools SHALL be registered in one list with name, description, kind (`read` or `writes`), JSON input schema and handler; the bridge SHALL answer the request `list_tools` from that list, with the kind of each tool as MCP's tool annotation `readOnlyHint` (true for `read`). No tool SHALL execute code passed by the client. A tool of kind `read` SHALL leave the project database, the project files and the QGIS project unchanged. A tool of kind `writes` SHALL ask the user in QGIS before every start (`ToolContext.ask`), whichever client called it, and SHALL neither write nor start anything without the user's yes. The tools of kind `writes` are `solver_debug` (spec solver-diagnostics) and the job tools (spec ai-jobs).

#### Scenario: Listing tools
- **WHEN** the client requests `list_tools`
- **THEN** it receives every registered tool with its description, input schema and `readOnlyHint` (false for `solver_debug`), and no tool for code execution

#### Scenario: Read only
- **WHEN** every tool of kind `read` is called once on a test version
- **THEN** the row counts and the files of the version are unchanged

#### Scenario: A starting tool asks first
- **WHEN** `solver_debug` is called and the user answers No in QGIS
- **THEN** the call returns the error "the user declined the debug run" and no file is written and no process started

### Requirement: Project permission
The bridge SHALL run a tool only when the project allows it (OpenSpec change ai-chat-panel, `public.ai_settings`): in a project that does not allow the AI assistant every tool except `search_help` and `read_help_page` SHALL answer with an error saying so, in an allowed project a switched-off tool SHALL answer that it is switched off, and while the project's "Read only" is on every tool of kind `writes` SHALL answer "read only is on in this project" without asking the user.

#### Scenario: Project not allowed
- **WHEN** an MCP client calls `run_checks` in a project whose AI assistant is not allowed
- **THEN** the answer is an error naming the project and the tab AI assistant, and no check runs

#### Scenario: Read only on
- **WHEN** an MCP client calls `build_model` in an allowed project with "Read only" on
- **THEN** the answer is the error "read only is on in this project", no question is asked and nothing is built
