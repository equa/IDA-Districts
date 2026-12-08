## Context

IDA Districts writes the solver input `ida_lisp.ida`, the log `SCREEN.TXT` and the result files into its temp folder
`%TEMP%\idamod<n>`. A run started in QGIS uses the user's `%TEMP%`; a week of a period run gets its own TEMP
(`<run folder>\tmp`, `simulate_process.py`). The log starts with a header (solver version, command line, input file,
time, `* Source:` = the model folder, cut by IDA at 73 characters), then the step table (`NStepTot TIME|NSTP H ...`),
event lines naming the module (`in mod 66 Pipebundle_1905`) and, on a failure, the solver's message. The message texts
come from the solver library `idakrn.dll`. Its usage text documents the trace option: `L[/n]` writes the Jacobian
matrices and the state of the variables to `<input>L.TRC`, from time step n on.

QGIS versions: 3.44 and 4.2. The only Qt API is the confirmation (`QMessageBox.question` with scoped
`StandardButton`, as the chat tab already uses on both); the rest is files and processes.

## Goals / Non-Goals

**Goals:** the AI finds the solver's reason for a failure and the step and module it happened at, starts the debug
run after the user's yes (or gives the user the exact command), and reads the trace afterwards.

**Non-Goals:** changing the model; deleting old debug copies (the user removes `solver_debug`); a model-check rule
for solver messages (the run errors of `run_checks` stay as they are).

## Decisions

- **S1 The AI may start the debug run, after the user's yes in QGIS each time** (user decision 2026-12-03; it
  lifts the read-only rule of ai-mcp-connection T2 for this one tool). `solver_debug` asks with a dialog in QGIS
  (`ToolContext.confirm`), not in the client, so the chat tab and every MCP client go through the same question and no
  client can answer it. While the dialog is open, a second `solver_debug` call is refused (the dialog's event loop
  serves further bridge requests). The MCP call waits up to 600 s for the answer (`CALL_TIMEOUT_S`).
- **S1a A copy, in the background, with a limit.** The folder is copied to `<version>\solver_debug\idamod_<time>`
  (without old traces, IDA's autosave and footprint): the run neither overwrites the files of the run nor disturbs an
  IDA Districts still open on them. The solver runs as a process started from the main thread that returns at once;
  a timer stops it after the limit (default 30 min, at most 120). One debug run at a time per QGIS session. The
  solver's console output goes to `solver_debug.log` in the copy; `solver_log` on the copy reports state, exit code,
  trace size and the end of that log.
- **S2 Folders the tool lists itself.** The three tools accept only a folder from their own list
  (`%TEMP%\idamod*`, `<version>\**\idamod*`, which includes the debug copies), so a client cannot read or copy other
  files through them. `solver_log` defaults to the newest run of the version, not to a debug copy; `solver_trace`
  defaults to the folder with the newest trace.
- **S3 The run of the version by its header.** The newest folder whose `* Source:` path lies in the version folder
  (prefix match, also for the cut path) is the default; otherwise the newest folder, flagged `matches_version: false`.
- **S4 Categories from the solver's texts.** Patterns per category (boundary, boundary_file, connection, unconnected,
  singular, initial_values, newton, step_size, memory, model, license, system), each with a hint what to check. A
  repeated message is reported once; at most 40 findings.
- **S5 Suggested step.** The debug command uses the last step of the table minus 3, so the trace starts before the
  failure; `l/<step>` stays a placeholder when the log has no step.
- **S6 Size limits.** `SCREEN.TXT` is read from its end up to 20 MB; the trace is scanned line by line up to 20 MB with
  at most 500 matches.
- **S7 Guidance in the standing instructions.** The procedure is in the `instructions` of the MCP server, in the system
  prompt of the AI assistant tab and in the `guide` of `solver_log`, so it reaches every client without a wiki page.

## Risks / Trade-offs

- [The solver's message texts can change with an IDA version] → unknown texts still show in `tail`; the patterns are
  one list in `solver_log.py`.
- [`%TEMP%\idamod*` holds the last run of any project] → S3 marks a foreign run with `matches_version: false`.
- [A trace can take hundreds of MB per run, the copies stay] → the question names the size risk and the folder;
  the time limit bounds the trace.
- [The dialog blocks a client that waits] → the MCP call times out after 600 s with an error; the user can still
  answer later, the next call then starts or refuses.
- [The trace format is not documented] → the tool searches text and returns raw lines; it interprets nothing.
