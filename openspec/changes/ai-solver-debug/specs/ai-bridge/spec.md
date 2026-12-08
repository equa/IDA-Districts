## MODIFIED Requirements

### Requirement: Tool registry
All tools SHALL be registered in one list with name, description, JSON input schema and handler; the bridge SHALL answer the request `list_tools` from that list. No tool SHALL execute code passed by the client. Every tool SHALL leave the project database and the QGIS project unchanged, and every tool SHALL leave the project files unchanged, except a tool that starts a process or writes files: such a tool SHALL ask the user in QGIS before every start (`ToolContext.confirm`), whichever client called it, and SHALL neither write nor start anything without the user's yes. The only such tool is `solver_debug` (spec solver-diagnostics).

#### Scenario: Listing tools
- **WHEN** the client requests `list_tools`
- **THEN** it receives every registered tool with its description and input schema, and no tool for code execution

#### Scenario: Read only
- **WHEN** every tool except `solver_debug` is called once on a test version
- **THEN** the row counts and the files of the version are unchanged

#### Scenario: A starting tool asks first
- **WHEN** `solver_debug` is called and the user answers No in QGIS
- **THEN** the call returns the error "the user declined the debug run" and no file is written and no process started
