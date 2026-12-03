## 1. Plant KPI sign: confirmation gate (D4 step 1)

- [x] 1.1 Gate: signs checked on existing results (hc_network, low_temp_cost_opt) and their heat balance against the IDA convention confirmed by the user (heat into the network positive); the KPI sensor lacks the heat balance's −1 for every template, so group 4 goes ahead (design D4 step 1)

## 2. Measurement import and OSM preview (D1, D2)

- [x] 2.1 `importMeasurementData`: refuse without `config['versionName']` with `no_version_loaded`, before `checkImportData`
- [x] 2.2 `on_tab_changed`: tile check with `QgsNetworkAccessManager.blockingGet` (2 s); offline or invalid layer → placeholder text in `labelOsmPreview`, no message, no exception
- [x] 2.3 Tests: the import without a version runs no SQL (fake cursor); the preview with a failing request shows the placeholder and no critical message (monkeypatched request)

## 3. Open network model (D3)

- [x] 3.1 `showOpenModel`: one sub-model opens directly; more than one shows `OpenModelDialog`, `ida_mosim.openModel` opens the checked ones; the disabled string block removed; `update_progress`/`update_finished` on the dialog
- [x] 3.2 Tests (unit, fake worker instead of IDA): one sub-model opens without a dialog; the dialog lists two sub-models and starts one worker per checked `.idm`; none checked is refused

## 4. Plant KPIs (D4 steps 2-3)

- [x] 4.1 `outputs.py`: `(:PAR :N |k| :V -1)` on the plant `Gain` "Qsup_ep"; `writeKpiConvention` writes `versions/<version>/kpi_convention.json` with the plant KPI macro; `loadKpiConvention` (files.py)
- [x] 4.2 `reports.py`: `plantKpiNotes`: convention note under the KPI table when it holds plant KPIs; old-convention note without the file
- [x] 4.3 Tests: convention file and notes (unit); heating sample `Qsup_heat_ep` positive, `Qsup_cold_ep` at most 1 % of it, marker written (ida, `test_workflow.py::test_plant_kpis_heat_into_network`, passed with the heating workflow)

## 5. Loop-in connection (D5)

- [x] 5.1 Remove the `loop-in-connection` branch from `PipeLayingAlgorithm.py` and the commented dropdown line from `ida_pp_dialog.py`; customer connections are always the shortest way (the mode is not saved, so no fallback is needed); mypy baseline updated (3 findings fewer)
- [x] 5.2 Test (unit): `connectCustomersStreet` lays the shortest-way connections also with the mode value "loop-in-connection"

## 6. Translations and documentation

- [x] 6.1 New `tr_msg` texts (offline placeholder, report notes) with German translations; de and en compiled
- [x] 6.2 README.md and CLAUDE.md: the offline preview, opening several sub-models, the plant KPI convention and the marker

## 7. Validation

- [x] 7.1 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (with `-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py (913 passed; two failures outside this change: `test_network_pumps.py::test_low_temperature_sample` after today's reinstalled IDA sample uses Modelica pumps `|pumpVarSpeed|`, not in `template_graph.PUMP_TYPES`; `test_plant_concepts_db.py`, uncommitted work of change plant-concepts)
- [ ] 7.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs (4.2 and 3.44, manual run) pass
