## 1. Parameters

- [x] 1.1 Add `laying_method` (1), `fatigue_operation` (0), `building_ends` (1) and `end_max_movement_mm` (None, "to be confirmed: manufacturer's house entry") with units, descriptions and sources to `sc.SOLVER_PARAMETERS`
- [x] 1.2 Add the same four inserts to `DB_projectTablesDefault.txt`
- [x] 1.3 Add labels and choice texts of the three choices to `statics_db` (`parameterLabels`, `parameterChoices`, `parameterValueText` for a value as its text)
- [x] 1.4 Tests in `test_statics_model.py`: the project defaults equal `parameterDefaults`, the three dropdowns of the parameter dialog, the keys added to an old project with existing values kept (e2e)

## 2. Line type and operation in the fatigue check

- [x] 2.1 `ssd.readInputs`: select `line_type` with the sections of `statics_model_sections`
- [x] 2.2 `sf.LINE_TYPE_ROWS`: add `customer_pipe` → house connection
- [x] 2.3 `sf.serviceCycles(per_year, life, line_type, continuous)`: without results the lower end when continuous, else the upper end; pass `fatigue_operation` from `buildProblem` / `elementFatigue`
- [x] 2.4 Tests in `test_statics_fatigue.py`: the rows of `customer_pipe`, `service_pipe`, `transmission_pipe`, another type and None; N₀ for both operations without results (2500/500/250 and 1000/250/100 at 30 years); a count of 320 unchanged by the operation
- [x] 2.5 Test (e2e): `readInputs` on a built model returns the line type of each section and a `customer_pipe` section gets the house connection row

## 3. Laying method of the project

- [x] 3.1 `buildProblem`: the method of a section is its override, else `sc.LAYING_METHODS[laying_method]`; remove the constant 'conventional'
- [x] 3.2 Tests in `test_statics_checks.py` / `test_statics_solve.py`: project method thermal prestressing gives the stress-free temperature 50 °C at 10/90 °C, a section override wins, a cold project at 100 °C gets the cold-laying finding

## 4. Line ends at buildings

- [x] 4.1 `statics_db`: add `free_end` to `POINT_KINDS`, to the kind check in the version table SQL and to `DB_versionTablesDefault.txt`
- [x] 4.2 `statics_db` upgrade at version load: replace the kind check of `statics_points` when its definition lacks `free_end`
- [x] 4.3 Build report: a `free_end` point at a node that is no line end is listed as applied without effect
- [x] 4.4 `ssd.readInputs`: read `customer_connections` and `energy_plant_connections` and mark the model nodes of kind `end` on their lines as building ends
- [x] 4.5 `buildProblem`: fix a building end by override `fixed_point`, free it by `free_end`, else by `building_ends`; other ends unchanged
- [x] 4.6 `ssd._collect`: the wall force of the pipe at a held building end in the factored run (largest over the load steps; `statics_fe.reactions` leaves out the thermal load); summary `building_ends` with mode, held, free and the largest axial force with its node
- [x] 4.7 Finding `end_movement` for a free building end from the lower-friction run against `end_max_movement_mm` (warning without verdict when None, error above the value); label and text in `ruleLabels` / `findingText`
- [x] 4.8 `statics_layers`: a value map of the point kinds, with `free_end`, on the override layer
- [x] 4.9 Tests in `test_statics_assumptions.py` (no DB): a 40 m line held at its end does not move and reports its force; free without limit warns, with a confirmed limit of 1 mm it is an error; a `free_end` override frees a held end and `fixed_point` holds a free one; the end in the ground stays free without the finding
- [x] 4.10 Tests (e2e) in `test_statics_model.py` / `test_statics_solve.py` / `test_statics_build.py`: the SQL equals `DB_versionTablesDefault.txt`; a version with the old kind check accepts `free_end` after loading; changing `building_ends` leaves the model current and makes the result out of date; `free_end` on a junction is listed without effect

## 5. Assumptions in the start window

