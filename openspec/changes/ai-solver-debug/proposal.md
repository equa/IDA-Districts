## Why

When an IDA Districts simulation fails or behaves numerically oddly, the AI connection only sees the run errors of
`result.json` and the end of `runner.log` (`run_log`). The solver's own messages are in `SCREEN.TXT` in IDA's temp
folder: boundary values that do not match the variables they drive, wrong connections (two outputs on one input, a
loop of algebraic signals), a singular matrix, failed initial values, a collapsed step size. The solver can also trace a
step in detail: `IDASolver i=ida_lisp l/<step>`, started in IDA's folder of the run, writes the Jacobian and the state
of all variables into `ida_lispL.TRC`. Neither the procedure nor these files are known to the AI today, so it cannot
help with numerical problems. Request of 2026-12-03; the user decided that the AI may start the debug run when the
user agrees in QGIS before each start.

## What Changes

- **`solver_log`** (new read-only tool): lists the IDA folders with a `SCREEN.TXT` (`%TEMP%\idamod*` for runs started
  in QGIS, `<version>\**\tmp\idamod*` for the weeks of a period run), picks the newest run of the version (the model
  folder in the log header), and returns the header, the solver messages by category with a hint each, the last step
  and module before the end, the end of the log, and the debug command with its procedure.
- **`solver_trace`** (new read-only tool): searches `ida_lispL.TRC` of such a folder for a component or variable name
  (regular expression) with context lines; without a pattern, the end of the trace. Large traces are scanned up to a
  limit.
- **`solver_debug`** (new tool, the first that starts a process): copies the IDA folder of a run to
  `<version>\solver_debug\idamod_<time>` and starts `IDASolver i=ida_lisp l/<step>` there in the background, with a time
  limit, one run at a time. It asks the user in QGIS before every start, whichever client called it; without the yes
  nothing is copied or started. `solver_log` on the copy shows the state of the run.
- **Standing guidance**: the MCP server's `instructions` and the system prompt of the AI assistant tab name the
  procedure: `solver_log` first, then `solver_debug` (or the command for the user), then `solver_trace`.
- `solver_log` and `solver_trace` only read files of IDA folders they list themselves.

## Capabilities

### New Capabilities
- `solver-diagnostics`: solver output, the debug run and its procedure for the AI connection (`solver_log`,
  `solver_debug`, `solver_trace`, the guidance).

### Modified Capabilities
- `ai-bridge`: the tool registry allows a tool that starts a process or writes files, when it asks the user in QGIS
  before every start.

## Impact

- New `districts/utility_functions/solver_log.py` (no QGIS or DB: parsing, folders, the copy and the background run),
  three tools and `ToolContext.confirm` in `districts/mcp/tools.py`, `tools_snapshot.json`, the instructions in
  `districts/mcp/server.py`, the system prompt in `districts/ai/conversation.py`.
- Tests: `districts/test/test_solver_log.py` (no DB, no IDA; a stand-in script for the solver).
- Docs: README.md (AI connection), CLAUDE.md (AI connection).
- One new user text (the confirmation), with its German translation.
- No DB schema change.
