## Why

The economic scenarios are edited today through one button per table. Each table is a generic table dialog over all
scenarios, with a scenario column in every row, and the scenario table itself is a row of a wide table. The pump costs
sit in that wide row as three columns, although they are the costs of one component type among several to come (change
component-costs). Each dialog chooses its scenario on its own: the cost optimization and the network report can use
different scenarios without the user noticing. The residual value is entered as text, although it is a yes/no setting.

## What Changes

- The dialog "Economic scenarios":
  - at the top, a scenario dropdown with "+" (new scenario with the example values), "−" (delete) and "Save as /
    copy", with the icons of project handling and of "save as" in the table dialogs; the project's "save as" button
    gets that icon too;
  - the dropdown sets the project's **active scenario**;
  - below it, a form with the scenario's main settings: interest, period, residual value (checkbox), default
    surface, electricity profile, system boundary, marginal plant threshold, example flag, description; the name is
    given when a scenario is created or copied and shown in the dropdown;
  - tabs for prices, price levels, price curves (with their graph) and trench costs, each showing only the rows of the
    chosen scenario, without a scenario column;
  - a button "Components…" opening the component dialog for the chosen scenario.
- A new table `public.component_costs`, one row per scenario and component type: the size variable and its unit, the
  cost as breakpoints of the specific investment (table `component_cost_points`, linear between them, no
  extrapolation) or as *a* + *b* · size^*n*, the validity range, maintenance %/a, lifetime, price year, scope, VAT,
  source, licence and confidence. The examples come from the technology data of the Danish Energy Agency (CC BY 4.0). The pump costs move into
  it as type "pumps" (*a* = 0, *b* = the old €/kW, *n* = 1). The other component types (heat exchanger, heat pump,
  boiler, chiller, tank, expansion vessel, valve) are rows too, with example costs where a source exists; only the
  pumps enter the NPV until change component-costs, which adds the sizes per component and the overrides.
- The cost optimization, the NPV of a version and the network report start on the active scenario; the cost
  optimization can still choose another.
- The scenario tables are saved row by row for the chosen scenario, so editing one scenario cannot change another.
- Deleting a scenario asks for confirmation and refuses the last one. The reports of saved runs name a deleted scenario
  instead of failing.

## Capabilities

### New Capabilities
- `economic-scenario-editing`: the scenario dialog (dropdown, active scenario, form, tabs, new, copy, delete) and the
  component table with the pumps.

### Modified Capabilities
<!-- None in openspec/specs: the scenario tables come from change network-cost-data, which is not archived. -->

## Impact

- `economic_scenarios_dialog.py` (rebuilt), `price_curves_dialog.py` (its graph as a tab),
  `utility_functions/economic_data.py` (component table, active scenario, example values in one place, upgrade of the
  pump columns), `network_economics.py` (pump costs from the component table), `cost_optimization.py`,
  `version_npv_dialog.py`, `districts.py` (network report), `utility_functions/reports.py` (scenario combo on the active
  scenario), `iteration_report.py` (deleted scenario, pump values), `sensitivity.py` (the pump cost factor reads the
  component row), `mcp/tools.py` (default scenario = active), translations, tests.
- Project DB schema: new table `public.component_costs`, a column `active` on `public.economic_scenarios`, the pump
  columns dropped after their migration; `upgrade.py` does it at the version load.
