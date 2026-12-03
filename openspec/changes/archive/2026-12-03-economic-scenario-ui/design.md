## Context

The scenario tables (`public.economic_scenarios`, `price_groups`, `price_levels`, `price_curves`, `trench_costs`) come
from change network-cost-data and are created by `economic_data.ensureEconomicTables` at every version load.
`economic_scenarios_dialog.py` opens each one as a generic table dialog (`show_TableDialog`), which saves by emptying
and refilling the whole table. The price curves have their own dialog with a graph (`price_curves_dialog.py`). Every
consumer fills its own scenario combo (`reports.fillScenarioCombo`): the cost optimization, the NPV of a version and
the network report; the MCP tools default to the first scenario.

Decision session of 2026-11-30, T1–T6. Runs on QGIS 3.44 and 4.2. The dialog uses the widgets of
`utility_functions/compat.py`; no Qt5/Qt6 difference beyond them. The project DB schema changes (D4, D5); `upgrade.py`
upgrades old projects through `ensureEconomicTables` at the version load.

## Goals / Non-Goals

**Goals:**
- One scenario in view at a time, chosen in one dropdown that the other dialogs follow.
- No edit can change a scenario that is not shown.
- The component table in its final form, so change component-costs adds rows and columns without migrating again.

**Non-Goals:**
- Component types other than the pumps, their sizing and their place in the NPV (change component-costs, T1).
- Costs of single named components (overrides; change component-costs, T6).
- Plant replacements in the sensitivity analysis (a later change, T1).

## Decisions

**D1 – The dialog (T2, T3).** "Economic scenarios" has, from top to bottom:
- the dropdown with "+", "−" and "Save as / copy": icon buttons, with the add and remove icons of project handling and
  the copy icon of "save as" in the table dialogs (`mActionEditCopy`), which the project's "save as" button gets too;
- the form of the main settings, saved with "Save"; no name field: the name is given by "+" or "Save as / copy" and
  shown in the dropdown;
- the tabs "Prices", "Price levels", "Price curves" (the graph and table of `price_curves_dialog`, as a widget) and
  "Trench costs";
- a button "Components…".

Switching the dropdown with unsaved changes asks whether to save them. The info text stays at the top, collapsible.
*Alternative:* separate filtered table dialogs (more windows, the same filtering in each).

**D2 – Active scenario (T2).** A column `active boolean` on `public.economic_scenarios`, true for exactly one row:
- choosing a scenario in the dropdown sets it;
- `economic_data.activeScenario(cur)` returns its ID, or the first scenario when none is marked (old projects);
- `fillScenarioCombo` selects it, so the cost optimization, the NPV of a version and the network report start on it;
- the MCP tools take it as their default instead of the first scenario.

A run keeps the scenario it used in its run parameters, as today.
*Alternative:* a key-value table of project settings (one more table for one value).

**D3 – Row-by-row saving (T3).** Each tab saves only the rows of the chosen scenario: updated by ID, inserted with the
scenario's ID, deleted by ID. Nothing is emptied and refilled. The generic table dialog is no longer used for these
tables.

**D4 – Component table (T5, Q15 of 2026-12-01).** `public.component_costs`, one row per scenario and component type:
- **Columns:** component (type key), size_variable, size_unit, cost_form, a_eur, b_eur, n_exp, size_min, size_max,
  maintenance_pct, lifetime_a, price_year, scope (installed / equipment / unknown), vat (net / gross / unknown),
  confidence (indicative / estimate / quotation), source, license, description; unique (scenario_id, component).
- **Cost of one component:** with cost_form "points", size × the specific investment interpolated between the rows
  of `public.component_cost_points` (scenario_id, component, size, eur_per_unit) on a log-log scale, i.e. a power law
  between two points (Q16: cost curves are close to power laws and the points are sparse; linear where a value is not
  positive); with "power", a + b · size^n.
- **No extrapolation:** outside the first and the last point the nearest point's specific cost holds;
  `outsideRange` names a size outside [size_min, size_max], for the start check and the reports (change
  component-costs). The review of 2026-12-01 warned that a fit through prices of very different sizes and scopes
  must not be extrapolated.