- [x] 5.1 `ssd.runAssumptions(cur, schema)`: rows (label, value text, source) of the seven assumptions, the counts of section and point overrides, and whether simulation results exist
- [x] 5.2 `StaticsProgressDialog`: read-only table of the rows and the button "Statics parameters…" between description and step label, both disabled while a calculation runs
- [x] 5.3 `districts.py`: pass the rows and a callback that opens `manageStaticsParameters` and returns the rows read again
- [x] 5.4 Tests: `runAssumptions` on the template project (e2e, `test_statics_solve.py`); the rows and their texts (`test_statics_assumptions.py`); the dialog shows the rows, refreshes after the callback and disables the button while running (`test_statics_progress_dialog.py`)

## 6. Template values

- [x] 6.1 `sdb.templateParameters(path)` and `sdb.applyTemplateParameters(cur, path)`: set value and source of the keys listed in `staticsParameters.json`, skip and report an unknown key, a value that is no number or a choice outside its range, do nothing without the file
- [x] 6.2 Project creation (`WorkerImportProject`, only with `project_name`, i.e. a new project and not an import): after the tables exist call `ensureStaticsParameters` and `applyTemplateParameters`, problems to the message log; the file is not copied into the project
- [x] 6.3 Read the supply set points and their control from the plant templates of heating_network and write `districts/templates/heating_network/staticsParameters.json` (`design_temperature_c`, `laying_method`, `fatigue_operation`, `tee_type` 2) with the rule in each source; `tee_type` ends with "to be confirmed"
- [x] 6.4 Tests: `templateParameters` / `applyTemplateParameters` with a good file, an unknown key, a text value, a wrong choice, a broken file and no file; heating_network's file against its plant template; `empty_project` and `db_default_values` without a file (`test_statics_assumptions.py`); a project created from heating_network holds the four values and a user value survives a reload (e2e, `test_statics_solve.py`)

## 7. Report

- [x] 7.1 `statics_report.py`: the assumptions block at the top of the overview, the building ends (mode, held, free, largest force with its node, movement of each free end with limit and source)
- [x] 7.2 Tests: the text report with the texts of the choices and their sources, the force of a run with held ends, the movements and the unconfirmed limit of a run with free ends, a summary from before this change (`test_statics_assumptions.py`); the HTML report of the template project (e2e, `test_statics_solve.py`)
- [x] 7.3 Envelope queries (`elementsSql`, `fatigueSql`, `padsSql`, `pipeRows`): the id breaks ties, so the results dialog and the layer pick the same row (found by `test_statics_result_layers.py` on the template's new values); the two SQL tests adapted

## 8. Translations

- [x] 8.1 Translate the new `tr_msg` texts and the entries of `districts_en.ts` (parameter descriptions, choice texts, start window, finding `end_movement`, report texts, value map) in de and sv, following `i18n/glossary.md`
- [x] 8.2 Compile the `.qm` of every language of `i18n/languages.json`

## 9. Validation

- [x] 9.1 Recalculate `base1` of the template with the plain defaults and with the values heating_network ships, compare with the design's table and record both in the design (292 and 224 pipes with an error)
- [x] 9.2 Local: `test_static_mypy.py`, `test_messages.py`, the statics unit tests and the statics database tests (`test_statics_build.py`, `test_statics_solve.py`, `test_statics_result_layers.py`) pass with the QGIS 4.2 Python; the full suite `-m pytest` runs in CI (a local full run collides with CI runs on this PC)
- [x] 9.3 `test_templates.py` with IDA Districts for the heating_network cases passes in the CI run
- [x] 9.4 Run `npx openspec validate --all`

## 10. Documentation and CI

- [x] 10.1 README: the four parameters, line ends at buildings and the kind `free_end`, the assumptions in the start window, `staticsParameters.json` of a template
- [x] 10.2 CLAUDE.md: the statics entries (assumption parameters, `runAssumptions`, building ends, `applyTemplateParameters` and the template file); `mcp/wiki_map.json` if it names the statics parameters
- [x] 10.3 Commit the code with the change's artifacts, `git pull --rebase`, check `git log origin/dev..HEAD`, push to `dev`
- [x] 10.4 Watch the plugin-tests run (`gh run watch`) and fix until the QGIS 4.2 job passes; start the manual run with `qgis_3_44=true` and fix until both jobs pass
