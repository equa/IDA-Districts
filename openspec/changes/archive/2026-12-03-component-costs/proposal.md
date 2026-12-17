## Why

The NPV of the cost optimization and of the network report contains the pipes, the trench, the network pumps and the
bought energy. The equipment of the plants and the substations is missing: heat exchangers, boilers, chillers, heat
pumps, tanks, valves, expansion vessels. For comparing network concepts, e.g. central plants against decentral heat
pumps in the substations, these costs decide. The review of the cost report (2026-11-24, point 6) asked for a cost
structure that keeps such concepts comparable. Change economic-scenario-ui provides the table `component_costs` with the
cost function *a* + *b* · size^*n* per component type and scenario; it holds the pumps only.

## What Changes

- **A component list per project,** `<project>\components.json`, like the energy-use list:
  - detected from the plant and customer templates, editable in a dialog;
  - each entry has a stable name, the feature kind (plant or customer), the template, the component and its type;
  - its size source is one of: a parameter, a formula of parameters, a simulated peak, or a count;
  - its stage rule is "grows in steps" or "sized for all stages".
- **Sizes:**
  - from the template parameter where it is a usable rating: heat exchanger QRat, heat pump Q_cond_1 · nUnits, tank
    π · rTank² · hTank, expansion vessel vol, valve Kvs;
  - otherwise from the simulation: pumps from their peak electric power, ideal boilers and chillers (QMax at the
    "unlimited" default) from their peak heat or cold into the network;
  - valves from their Kvs (m³/h).
  - The detection proposes the source, and the user can change it.
- **Costs:**
  - per entry and feature, from the cost function of its type in the active scenario, or from an override of that
    single component;
  - `component_cost_overrides` holds one row per scenario and component: investment, and optionally maintenance and
    lifetime;
  - the component dialog of economic-scenario-ui shows the types (all of them now) and the overrides.
- **NPV:** the components are in the simulated NPV of every iteration and of the network report, with their investment,
  replacements, residual value and maintenance in the existing parts "investment", "residual value" and "maintenance".
  In a network built in stages, each component is bought at its first stage and either enlarged per stage or bought
  once at its largest size, by its stage rule.
- **Cost model:** its step changes only the components whose size depends on the pipes, i.e. the pumps (as now); all
  others are constant within the step.
- **Reports:** a component table per type (entries, size, cost function, investment, maintenance, overrides marked) and
  the components in the purchase table.

## Capabilities

### New Capabilities
- `component-costs`: the component list (detection, size sources, stage rule), the cost per component (type function,
  overrides), the components in the NPV, the cost model and the reports.

### Modified Capabilities
<!-- None in openspec/specs: the component dialog belongs to economic-scenario-editing, which is not archived yet, and
     network-stages has no requirement on components; both are covered by requirements of `component-costs`. -->
- `economic-scenario-editing` (change economic-scenario-ui): its component dialog shows every type and the overrides.

## Impact

- New `utility_functions/component_list.py` (detection, sizes, `components.json`) and `component_list_dialog.py`.
- `economic_data.py` (component types with example values, the overrides table), the component dialog of
  economic-scenario-ui, `network_economics.py` (component items per feature, sizes from parameters and results),
  `network_stages.py` (stage rule), `economics.py` (purchases per item), `cost_model_data.py` (pumps per entry),
  `iteration_report.py` and `reports.py` (component tables), `sensitivity.py` (a cost factor for components), plus
  translations and tests.
- Project DB schema: the table `public.component_cost_overrides`, and example rows of the new types in
  `component_costs` for new scenarios; old scenarios get the types without costs (empty *b*), named as missing by the
  start check and the reports.
- Depends on economic-scenario-ui, which is implemented first.
