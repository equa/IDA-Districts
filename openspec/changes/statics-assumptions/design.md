## Context

Decisions T1 to T5 and T7 of the explore session of 15/16 December 2026. Measured on `base1` of the template
heating_network (326 rigid single pipes DN 25 to DN 175, 163 sections, 47 bends, 39 tees, 2 crosses, 45 line ends,
no overrides, no simulation results), recalculated in memory with the code of commit fcc52ed:

| Run | Pipes with an error | Tee elements failing B1 (median utilisation) | Bend elements ≥ 60° failing B1 (median) |
|---|---|---|---|
| 120 °C, conventional, ends free (today) | 274 | 1206 of 1500 (14.3) | 1518 of 1620 (3.5) |
| 80 °C, ends free | 244 | 1212 (15.8) | 1350 (2.4) |
| 80 °C, ends held | 254 | 1248 (24.1) | 1464 (4.0) |
| 80 °C, ends held, forged tees | 212 | 900 (2.6) | 1464 (4.0) |
| 80 °C, ends held, drawn-collar tees | 234 | 1092 (5.4) | not read |
| 80 °C, thermal prestress, ends free | 252 | 1302 (26.4) | 1578 (6.4) |

As built (task 9.1, same model, code of this change): with the plain defaults (120 °C, conventional, directly welded,
upper end, ends held) 292 pipes have an error (strain range 160, fatigue 266, pads too thick 126); with the values
heating_network ships (70 °C, cold, continuous, drawn collar, ends held) 224 (fatigue 216, strain range 62, pads too
thick 4, no manufacturer axial stress, no ratcheting). House connections count 1000 cycles there, distribution 250.

At 80 °C the manufacturer's axial stress fails on 12 pipes instead of 60 and the strain range on 74 instead of 142;
with thermal prestressing both are gone. B1 scales the stress range to 110 K (statics-fatigue F3), so it does not
react to the design temperature. Bends of 5° to 60° fail in every run; they are the subject of later changes.

Current state:
- `sc.SOLVER_PARAMETERS` holds the solver keys; `sdb.parameterChoices` turns `tee_type` into a dropdown (fcc52ed).
- `ssd.readInputs` reads `statics_model_sections` without `line_type`; `buildProblem` looks it up and gets None.
- `sf.LINE_TYPE_ROWS` maps `transmission_pipe` and `service_pipe`; `sf.serviceCycles` takes the upper end without
  results.
- The laying method of a section without an override is 'conventional' (constant in `buildProblem`).
- A point is fixed (six degrees of freedom) only by a `statics_points` row of kind `fixed_point`.
- A line end that is no junction is a model node of kind `end`; `customer_connections` and
  `energy_plant_connections` (cid/eid, lid) name the lines that end at a customer or plant.
- A template is a folder with `db_tables.sql` (a dump of the public tables, without `statics_parameters`), copied
  into a new project by `WorkerImportProject`; the statics parameters are created with defaults by
  `upgrade.upgradeProjectDB`.
- EN 13941-1:2019+A1:2021 p. 77: "The number of full action cycles … shall not be lower than the lowest number of
  equivalent full action cycles stated in Table 14"; Table 14 for m = 4 and ΔT_ref = 110 °C; Note 1: continuous
  operation is e.g. a supply temperature controlled by the ambient temperature, discontinuous or highly fluctuating
  operation e.g. peak load boilers or night set-back, "the lowest number of full cycles occurs e.g. in low
  temperature networks".

Runs on QGIS 3.44 and 4.2. The start window uses QTableWidget and QPushButton through `qgis.PyQt` only; no Qt5/Qt6
difference beyond what `utility_functions/compat.py` already covers.

## Goals / Non-Goals

**Goals:**
- A run uses the line type, the operation, the laying method and the end condition the project states.
- The assumptions of a run are visible where it starts, with their sources.
- A template can ship its assumptions; heating_network does.

**Non-Goals:**
- A green base1: oblique bends and tees in sliding zones stay red.
- Grouping of findings by place (change statics-findings-by-place), a geometry fix tool, changed template geometry.
- A lower cycle count than Table 14 (the standard forbids it).
- Files for the samples in the IDA Districts installation.

## Decisions

### A1 Line type in the fatigue check
- `readInputs` selects `line_type` with the sections. `LINE_TYPE_ROWS`: `transmission_pipe` → transmission,
  `service_pipe` and `customer_pipe` → house connection, every other type and no type → distribution.
