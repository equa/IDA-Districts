## 1. Data (D2, D4, D5)

- [x] 1.1 `ensureEconomicTables`: table `public.component_costs` (id, scenario_id, component, size_variable, size_unit, a_eur, b_eur, n_exp, maintenance_pct, lifetime_a, description; unique scenario_id + component) and column `economic_scenarios.active`
- [x] 1.2 Upgrade: a pumps row per scenario from `pump_costs_eur7kw`, `pump_maintenance_pct`, `pump_lifetime_a` (a = 0, n = 1), then the three columns dropped; the first scenario active if none is
- [x] 1.3 `economic_data.createScenario(cur, name)` from the example values (settings, price groups, curves, trench costs, pumps row), used by a new project and by "+"
- [x] 1.4 `copyScenario` copies the component rows too and leaves the copy inactive; `deleteScenario` (all rows, refuses the last, moves `active`); `activeScenario`, `setActiveScenario`
- [x] 1.5 `loadScenario` puts the component rows into `scenario['components']`; `network_economics` takes the pump item from it; `sensitivity.applyOverrides` applies the pump cost factor to b
- [x] 1.6 Tests (e2e): upgrade of the pump columns with an unchanged NPV, create, copy with components, delete (refusing the last, moving active), active scenario of an old project

## 2. Dialog (D1, D3, D6)

- [x] 2.1 The dialog rebuilt: dropdown with "+", "−", "Save as / copy" (icon buttons; the project's "save as" with the same copy icon); the form (interest, period, residual value checkbox, default surface and system boundary dropdowns, electricity profile with "…", marginal threshold, example flag, description); "Save"
- [x] 2.2 Tabs "Prices", "Price levels", "Trench costs" as tables of the chosen scenario without a scenario column, saved row by row (update by ID, insert with the scenario ID, delete by ID)
- [x] 2.3 Tab "Price curves": the graph and table of `price_curves_dialog` as a widget, for the chosen scenario
- [x] 2.4 "Components…": a dialog "Components" with the component rows of the chosen scenario, saved row by row; description in a text field; types, size variables, units and descriptions translated (read-only labels saved unchanged)
- [x] 2.7 Component types besides the pumps as rows (example costs for heat pump and heat exchanger in new scenarios, no costs otherwise and in existing scenarios); the moved pump rows described
- [x] 2.8 Breakpoints and metadata (review of 2026-12-01, Q15): `component_cost_points`, the metadata columns, `specificCost` / `componentCost` / `outsideRange` without extrapolation, the examples from the Danish Energy Agency (CC BY 4.0) with source, licence, price year and scope, the points of the selected type in the Components dialog; attribution in README.md; tests (unit, e2e)
- [x] 2.5 Asking before switching the scenario or closing with unsaved changes
- [x] 2.6 Tests: the form and the tabs of a scenario, saving one scenario leaves a second unchanged, the question on unsaved changes, the residual value checkbox (e2e)

## 3. Consumers (D2, D5)

- [x] 3.1 `fillScenarioCombo` selects the active scenario (cost optimization, NPV of a version, network report); the MCP tools default to it
- [x] 3.2 The cost report and the NPV report: a deleted scenario named as deleted; the pump €/kW from the component row of the run's scenario
- [x] 3.3 Tests: the combos start on the active scenario, the report of a run with a deleted scenario (e2e)

## 4. Translations and documentation

- [x] 4.1 Every new text with `tr_msg` and a German translation, de compiled; the info text `economic_scenarios_info` updated
- [x] 4.2 README.md and CLAUDE.md: the dialog, the active scenario, `component_costs`

## 5. Validation

- [x] 5.1 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (with `-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py (QGIS 4.2, 2026-12-01: 872 passed, 48 skipped; an earlier run had one intermittent failure of test_sensitivity_validation, not reproducible alone, in its file or in a second full run)
- [x] 5.2 CI: commit, push to dev and watch the plugin-tests run until both QGIS jobs pass (manual run 46860694108: QGIS 4.2 and 3.44 green)
