## 1. Boundary sources (D1–D3)

- [x] 1.1 Spike (ida): the default plant template invoked with a SOURCE-FILE linked in place of the `<ident>_M`/`<ident>_P` constants and the `term_a` temperature, fed from a network run's `energy_plant_s_*$<ident>` tables; supply temperature and heat match the network run
- [x] 1.2 `upgrade.py`: columns `boundary_mode` (default `constant`), `boundary_file`, `boundary_col_flow`, `boundary_col_temp` on `public.connections` via `addMissingColumns`
- [x] 1.3 New `utility_functions/feature_boundaries.py` (no Qt): load the source of a connection, write the `.prn` of a feature and connection from the result tables (also `_period<k>`, start-up days as the first day repeated), coverage check of a file or run, relative paths
- [x] 1.4 Invoke (`invoke.py`, `files.py`): a connection with source `file` or `run` gets a SOURCE-FILE in the invoked copy linked to the mux; templates unchanged; refusal for a template whose mux lacks the constants; the network build ignores the source
- [x] 1.5 Connections dialog (`districts.py`): source dropdown, file choice, column dropdowns from the header (`prnColumns`), units named; saved with the connection
- [x] 1.6 Tests: the upgrade on an old project (e2e), the `.prn` written from result tables and periods, coverage refusals, the column choice in the dialog (e2e), the standalone plant against its network run (ida)

## 2. Plant concepts (D4–D6, D11)

- [x] 2.1 New `utility_functions/plant_concepts.py` (no Qt): load and save `plant_concepts.json`, validation (missing plant, template with a missing connection matched by type and sequence), the mapped parameters of a template
- [x] 2.2 New `plant_concepts_dialog.py`: the concept's plants, the fitting templates only (reason for the others), a parameter table per template
- [x] 2.3 Section "Plant concepts" in `sensitivity_widget.py`: list with checkboxes, new, edit, copy, delete; invalid concepts marked
- [x] 2.4 A concept's template: component and energy-use entries detected into `components.json` and `energyUse.json` with `concept_only`; the mark shown in both dialogs and cleared when a plant uses the template
- [x] 2.5 Tests: storage and validation (unit), the dialog's template filter and parameters (e2e), the detection with the mark (e2e)

## 3. Estimate (D7–D9)

- [x] 3.1 Estimate per checked concept and period: invoke with source `run` forced, simulate in parallel (`WorkerSimulateFilesAPI`, existing limit), read the plants' results; the count shown before the start
- [x] 3.2 Concept NPV: the base evaluation with the replaced plants' component items (`componentItems` with the concept's parameters), maintenance and energy per carrier weighted by `periods.json`; network terms of the base run
- [x] 3.3 Deviation check per hour outside the start-up days with the three thresholds as run settings (defaults 1 K, 5 %, 2 %), saved with the results
- [x] 3.4 Crossing with the variants (`applyOverrides`), `concepts` in `sensitivity.json`: NPV per variant, min/median/max, win share, flips over concepts; old files load without the section
- [x] 3.5 Tab and report (`iteration_report.py`): concept table, flips, the flag, the note that the network is the base run's
- [x] 3.6 Tests: the NPV swap and period weighting (unit), the deviation flag (unit), win share and flips (unit), an old `sensitivity.json` (unit), the report section (e2e)

## 4. Validation of a concept (D10)

- [x] 4.1 "Validate…" offers (concept, variant) pairs; `<version>_v<k>` with the concept's templates and parameters as mapped values; the existing run with `max_iter = 0` and the variant's overrides
- [x] 4.2 `validationResult` and the report: the concept's estimated against the simulated NPV in € and %
- [ ] 4.3 Tests: the validation version's templates and mapped values (e2e), the comparison row (unit)

## 5. End to end

- [ ] 5.1 Test (ida): a version with a boiler plant, a heat pump concept, an estimate over representative periods with two price variants, and the validation of one pair

## 6. Translations and documentation

- [x] 6.1 Every new text with `tr_msg` and a German translation, de and en compiled
- [x] 6.2 README.md and CLAUDE.md: the boundary sources, `plant_concepts.json`, the concept dialog, the estimate and its limits

## 7. Validation

- [ ] 7.1 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (with `-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py
- [ ] 7.2 CI: commit, push to dev and watch the plugin-tests run until both QGIS jobs pass
