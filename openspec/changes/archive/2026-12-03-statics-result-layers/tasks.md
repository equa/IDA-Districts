## 1. Queries and layers

- [x] 1.1 `statics_solve_db.py`: SQL builders for elements (envelope and step view), pads, fatigue envelope and findings, only the known step/case names accepted; view names in `statics_result_layers.py` (R1, R2, R3, R7)
- [x] 1.2 `statics_result_layers.py`: rule-based renderers for utilisation and fatigue utilisation (four classes and grey), pad size by thickness, findings by severity with the rule as label (R4)
- [x] 1.3 `statics_result_layers.py`: `loadStaticsResultLayers(config, view)` replaces the group, "(out of date)" from `resultState`, nothing without a run, fatigue layer unchecked, `setResultView` for the switching layers (R5)

## 2. Results lists

- [x] 2.1 `statics_solve_db.py`: `pipeRows(cur, schema, view)` (worst element per pipe and carrier, fatigue maximum with cycles and source), `findingRows` (errors first, `findingText`), `padRows` (pads of the summary with the largest lateral displacement of their nodes in `mu_min`, sums per thickness)

## 3. Dialog and wiring

- [x] 3.1 `statics_results_dialog.py`: non-modal dialog with view selector, state line, time of the run, tabs Pipes, Findings, Pads; numeric sorting on Qt5 and Qt6; click selects and zooms (R6)
- [x] 3.2 `districts_dialog_base.ui` and `districts.py`: button `btn_statics_results` next to `btn_statics_calculate`; group loaded after a successful calculation (view of an open dialog), reloaded after a model build when shown (R5)

## 4. Tests

- [x] 4.1 `test_statics_result_layers.py`: SQL builders (envelope ordering, step filter, literals), renderer classes including the grey class, view names, pad sums (without DB)
- [x] 4.2 `test_statics_result_layers.py` (e2e): calculated template version: group with four layers, one envelope feature per element and carrier, step view filter, fatigue layer unchanged by the view, "(out of date)" after a rebuild, group removed at version load
- [x] 4.3 `test_statics_result_layers.py` (e2e): dialog tabs filled, numeric sort, click on a finding selects and zooms, no results on an uncalculated version

## 5. Translations and documentation

- [x] 5.1 Layer names, legend labels, view names and dialog texts with `tr`/`tr_msg` and German translations; de/en compiled
- [x] 5.2 README.md (statics results on the map and the results dialog) and CLAUDE.md (`statics_result_layers.py`, `statics_results_dialog.py`)

## 6. Validation

- [x] 6.1 Local: from `districts/` the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py`
- [x] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass (run 47059095071 green on attempt 2; attempt 1 failed in test_generate_network_topology[heating], a missing "lines" layer in the worker thread, not statics code)