- `customer_pipe`: the type's text says "within the customer building", but a buried line of this type with a pipe
  bundle is in function the pipe to the customer (base1: 83 of 163 sections).
- Alternative: the mapping as a column of `public.line_types` (rejected in the session: one more thing to maintain).

### A2 Operation (`fatigue_operation`)
- Parameter with a choice, stored 0 / 1 like `tee_type`: 0 "unknown or fluctuating" (default), 1 "continuous or low
  temperature"; source "EN 13941-1:2019+A1:2021 6.7.2, Table 14 Note 1".
- `serviceCycles(per_year, life, line_type, continuous)`: without results the upper end for 0, the lower end for 1;
  the source of N₀ is `table14_upper` or `table14_lower` as today. With results unchanged.
- Alternative: always the lower end (ignores Note 1 for fluctuating operation); a cap below Table 14 (breaks 6.7.2).

### A3 Laying method of the project (`laying_method`)
- Parameter with a choice, stored as the index in `sc.LAYING_METHODS`, offered: cold (0), conventional (1, default),
  thermal prestressing (2). One-time compensators and self-prestressing stay section overrides: they need points or
  are not calculated.
- `buildProblem`: the method of a section is its override, else the parameter. `layingFindings` unchanged, so a
  project with 'cold' above `cold_laying_max_*` gets its finding.
- Prestressed legs and the preheating temperature stay section overrides.

### A4 Line ends at buildings (`building_ends`, `end_max_movement_mm`, point kind `free_end`)
- A building end is a model node of kind `end` whose line is in `customer_connections` or
  `energy_plant_connections` of the version. `readInputs` reads the two tables and marks the nodes; the model tables
  do not change, so the model stays current and only the result goes out of date.
- `building_ends`: 1 held (default), 0 free. Resolution per end: a point override of kind `fixed_point` holds, of
  kind `free_end` frees, else the parameter. Other ends (a line that stops in the ground) stay free.
- Held is the existing fixed point: all six degrees of freedom. The sealing ring of a wall entry guides the pipe and
  a fixed point behind the wall is usual; a rotation spring would need a value nobody has. The numbers above are for
  this condition.
- `free_end` joins `POINT_KINDS`; it only has a meaning at a building end, elsewhere the build report lists it as
  applied without effect. The check of `statics_points.kind` is replaced at version load (`ADDED_COLUMNS` pattern:
  drop and add the constraint when its definition lacks `free_end`), in `DB_versionTablesDefault.txt` and in the
  SQL of `statics_db` (which `test_statics_model.py` compares).
