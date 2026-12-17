## ADDED Requirements

### Requirement: Job tools
The registry SHALL offer the tools `run_pipe_laying`, `run_topology`, `run_pipe_sizing`, `build_model`, `run_simulation` and `load_results`, of kind `writes`. Each SHALL open the dialog its button opens, set only the options the tool takes (network kind and customer template for laying; the cleanup switches for topology; network models and submodels for build, simulation and load), keep the dialog's last-used values for every other option, and start the job with the dialog's own start function, with the dialog visible. `run_pipe_sizing` SHALL use the circuits the sizing dialog remembers, replaced by its argument `circuits` when given, and SHALL return an error without either. Laying, topology and sizing SHALL save their results with the dialog's own save function in the same job.

#### Scenario: Build through the dialog
- **WHEN** `build_model` is called with network model 1 and submodel 1 and the user answers "Run"
- **THEN** the dialog "Build network model" is open with these items checked and the build runs as from its button

#### Scenario: Sizing without circuits
- **WHEN** `run_pipe_sizing` is called without `circuits` in a version whose sizing dialog remembers none
- **THEN** the call returns an error naming the missing circuits, no question is asked and no diameter changes

### Requirement: Remembered circuits of the pipe sizing
The pipe sizing dialog SHALL save its circuits (supply and return carrier, their temperatures, load column) to `versions/<version>/pipe_sizing.json` at each start and SHALL restore them when it opens; a carrier or column that no longer exists SHALL be left empty.

#### Scenario: Reopened dialog
- **WHEN** the user starts a sizing with one circuit 70/40 °C on `load_w` and opens the dialog again
- **THEN** the table has that circuit

### Requirement: Question before every job
Before every job the tool SHALL ask the user in QGIS, whichever client called it, with the job, the version and what the job overwrites (counted before asking), and the buttons "Run", "Run on a copy" and "Cancel". Only one question SHALL be open at a time. "Cancel" SHALL return the error "the user declined the job" and change nothing.

#### Scenario: Declined
- **WHEN** the user answers "Cancel" to `run_pipe_sizing`
- **THEN** the call returns the error and the diameters, tables and files of the version are unchanged

#### Scenario: What is overwritten
- **WHEN** `run_pipe_sizing` is called in a version with 412 lines that have a diameter
- **THEN** the question names the version and the 412 diameters it replaces

### Requirement: Run on a copy
"Run on a copy" SHALL save the version as `<version>_ai<k>` (the lowest free k) with the existing save-as, load it, and run the job there; the tool result SHALL name the version the job runs in. When the copy cannot be saved or loaded, the call SHALL return an error and no job SHALL start.

#### Scenario: Copy chosen
- **WHEN** the user answers "Run on a copy" to `run_pipe_sizing` in version `base`
- **THEN** version `base_ai1` exists and is loaded, the sizing runs in it, the diameters of `base` are unchanged, and the result names `base_ai1`

### Requirement: Jobs in the background
A job tool SHALL return at once with `{job, version, job_kind}`. The read tool `job_status(job)` SHALL return the state `running`, `finished`, `failed` or `stopped`, the job's messages since its start and, at the end, its result (for a failed simulation with the hint of `solver_log`). Only one job SHALL run at a time: a job tool called while a job runs or a question is open SHALL return an error. While a job runs, the AI tab SHALL show it with a Stop button, and loading another version SHALL be refused.

#### Scenario: Status of a running and a finished job
- **WHEN** `build_model` has started and `job_status` is called before and after the build ends
- **THEN** the first answer is `running` and the second `finished` with the build's messages

#### Scenario: Second job refused
- **WHEN** `run_simulation` is called while a build runs
- **THEN** the call returns an error naming the running job and no question is asked

#### Scenario: Stopped by the user
- **WHEN** the user presses Stop in the AI tab while a simulation runs
- **THEN** the simulation is stopped and `job_status` returns `stopped`

### Requirement: Job guidance
The MCP server's `instructions` and the AI tab's system prompt SHALL say that the job tools need "Read only" off and the user's answer in QGIS, that `job_status` follows every job, that a failed simulation is read with `solver_log` first, and that a declined job is not repeated unasked.

#### Scenario: A new client
- **WHEN** an MCP client initializes the connection
- **THEN** the instructions name the job tools, `job_status` and the "Read only" setting
