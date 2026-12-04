## ADDED Requirements

### Requirement: Solver log
`solver_log(version, folder)` SHALL list the IDA folders with a `SCREEN.TXT` in the user's `%TEMP%\idamod*` and under the version folder (`**\idamod*`), newest first, each with its model folder from the log header (`* Source:`), whether it lies in the version folder (`matches_version`) and whether it is a debug copy. Without `folder` it SHALL read the newest run of the version that is not a debug copy, otherwise the newest folder. It SHALL return the header (solver, command line, input file, run time, source), whether the integration finished, the last step of the step table (step, time, step size), the module named last, the solver messages by category (license, boundary, boundary_file, connection, unconnected, singular, initial_values, newton, step_size, memory, model, system) each with its line, the following lines, the step before it and a hint, the end of the log, the debug command for that folder and the debugging procedure. A message repeated in the log SHALL be reported once.

#### Scenario: Connection error
- **WHEN** the SCREEN.TXT of the version's run contains "Two CausalOut variables connected: Sub_12.T Pipe_3.T" after step 601
- **THEN** `solver_log` returns a finding of category `connection` with that text, `step_before` 601 and a hint

#### Scenario: Another project's run in %TEMP%
- **WHEN** the newest SCREEN.TXT in %TEMP% comes from another project and an older one from the version
- **THEN** `solver_log` reads the version's run and lists the other with `matches_version` false

#### Scenario: Only listed folders
- **WHEN** `folder` names a path that is not in the list
- **THEN** the tool returns an error and reads nothing

### Requirement: Debug run
`solver_debug(version, folder, step, timeout_min)` SHALL ask the user in QGIS with the folder, the step, the target folder and the time limit, and only after the yes SHALL copy the IDA folder (without old traces, IDA's autosave and footprint) to `<version>\solver_debug\idamod_<time>` and start `IDASolver i=ida_lisp l/<step>` in the copy in the background, returning at once. The default step SHALL be three steps before the last step of SCREEN.TXT; the time limit SHALL default to 30 minutes, at most 120, after which the run is stopped. Only one debug run SHALL run at a time, and only one question SHALL be open at a time. `solver_log` on the copy SHALL report the run's state (`running`, `finished`, `failed`, `timed_out`), exit code, trace size and the end of its console log.

#### Scenario: The user agrees
- **WHEN** the user answers Yes to the question for a run whose last step is 601
- **THEN** a copy in `<version>\solver_debug` exists, the solver runs there with `l/598`, and the call returns the copy's folder

#### Scenario: Declined
- **WHEN** the user answers No
- **THEN** the call returns an error and no copy exists and no process was started

#### Scenario: Time limit
- **WHEN** the debug run is still going after its time limit
- **THEN** it is stopped and `solver_log` on the copy reports `timed_out`

### Requirement: Trace search
`solver_trace(version, folder, pattern, limit, context)` SHALL search the trace `ida_lispL.TRC` (or `ida_lisp.TRC`) of a listed folder, by default the folder with the newest trace, for lines matching a case-insensitive regular expression, with up to 10 context lines before and after, at most 500 matches, scanning at most 20 MB; without a pattern it SHALL return the end of the trace. Without a trace it SHALL return an error naming the debug command.

#### Scenario: Component in the trace
- **WHEN** the trace contains "Pipebundle_1905 M NaN" and the pattern is `pipebundle_1905`
- **THEN** the match is returned with its line number and context lines

### Requirement: Debugging guidance
The MCP server's `instructions`, the system prompt of the AI assistant tab and the result of `solver_log` SHALL describe the procedure: read `solver_log`, start `solver_debug` (or give the user the command), follow the run with `solver_log` on the copy, search the trace with `solver_trace`, and map component names back to the features of the version.

#### Scenario: A new client
- **WHEN** an MCP client initializes the connection
- **THEN** the instructions name solver_log, solver_debug and solver_trace