- **Examples (D5):** the technology data of the Danish Energy Agency, licensed CC BY 4.0, 2025 euros, total
  investment (installed):
  - house substations, ground-source and air-to-water heat pumps and gas boilers for a single-family house and an
    apartment complex (Individual Heating Plants, April 2026);
  - district heating heat pumps (air source, waste heat), electric boilers, gas boilers (Generation of Electricity
    and District Heating, August 2026);
  - pit thermal energy storage (Energy Storage); heat exchanger stations of plants and transmission lines,
    140 €/kW (Transport of Energy).
  District heating substations (10-1000 kW, incl. control, shut-off valves and expansion vessel), and tanks (one
  type: buffer tanks 0.15-5 m³ and container storage 1000-20000 m³, the gap bridged by the log-log interpolation,
  about 950 €/m³ at 100 m³) come from the KWW-Technikkatalog
  Wärmeplanung 2026 (dena; rights holder BMWE; CC BY 4.0), total investment incl. installation, price year 2026: the
  Danish storage data had no small buffer tanks.
  The attribution (source, licence, the conversion to €/kW and €/m³) is in the source and licence columns, in
  `economic_data.py` and in README.md. nPro was used as a benchmark only (no licence for reuse). Pumps: 500 €/kW, an
  own estimate. Chillers: no example values. Expansion vessels and valves (sized by Kvs): no example values either
  (decision of 2026-12-01: manufacturer list prices could not be verified); their description says that the
  substation price (KWW, incl. control, shut-off valves and expansion vessel) and the plant prices include them.
- **Upgrade:** for every scenario, a pumps row from the old columns (cost form "power", a = 0, b = `pump_costs_eur7kw`,
  n = 1, its maintenance and lifetime); then the three columns are dropped; scenarios without a type get its row
  without costs (existing scenarios keep their values).
- **Evaluation:** `loadScenario` puts the rows with their points into `scenario['components']`. `network_economics`
  reads the pump item from there, and `sensitivity.applyOverrides` applies the cost factor of the pumps. Only the
  pumps enter the NPV until change component-costs.
- **Old iteration files** keep their saved terms.
- **The component dialog** "Components": a text field explaining the cost forms, the table of the types (component,
  size variable and unit as translated read-only labels; the descriptions translated and saved unchanged unless
  edited), and below it the breakpoints of the selected type.

**D5 – New, copy, delete (T4).**
- **"+"** asks for a name and creates the scenario from `economic_data.EXAMPLE_SCENARIO`: the base settings, the price
  groups with example prices, the price curves, the trench costs and the pumps row. A new project creates its first
  scenario from the same function.
- **"Save as / copy"** copies the scenario with all its rows, components included; the copy is not active.
- **"−"** asks for confirmation, refuses the last scenario, deletes the scenario's rows in every table, and makes the
  first remaining scenario active if it was the active one.
- **A report of a saved run** whose scenario no longer exists names it as deleted and skips the scenario tables.

**D6 – Residual value as a checkbox.** The form shows `residual_value` (boolean) as a checkbox. The system boundary is a
dropdown (automatic, network operator, whole system), the default surface a dropdown of the trench surfaces, and the
electricity profile a field with a "…" button (the current profile check and copy).

## Risks / Trade-offs

- [The upgrade drops the pump columns: an older plugin version opening the project afterwards misses them] → the
  repository is the only installation; the upgrade runs once and logs what it moved.
- [Row-by-row saving of four tables plus the form is more code than the generic dialog] → one small save helper per tab
  (rows by ID), tested on a scenario with a second scenario present that must stay unchanged.
- [Unsaved changes lost on switching the scenario] → the dialog asks before switching or closing.

## Migration Plan

`ensureEconomicTables` at the version load:
1. creates `component_costs` and the column `active`;
2. moves the pump columns of every scenario into a pumps row and drops the columns;
3. marks the first scenario active if none is.

Saved runs keep their terms; their reports read the pumps row of their scenario.

## Open Questions

None.