- Held end: the summary gets `building_ends` = {mode, held, free, largest axial force with its node}; the force is
  the wall force of the pipe in the element at the node, the largest over the load steps of the factored run (the
  solver's `reactions` is K·u and leaves out the thermal load, so it is not the anchor force). No limit, no finding.
- Free building end: finding `end_movement` with the largest movement of the lower-friction run against
  `end_max_movement_mm` (default None, source "to be confirmed: manufacturer's house entry"): a warning without a
  verdict until the value is set and its source no longer starts with "to be confirmed" (the rule of every limit of
  the solver), then an error above it and no finding below. Same pattern as `transition_max_movement_mm`.
- The override layer gets a value map for `kind` (it was a free text checked only by the table).
- Alternative: free by default with the finding only (results unchanged, but stresses of an end that slides
  freely); held translation with free rotation (no measured basis).

### A5 Assumptions in the start window
- `ssd.runAssumptions(cur, schema)` returns the rows [(label, value text, source)] for `design_temperature_c`,
  `design_pressure_bar`, `laying_temperature_c`, `laying_method`, `fatigue_operation`, `building_ends`, `tee_type`
  (choices as their text, `sdb.parameterValueText`), and the counts of `statics_sections` and `statics_points` rows.
  It also says whether simulation results exist ("design temperature: the higher of this value and the simulated
  maximum" / "no simulation results").
- `StaticsProgressDialog` shows them in a read-only table between the description and the step label, with a button
  "Statics parameters…" that calls the existing parameter dialog (`manageStaticsParameters`) and reads the rows
  again when it closes. The button and the table are disabled while a calculation runs.
- The dialog gets the rows and the callback from `districts.py`; it stays free of DB code.
- Alternative: editable fields in the window (a second place that saves parameters, with the choices and sources
  duplicated).

### A6 Values of a template
- Optional file `staticsParameters.json` in a template folder: `{"<key>": {"value": <number or null>, "source":
  "<text>"}}`, keys of `parameterDefaults()` only.
- Applied once at the end of creating a project from a template, after the tables of `db_tables.sql` exist:
  `sdb.ensureStaticsParameters(cur)`, then `sdb.applyTemplateParameters(cur, path)` updates value and source of the
  listed keys. An unknown key, a value that is no number or a choice outside its range is skipped and reported in
  the message log; a missing file changes nothing. `empty_project` and `db_default_values` get no file.
- `WorkerImportProject` also imports exported projects; it applies the file only when it creates a new project
  (`project_name` given). The file is not copied into the project folder: an export would carry it and a later
  import must keep the project's own values. The source text in the table is the record.
- heating_network's plant has one constant boiler set point (`TBoilerSet` 70 °C): 70 °C, cold laying, continuous.
- heating_network: `design_temperature_c` = the highest supply set point of its plant templates rounded up to 5 K;
  `laying_method` = cold when that is at most `cold_laying_max_single_c` (85 °C), else thermal prestressing;
  `fatigue_operation` = 1 when the supply temperature follows the ambient temperature or is constant, else 0;
  `tee_type` = 2 (drawn collar: the more modest of the two prefabricated types, 234 against 212 failing pipes
  with forged; no catalogue page names the delivered type, so its source text ends with "to be confirmed"); each
  with a source text that names the template and the rule.
- Alternative: rows in `db_tables.sql` (a hand-edited dump of a table whose columns the upgrade owns); values
  hard-coded per template name in the plugin (the IDA samples could not bring their own).

### A7 Parameters, fingerprint, report
- New keys in `sc.SOLVER_PARAMETERS` and `DB_projectTablesDefault.txt`, labels and choice texts in `statics_db`
  (`parameterLabels`, `parameterChoices`); `test_statics_model.py` compares the project defaults with
  `parameterDefaults`.
- Old projects: `ensureStaticsParameters` adds the four keys with defaults at project load, existing values are
  kept. All keys of `statics_parameters` are in the solver fingerprint, so stored results become out of date.
- Report (`statics_report.py`): the assumptions block of A5 at the top of the overview, the Table 14 row and end
  per line in the fatigue section (already there, now with the right row), the building ends with the largest
  force, the finding texts of `end_movement`.

### A8 Same row in the result layer and the lists
- With held ends and a low temperature a part stays elastic: heat-up and reheat give equal utilisations. The
  envelope (`elementsSql`, `fatigueSql`, `padsSql`) took any of the tied rows, so the pipe list and the layer could
  name different rows and a click selected nothing (`test_statics_result_layers` failed on the template). The id
  now breaks the tie in the three queries and in `pipeRows`.

## Risks / Trade-offs

- [More red on templates: house connections get 2500 cycles and held ends raise the stress at tees and 90° bends
  (base1: +10 failing pipes)] → Accepted in the session (T1: credible, not green); the template's prefabricated tee
  type and laying method take more away than this adds (254 → 234 pipes with drawn-collar tees).
- [A wrong "continuous" operation is unconservative] → Default stays the upper end; the choice and its source are
  shown in the start window and the report; with simulation results the counted cycles decide.
- [Held with six degrees of freedom is stiffer than a wall sealing ring] → `free_end` per end and the project
  switch; the force on the held end is reported so an implausible one is seen.
- [`end_max_movement_mm` has no confirmed value] → No verdict until the user sets it; the movement is reported.
- [All stored statics results go out of date at the first project load] → The existing result state says so; a
  recalculation is needed after any parameter change today as well.
- [The constraint of `statics_points.kind` is changed on existing versions] → Done in the upgrade's transaction per
  version, only when the definition lacks `free_end`; an e2e test loads a version with the old check.
- [A template file with a typo sets nothing] → Unknown keys are logged; a test reads heating_network's file against
  `parameterDefaults()`.
- [The values of heating_network depend on its plant templates] → The task reads the set points from the template
  and writes the rule into the source text; `test_templates.py` creates the project and checks the four values.

## Migration Plan

- Project load: four parameter rows added. Version load: the kind check replaced. No data is rewritten.
- Rollback: the rows and the wider check are harmless for older code (unknown keys are ignored, `free_end` rows
  would only exist if a user created one).

## Open Questions

None. (The T-piece type of heating_network was decided in the session: drawn collar, see A6.)
