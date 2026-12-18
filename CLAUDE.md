# CLAUDE.md

Instructions for an agent in this repository. Its users may be new to git:
say what each git command does before you run it.

## What it is

- The QGIS plugin **Districts Modeler** (`districts/`, `metadata.txt`) for
  district energy systems: projects and versions in PostgreSQL/PostGIS, pipe
  laying, network topology, pipe sizing, result maps, and the coupling to IDA
  Districts simulations. It runs on QGIS 3.44 and 4.2.
- The repository root stands in for a QGIS `python/plugins` folder: CI checks
  it out into `profile/python/plugins`, and the plugin finds its own files
  through `qgisSettingsDirPath()` + `python/plugins/districts`. Locally,
  `districts` in the QGIS profile's plugin folder is a junction to
  `districts/` here; never uninstall or update the plugin from QGIS's Plugin
  Manager, that deletes the repository's folder.
- `openspec/`, `.claude/`, `package.json` and `node_modules/` sit at the root,
  outside `districts/`: QGIS never loads them.
- Requested outputs, the IDA templates and the network pump list
  (`networkPumps.json`, from `utility_functions/template_graph.py` and
  `network_pumps.py`) live per project, not per version: outputs are written
  into the project's templates. Pump types and their power variable: the
  table `template_graph.PUMP_TYPES` (NMF `PPUMP`, Modelica `|Pel|`; change
  modelica-pump-detection); a type with "pump" outside it gives the warning
  `unknown_pump`; the installed IDA library is never read.
