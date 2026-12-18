## 1. Chain and geometric matching (version_comparison.py, no Qt)

- [x] 1.1 `ancestorChain(cur, version)`: the ancestors along `versionhandling.id_base` whose schema exists, nearest first; stage start years from the 'Stages' table of the oldest generation
- [x] 1.2 Line pieces: cut the loaded version's lines generation by generation against `ST_Buffer(..., tol, 'endcap=flat')` with `ST_DWithin` prefilter, same network only, crossings no cover; origin generation; partner line (longest overlap); slivers shorter than `tol` covered
- [x] 1.3 Points: nearest-partner matching of customers and plants within `tol_point`, one partner each; new points per generation
- [x] 1.4 Removed elements per consecutive pair (line parts and points), tagged with the removing generation
- [x] 1.5 Changed elements of the picked pair: Δ pipe bundle and Δd per sequence, customer template and load, plant template
- [x] 1.6 Geometric summary per generation: trench added and removed, customers added and removed, plants added and removed, connected load added
- [x] 1.7 `compare(cur, config, ancestor, options)` returning plain data (WKT and attributes) for layers, table, report and the MCP tool

## 2. Result differences

- [x] 2.1 Comparable check: basis, simulated days and `periods.json` weeks of both versions; reason text when not comparable
- [x] 2.2 Offered quantities: result tables present in both versions (customer supply temperature, differential pressure, `line_s_qamb`)
- [x] 2.3 Aggregates per element (min, mean, max, sum) and Δ through the partners of section 1; new elements without Δ

## 3. Table and NPV

- [x] 3.1 `version_kpis.versionKpis(..., economics=False)` so the comparison does not evaluate the economics twice
- [x] 3.2 NPV per generation via `cost_optimization.versionNpvRow` with the active scenario, the loaded version's Version NPV inputs (or `defaultInputs`) and `stages=None`; "not simulated" without enough results
- [x] 3.3 Table rows: geometric summary, KPIs with results basis, NPV; header with scenario and price year

## 4. Dialog, task and layers

- [x] 4.1 `btn_compareVersions` in `groupBox_map` of `districts_dialog_base.ui` with tooltip, wired in the plugin to open `VersionComparisonDialog` (non-modal)
- [x] 4.2 `version_comparison_dialog.py`: ancestor picker, tolerances (kept in QGIS settings), Run, tabs Map and Table, Report button; Qt enums from `compat.py`
- [x] 4.3 `QgsTask` with progress stages (geometry, KPIs, NPV per generation) on a connection opened in the main thread, like `statics_task.py`
- [x] 4.4 Layer group "Version comparison" replaced per run: memory layers for pieces (color ramp, generation legend), new points, removed (dashed), changed, result Δ (diverging ramp)
- [x] 4.5 Changing the result generation, quantity or statistic reruns only the result part and redraws the result layer

## 5. Report, pipe diameter style, MCP tool

- [x] 5.1 Report kind `comparison` in `iteration_report.REPORTS`: chain, tolerances, scenario, table, lists of new, removed and changed elements
- [x] 5.2 `stylePipeDiameterDifference` and `ida_ph.py`: parent diameter from the geometric partner (longest overlap) instead of `id`
- [x] 5.3 MCP read tool `compare_version_chain(ancestor, scenario_id)` in `mcp/tools.py`, text in `ai/chat_widget.py`, `tools_snapshot.json` updated

## 6. Tests

- [x] 6.1 `test_version_comparison.py` (e2e): chain and missing schema, extension after a topology rebuild, re-segmented line, removed and re-added line, heating beside cooling, point matching, removed and changed elements
- [x] 6.2 Tests (e2e) for result differences: Δ supply temperature, quantity only in one version, different coverage refused
- [x] 6.3 Tests (e2e) for the table: NPV equal to the Version NPV dialog's, ancestor without results shows "not simulated"
- [x] 6.4 Tests (e2e) for the dialog: second run leaves one layer group, no DB object created, quantity change without a geometric rerun, report file written
- [x] 6.5 Adapt `test_pipe_diameter_style.py`: rebuilt child with the same geometry gives Δd ±0 everywhere
- [x] 6.6 `test_mcp_server.py` snapshot and a test that `compare_version_chain` equals the dialog's figures
- [x] 6.7 Time budget test of the comparison on a synthetic large network (the samples need IDA)

## 7. Translations

- [x] 7.1 New `tr_msg` texts and the button and tooltip in `i18n/districts_*.ts`, translated into de, sv and uk (terms of `glossary.md`); `.qm` compiled for en, de, sv, uk

## 8. Documentation

- [x] 8.1 README: Results & visualization section on Compare versions; CLAUDE.md: entry for change version-comparison (module, dialog, tool, report kind)

## 9. Validation

- [x] 9.1 Local: from `districts/`, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py`
- [x] 9.2 `npx openspec validate --all` passes
- [ ] 9.3 CI: commit, push to `dev`, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
