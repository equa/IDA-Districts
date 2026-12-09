## Context

The tool registry (`districts/mcp/tools.py`) serves the AI tab and the MCP bridge; every call runs in the QGIS main
thread and passes `checkPermission` (provider allowed, tool not switched off in `public.ai_settings.disabled_tools`).
`solver_debug` (change ai-solver-debug) set the pattern for a tool that acts: a question in QGIS
(`ToolContext.confirm`) before every start, a background process, a status read by another tool.

The jobs of the core chain are dialog-driven: `pipeLayingAlgorithm` → `dlg_pipeLayingAlgorithm.execute()`,
`generateNetworkTopology` → `window_topology`, `pipeSizing` → `dlg_pipeSizing`, `buildModel(dlg, plugin)`,
`runModel(dlg, plugin_dir, config)`, `loadResults(dlg, plugin)`. Each runs its work in a worker or process and
reports in the dialog (`run_result`, status bar); `test_workflow.py` drives them the same way.

QGIS versions: 3.44 and 4.2. Qt APIs touched: a `QMessageBox` with three custom buttons (`addButton` with scoped
`ButtonRole`), a `QCheckBox`, disabled `QListWidgetItem`s; all exist on Qt5 and Qt6 with scoped enums.

## Goals / Non-Goals

**Goals:** the AI runs the core chain on a version after the user's yes per job, optionally on a copy, follows it with
`job_status`, and continues with the version the job ran in; a per-project switch blocks all of this.

**Non-Goals:** edits of features, attributes or parameters (stage 2); cost optimization, sensitivity, periods,
statics; creating, deleting, importing or exporting versions or projects (beyond the copy of J3); deleting the copies.

## Decisions

- **J1 Tool kinds** (T1). `@tool(..., kind='read'|'writes')`, default `read`. `listTools` gives it as MCP's standard
  annotation `readOnlyHint`, so clients and the snapshot see it, and clients that confirm writing tools themselves do so. `solver_debug` and the job tools are `writes`.
- **J2 "Read only" per project** (T2). `public.ai_settings.read_only boolean NOT NULL DEFAULT true`; `upgrade.py`
  adds it to an old table (`ALTER TABLE … ADD COLUMN IF NOT EXISTS`), so every old project starts read-only, as today
  except `solver_debug`, which an old project now also blocks until the box is unchecked. `checkPermission` refuses a
  `writes` tool while it is on, for every client, with "read only is on in this project". The checkbox sits in the
  tab's first row; changing it saves at once (`saveAiSettings`, with `changed_by`/`changed_at`), only when the
  project allows the assistant. While it is on, the Permission dialog shows `writes` tools disabled, and the tab's
  status line says "read only".
- **J3 Question with a copy** (T4, T5). `ToolContext.ask(text, choices)` generalises `confirm`: "Run", "Run on a copy",
  "Cancel"; one question at a time (the `DEBUG_ASKING` guard becomes a general one). The text names the job, the
  version and what it overwrites, counted before asking (e.g. lines with a diameter for sizing, result tables for a
  simulation or load). "Run on a copy" creates `<version>_ai<k>` (lowest free k) with
  `createChildVersion` in a background task and loads it as the cost optimization does (`onVersionCreated`), then
  starts the job there; the job's first state is `copying`, and the result names the version. A copy failing to be
  created or loaded ends the job as `failed`; nothing runs. (Not `treeItem_saveAs`: it reads the save-as dialog.)
- **J4 Jobs through their dialogs** (T3). `mcp/jobs.py` opens the job's dialog as its button does, sets the options
  the tool takes, and starts it with the dialog's own start function, exactly as `test_workflow.py` does; options the
  tool does not take keep the dialog's last-used values. The dialog stays visible, so the user sees the progress and
  can stop it there. Tool arguments are kept small: network models and submodels (build, simulate, load), the
  network kind and customer template (laying), the cleanup switches (topology); sizing uses the circuits the dialog
  remembers, which `circuits` can override (J7). Laying, topology and sizing compute into temp tables and save with
  the dialog's own save function in the same job: the question before it is the consent to overwrite. No second code
  path for the work itself.
- **J7 Remembered circuits** (user decision 2026-12-04). The sizing dialog's circuits (supply and return carrier,
  their temperatures, load column) start empty today. They are saved at each start to
  `versions/<version>/pipe_sizing.json` and restored when the dialog opens; a carrier or column that no longer exists
  is left empty. `run_pipe_sizing` uses them; its argument `circuits` replaces them; without either it refuses.
- **J5 Background with `job_status`** (T6). A job tool returns `{job, version, job_kind}` at once. `job_status(job)` (read)
  returns `running`/`finished`/`failed`/`stopped`, the dialog's messages and log since the start, and at the end the
  job's result (counts of lines, sized diameters, build log, simulation state with `solver_log`'s hint on failure,
  loaded tables). One job at a time (a second call is refused while one runs or a question is open); `stop_job` is not
  a tool: the user stops in the dialog or with the tab's Stop button.
- **J6 Guidance.** Instructions and system prompt: check `read_only` via `project_info`; propose the job and wait for
  the user in QGIS; after a failure `solver_log` before anything else; never repeat a declined job unasked.

## Risks / Trade-offs

- [The job dialogs change, the tools break silently] → `test_ai_jobs.py` drives every job tool on the test DB (e2e;
  simulation with `ida`), so a renamed widget fails CI.
- [A quick "Run" overwrites hand-set diameters] → the question names what it overwrites and offers the copy; old
  projects start read-only.
- [The user works in QGIS while a job runs] → same as with the buttons today; the job's dialog is the one the user
  would use, and loading another version is refused while a job runs.
- [Copies pile up] → named `<version>_ai<k>`, visible in the version tree; the user deletes them (non-goal).