- Cost data: pipe columns and the economic scenario tables
  (`utility_functions/economic_data.py`, created by `upgrade.py` at every
  version load), electricity profiles in `<project>\prices\`; the evaluation
  is `network_economics.py` (with `economics.py`, `pipe_losses.py`). Change
  economic-scenario-ui: `economic_scenarios_dialog.py` (dropdown, form, tabs of
  `ScenarioTable`, which saves row by row for one scenario; never the generic
  table dialog, whose save empties the table), the active scenario
  (`economic_scenarios.active`, `activeScenario`), the component costs per
  type (`public.component_costs` with validity range, price year, scope,
  source, licence; breakpoints in `component_cost_points`, interpolated
  log-log without extrapolation: `specificCost`, `componentCost`,
  `outsideRange`; examples from CC BY data, see README "Data sources"), new
  scenarios from `createScenario`. Change component-costs: the costed components
  per project in `components.json` (`utility_functions/component_list.py`:
  detection from the templates, parameters incl. a heat pump's model resource
  and IDA's `dbdata.lsp`, formula parser without eval, sizes per feature with
  the parameter mapping `public.model_parms` over the template values; dialog
  `component_list_dialog.py`), the items per entry with their cost per feature
  (`component_costs.py`, overrides in `public.component_cost_overrides`), in
  `evaluateVersion`, `stagesNpv` (stage rules), the start check and both
  reports. The pumps stay one item over their total peak power.
- Energy use (change plant-energy-costs): the components of the plant and
  customer templates that buy energy, per project in `energyUse.json`
  (`utility_functions/energy_use.py`, dialog `energy_use_dialog.py`), written
  as outputs `energy_ep`/`energy_c` into the templates and loaded into
  `energy_plant_s_energy`/`customer_s_energy`. With these results the NPV
  holds the energy costs per carrier (`network_energy.py`) instead of the
  priced pipe losses; the marginal plant prices a pipe loss.
- Stages (change network-stages): the cost optimization's table 'Stages'
  (`utility_functions/stage_table.py`) lists child versions with their start
  year; `network_stages.py` checks the chain and sums the NPV by stage years
  (`economics.stagedNetPresentValue`); the run simulates every stage per
  iteration (`config['versionName']` switched per stage) and
  `cost_model.stagedStep` sizes a line for all stages it exists in.
- Pipe series: `public.pipe_series` (keyed by the text of `pipes.series`) and
  `pipe_series_pressure_ratings`, created by `upgrade.py`
  (`db.ensurePipeSeriesTables`). The flexible isoplus catalogue of the
  templates is generated from `test/flexible_pipe_catalog.py`;
  `test_flexible_pipe_catalog.py` checks that the template rows match it.
- Ground collectors (change ground-collector-model; change 2
  ground-collector-routes brings them into the routes): pure functions in
  `utility_functions/` without QGIS or DB: `ground_collector_contract.py`
  (Modelica parameter contract, `CONTRACT_VERSION`),
  `ground_collector_geometry.py` (generic geometry, presets),
  `ground_climate.py` (sky and sun as IDA's `climate.nmf`),
  `ground_reference.py` (2D reference, its linear system and frequency
  response), `ground_rc.py` (six-node frequency fit `FIT_VERSION`, ground
  model, start state). A change of the model or the
  fit needs new validation cases: `python -m
  districts.test.make_ground_collector_cases` (needs KALMAR.PRN of IDA 5.2,
  about 15 minutes); `test_ground_collector_cases.py` fails otherwise.
- Ground collector routes (change ground-collector-routes):
  `utility_functions/ground_collectors.py` (`public.ground_collectors`, each
  type a `line_types` row through `ground_collector_id`; fit and start states
  cached in its `fits`; costs, results, export/import), dialog
  `ground_collectors_dialog.py` (saves row by row: the generic table dialog's
  `TRUNCATE … CASCADE` would empty `line_types`). The build
  (`invoke_network.collectorModels`, `pipeTerminal`) needs GroundCollector with
  `contractVersion` = `CONTRACT_VERSION` in the IDA installation; sizing and
  the cost optimization skip collector lines (`notCollector`). IDA's package
  folders: `lib/Components/<Base>/<Nmf|Mo|For>` (e.g. `Hydro/Nmf`,
  `Districts/Mo` with GroundCollector), older installations the flat
  `HydroNmf`, `DistrictsMo`, `GroundMo`. The plugin writes the old names;
  `files.writeToFile` (and its siblings) rewrite them for an installation of
  the new layout (`utility_functions/ida_layout.py`), which also finds the
  `.eo` with GroundCollector.
- Statics model (change statics-model): `utility_functions/statics_model.py`
  (bend rules, pure functions), `statics_db.py` (version tables
  `statics_model_*`, overrides `statics_points`/`statics_sections`, build,
  fingerprint, `modelState`), `statics_layers.py` (layer group);
  parameters in `public.statics_parameters`. Tables created by `upgrade.py`;
  the SQL in `statics_db` must equal `DB_versionTablesDefault.txt`
  (`test_statics_model.py` checks it). Code that uses the model refuses one
  that is not current.
- Statics solver (change statics-steel-solver): `utility_functions/statics_fe.py`
  (mesh, beam elements, soil springs, Newton solver; numpy/scipy only),
  `statics_checks.py` (parameters with their source, loads, laying methods,
  checks, pads), `statics_catalog.py` (isoplus tables, cited by page),
  `statics_solve_db.py` (inputs, parts, result tables `statics_result_*`,
  `resultState`), `statics_task.py` (QgsTask on a connection opened in the
  main thread). A limit gives a verdict only when its source is not "to be
  confirmed"; the isoplus PDF is not committed, tests cite its pages.
  Change statics-en13941: soil, steel, Annex C factors, three runs (Table 9
  factors) and limit states follow EN 13941-1:2019+A1:2021 (licensed PDF, not
  committed; sources cite clause and page); A1 takes no temperature (7.2.2.2),
  pads follow the PUR compressive stress (7.3.1).
  Change statics-fatigue: B1 in `utility_functions/statics_fatigue.py` (rainflow,
  eq. 70, Table 14 floor by line type, S-N curves, Miner; pure functions);
  cycles from `line_s_temp$` (period weeks weighted by `periods.json`, passed
  to the task by the main thread); section override `project_class` raises
  γ_fat; fatigue columns in `statics_result_elements`.
  Change statics-result-layers: group "Statics results" of PostgreSQL query
  layers (`utility_functions/statics_result_layers.py`; SQL of the envelope and
  step views and the dialog lists in `statics_solve_db`, no DB objects), dialog
  `statics_results_dialog.py` (button `btn_statics_results`).
  Progress window `statics_progress_dialog.py` (signal `StaticsTask.stageChanged`); report
  `utility_functions/statics_report.py` (`writeReport` kind `statics`); labels of the codes (`ruleLabel`,
  `verdictLabel`) in `statics_solve_db`, layer aliases and value maps in `statics_result_layers.translateFields`.
  Change statics-plastic-flexible: flexible and plastic pipes without FE in
  `utility_functions/statics_flexible.py` (pure functions: temperature hours,
  pressure ratings as permissible times, Miner, friction-limited stress, transitions);
  `statics_solve_db.flexibleChecks` after the steel run, table `statics_result_flexible`;
  isoplus chapter 3 (not committed) cited as `statics_catalog.FLEX`.
  Change statics-assumptions: project choices stored as numbers like `tee_type` (`laying_method`, `fatigue_operation`,
  `building_ends`; helpers `projectLayingMethod`, `continuousOperation`, `endHeld` in `statics_checks`); a building end
  is a model node of kind `end` on a line of `customer_connections`/`energy_plant_connections` (marked in `readInputs`,
  the model tables do not know it); point kind `free_end` (the kind check of old versions is replaced by
  `_widenPointKinds`); `ssd.runAssumptions` feeds the start window; a template's `staticsParameters.json` is applied by
  `sdb.applyTemplateParameters` in `WorkerImportProject` only for a new project, never copied into the project.
- Climate macro (change climate-macro-build): generated by `utility_functions/climate_macro.py` (`climateColumns`:
  header by name or the IDA layout; `writeClimateMacro`, no Qt/DB), written by `ida_resources.updateClimateTemplate`
  into the project's `climate\climate` and every template folder at each network build, the climate dialog and before
  a template opens; networks and the supervisory model copy the project's macro. No climate macro files are shipped;
  names read elsewhere (`climate_processor`, `vel`, `ISolar`, `TGround`, `TDuct`, `IGlob`, `albedo`) must stay.
  A stored climate path that names the climate folder of another IDA installation directory (the IDA samples hold the
  default one) is replaced at every version load (`upgrade.useInstalledClimateFile`, `installedClimateFile`) by the
  file of `<pathDistricts>\climate`, only when the stored file is missing and the installed one exists.
- IDA Districts version of the built files: `ida_layout.DISTRICTS_VERSION` (1.09001), written as `:APP (DISTRICTS :VER
  1.09001)` through `getIDADistrictsVersion` / `districtsVersion`; the shipped template files keep the version they were
  saved with.
- Plant supply KPIs (change result-ui-fixes): the plant sensor `Qsup_ep` in `outputs.py` has the gain -1 of the heat
  balance (IDA: heat into the network positive), so `Qsup_heat_ep` is heat fed in and `Qsup_cold_ep` heat taken out;
  `versions/<version>/kpi_convention.json` (`writeKpiConvention`/`loadKpiConvention`, files.py) marks the build, and
  `reports.plantKpiNotes` warns for a build without it. Customer KPIs count demand (heat out of the network) positive.
- Measurement import (change measurement-import-fixes): `utility_functions/measurement_prn.py` (pure: header rule,
  `readPrn`, `normaliseName`, `aliasProblems`, `interpolationHours`), `measurement_import.py` (worker
  `WorkerImportMeasurements`: own connection with autocommit off, all files checked before one transaction; a table
  without the column `$<name>` is re-created only with "delete existing data"; index `(fid, time)`, ids from the
  sequence), `ida_rv.importSettings`/`importMeasurementData` and the dialog `ImportMeasuremntsDialog`.
- Representative periods (`representative_periods.py`, `utility_functions/periods.py`):
  a period run keeps the result tables of each week as `<table>_period<k>`
  and writes `versions/<version>/periods.json`; the economic evaluation
  uses them when the results do not cover a full year.
- Cost optimization (`cost_optimization.py`, `utility_functions/cost_model.py`,
  `cost_model_data.py`, `penalties.py`, `required_load.py`): iteration files
  `versions/<version>/cost_optimization_iter<k>.json`, required-load columns
  in `<project>\requiredLoads.json`. `test_cost_optimization_annual.py` runs
  only with `DISTRICTS_TEST_ANNUAL=1` (hours); the full-mode sensitivity test only with
  `DISTRICTS_TEST_SENSITIVITY_FULL=1` (about 20 min).
- NPV of a version (change version-npv): `version_npv_dialog.py` (results tab, button `btn_versionNpv`) calls
  `cost_optimization.versionNpvRow`; the run and the dialog share `evaluateResults`, `penaltySplit` and `stagedNpv`.
  Result in `versions/<version>/version_npv.json`; report `iteration_report.versionNpvReport` (`writeReport` kind `npv`).
- Version comparison (change version-comparison): `utility_functions/version_comparison.py` (no Qt: ancestor chain,
  line pieces cut against the buffers of older lines of the same `network`, a buffer counting only where the old line
  runs along the piece, points matched by distance, removed/changed elements, result differences of one pair,
  `generationTable` with `versionNpvRow` per version, `chainComparison` for the MCP tool `compare_version_chain`),
  `version_comparison_dialog.py` (button `btn_compareVersions`, memory layers in the group "Version comparison",
  `npvInputs`), report kind `comparison` (`iteration_report.comparisonReport`, the last run kept in memory). The pipe
  diameter style's parent comparison uses `parentDiameterSql` (geometry, not id). `network_stages.lineMatches` is a
  different, stricter rule (stage lines may only be split) and stays separate.
- Sensitivity analysis (change cost-sensitivity): `utility_functions/sensitivity.py` (parameter rows,
  variant designs, `applyOverrides`: a variant's values on a copy of the scenario, passed to `evaluateVersion` /
  `buildModel` as data or as run parameter `overrides`; the estimate per variant; statistics; result file
  `versions/<version>/sensitivity.json`), `sensitivity_plots.py`, the section, tab and run in
  `sensitivity_widget.py`; a full variant runs as a cost optimization into `<version>_s<k>`. Validation of an estimate
  (change sensitivity-validation): the estimate saves each variant's `steps`; "Validate…" runs a cost optimization with
  `max_iter = 0` and `start_steps` (written by `cost_optimization.applySteps`) into `<version>_v<k>`; `validationResult`,
  `validationLimits` (`CostModel.limitLines`) and `validationPlot` compare it with the forecast.
- Plant concepts (change plant-concepts): `utility_functions/feature_boundaries.py` (boundary source of a connection:
  columns `boundary_*` of `public.connections` by `upgrade.py`, dialog `boundary_sources_dialog.py`; an invoked wrapper's
  `PMT2mux` bound to a SOURCE-FILE of a generated `.prn` instead of its constant, a run's mass flow with the opposite
  sign), `utility_functions/plant_concepts.py` (`versions/<version>/plant_concepts.json`, layout check, standalone runs in
  `versions/<version>/plant_concepts/`, deviation check, crossing with the variants, `feature_parameters.json` of a
  validation version, which `invokeOneFeature` merges), `plant_concepts_dialog.py`, the section and run in
  `sensitivity_widget.py`; `evaluateVersion(..., concept=)` swaps the plants' components and energy.
- AI connection (change ai-mcp-connection): `districts/mcp/` holds the bridge in QGIS (`bridge.py`, opt-in
  menu action, `districts_mcp.json` with port and token in the QGIS profile), the tool registry
  (`tools.py`, each read tool on a rolled-back transaction), the guidance (`guidance.py`, `wiki_map.json`: workflow
  step → wiki pages of the XWiki space IDA_Districts → rules) and the stand-alone MCP server (`server.py`,
  standard library only, never imported by the plugin; `tools_snapshot.json` must equal the registry, see
  `test_mcp_server.py`). Rules: `utility_functions/model_checks.py`; key figures shared with the network report:
  `utility_functions/version_kpis.py`. Marker `online` reads the public wiki.
- Solver debugging (change ai-solver-debug): `utility_functions/solver_log.py` (SCREEN.TXT of `%TEMP%\idamod*` and
  `<version>\**\idamod*`, message categories, the trace `ida_lispL.TRC`, the debug run `IDASolver i=ida_lisp
  l/<step>` on a copy in `<version>\solver_debug\` as a background process); tools `solver_log`, `solver_trace`,
  `solver_debug` (kind `writes`).
- AI jobs (change ai-modelling-jobs): `@tool(..., kind='read'|'writes')` (MCP annotation `readOnlyHint`); a
  `writes` tool is refused while `public.ai_settings.read_only` is on (default true, checkbox in the AI tab,
  `access.saveReadOnly`) and asks in QGIS before every start (`ToolContext.confirm` / `ask`, one question at a time:
  `tools.asking`). `districts/mcp/jobs.py`: job kinds `run_pipe_laying`, `run_topology`, `run_pipe_sizing`,
  `build_model`, `run_simulation`, `load_results`, each through its button's dialog (opened, set, started with its
  own function, saved by its own save); a `Job` polled by a QTimer, `job_status`; "Run on a copy" creates
  `<version>_ai<k>` (`createChildVersion`) and loads it first. Loading a version is refused while a job runs. The pipe
  sizing dialog remembers its circuits in `versions/<version>/pipe_sizing.json` (`sizingState`/`applySizingState`).
- Free AI queries (change ai-sql-query): tools `sql_query` (one statement: `singleStatement` refuses any `;`, then
  `DECLARE … CURSOR FOR` on `ToolContext.cursor(readOnly=True, plain=True)`; limits `SQL_*` in `tools.py`; `logQuery` to
  the message log "Districts") and `db_schema`; both in `access.SQL_TOOLS`, refused until `public.ai_settings.sql_query`
  (default false, checkbox "Free database queries", `access.saveSqlQuery`; a superuser login is asked first,
  `isSuperuser`). `test_ai_sql.py`.
- AI assistant tab (change ai-chat-panel): `districts/ai/` (`access.py`: SDK, API key in the QGIS authentication
  database `ai_auth_id`, per-project permission in `public.ai_settings` created by `upgrade.py`; `conversation.py`:
  manual tool loop over `client.beta.messages.stream`, tools run in the main thread; `costs.py`: price table with its
  date; `chat_widget.py`, `export.py`). Tools refuse in projects that do not allow the assistant (also through the
  MCP bridge). Tests use a fake backend or a mock transport, never the API (`test_ai_chat.py`, `test_ai_tab.py`,
  `test_ai_e2e.py`); the `anthropic` package is in the user site of the QGIS Python.

## Build and test

- Tests: pytest with pytest-qgis in `districts/test` (`districts/pytest.ini`),
  run from `districts/` with the QGIS Python, e.g.
  `& "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" -m pytest`.
  Marker `e2e` needs the test DB (`DISTRICTS_TEST_DB_*`), `ida` needs IDA
  Districts; `-m "not ida"` skips the simulations. `test/run_in_qgis.py` runs
  them inside a running QGIS.
- `districts/simulation_tests` runs only when named; it takes long. Its
  cases are packed IDA models (7z) with a hand-wired macro `footprint`
  (the compared values); `test_templates.py` tests every version of the IDA
  Districts samples (create, build, simulate a day, results) and with
  `--write-sim-cases DIR` writes their built models as the cases
  (`simulation_tests/pack_case.py`: the footprint of the replaced or donor
  case is carried over and its references checked; the cases simulate a
  full year, `pack_case.py --period` changes it in a packed case); new
  references then with `--update-references`. IDA runs hidden there unless
  `--sim-show-ida`.
- `test_static_mypy.py` runs mypy (`districts/mypy.ini`) against the known
  findings in `test/mypy_baseline.txt`; `test_messages.py` checks that every
  `tr_msg` text and every entry of `districts_en.ts` is translated in each
  language of `i18n/languages.json` (placeholders and HTML tags as in the
  English); terms in `i18n/glossary.md`; a draft language shows a notice once
  (`translations.showDraftNotice`), English is always installed below it as
  the fallback (`languageFiles`). `pylupdate` entries with the source
  `@default` are leftovers of `tr(context, key)` and are not translated.
- CI: `.github/workflows/plugin-tests.yml` runs on every push to `dev`, on a
  self-hosted Windows runner (`.github/RUNNER_SETUP.md`). A push tests only
  QGIS 4.2, a manual run too; QGIS 3.44 runs only on a manual run with
  `qgis_3_44` (`gh workflow run plugin-tests --ref dev -f qgis_3_44=true`),
  which `main` needs before a merge. The workflow
  sets `DISTRICTS_HIDE_IDA=1`: every IDA Districts the tests start runs with
  `-W hidden` (`utility_functions/hidden_simulation.py`). Never write a DB
  credential into a file, a commit or a command line you print.

## Changes (OpenSpec)

- A change's proposal, design, tasks and spec deltas live in this repository,
  in `openspec/changes/<name>/`; specs in `openspec/specs/`; an archived change
  in `openspec/changes/archive/`. `openspec/config.yaml` holds the
  per-artifact rules.
- Skills: `/opsx:explore`, `/opsx:propose`, `/opsx:apply`, `/opsx:archive`.
  The CLI is `npx openspec` after `npm ci`; use it where a skill names
  `openspec`. Run `npx openspec validate --all` before committing a change to
  `openspec/`.
- Commit a change's artifacts with its code.

## Decision sessions

`/opsx:explore`, and every question `/opsx:propose` asks, run as a decision
session; this overrides the skills' own question style.

- One question per turn, in plain text; never the AskUserQuestion tool.
- Each turn has the sections `## TLDR` (where the session stands, a few
  lines), `## Decisions taken` (T1, T2, ...), `## Implications` (each tied to
  a decision) and `## Questions` (answered ones struck through), then the
  question.
- The question offers lettered options (a, b, c), each with its trade-off,
  and names one as the recommendation with its reason. The user answers with
  a letter or in their own words.
- Write no artifact while a question that changes it is open.

## Git

- Work happens on `dev`; `main` takes `dev` through a pull request once both
  plugin-tests checks are green. `release/<version>` branches hold releases.
- Commit messages follow the history: `*topic: what changed`, several topics
  in one message each starting with `*`.
- Stage explicit paths (`git add <path>`); never `git add -A` or `git add .`.
- `git pull --rebase` before a push; never force-push `dev` or `main`.
- After a push to `dev`, watch the run (`gh run watch` or the Actions tab) and
  fix until both jobs pass.

## Code comments

Comment the *why*, never the *what*: a non-obvious reason, a caveat or an
invariant. Never restate the code. Keep a comment short; reasoning belongs in
the change's `design.md`.
