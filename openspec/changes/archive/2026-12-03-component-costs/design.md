## Context

The NPV (`network_economics.evaluateVersion`, `economics.netPresentValue` / `stagedNetPresentValue`) contains:
- investment items for pipes per pipe type and trench per surface;
- one pump item: the sum of the peak electric power of the network pumps × €/kW;
- the bought energy.

Change economic-scenario-ui moves the pump costs into `public.component_costs`: one row per scenario and component type,
with a size variable, *a* + *b* · size^*n*, maintenance and lifetime.

The templates hold the equipment as IDA components. Their rating parameters, from `lib/Components` of IDA Districts:

| Type | Rating |
|---|---|
| `hx` | QRat [W] |
| `BOIL1CIRC`, `CHIL1CIRC` | QMax [kW], default 99'999 = unlimited |
| `HP_B2B` | Q_cond_1 × nUnits |
| `TANKSTRAT` | π · rTank² · hTank |
| `ExpVess2` | vol [m³] |
| `VLVKV2BID` | Kvs [m³/h], flow factor at full opening |
| `PUMP` | pSetMax only |

The default templates use ideal plants (QMax unlimited).

Decision session of 2026-11-30, T8–T13. Runs on QGIS 3.44 and 4.2. The dialogs use the widgets of
`utility_functions/compat.py`; no Qt5/Qt6 difference beyond them. The project DB schema changes (D5); `upgrade.py`
upgrades old projects through `ensureEconomicTables` at the version load.

## Goals / Non-Goals

**Goals:**
- The NPV contains the equipment of plants and substations, so that network concepts can be compared.
- Sizes from what is installed (template parameters) where that is defined, from the simulation where it is not.
- The cost model stays as accurate as now.

**Non-Goals:**
- Changing template parameters from the plugin, e.g. setting QMax (T12 c rejected: a modelling decision).
- Estimating component changes in the cost model's step other than the pumps (T9).
- Plant replacements in the sensitivity analysis (a later change).

## Decisions

**D1 – Component list (T8).** `<project>\components.json`, by `utility_functions/component_list.py`, reuses the list
functions of the network pump and energy-use lists (`templateEntries`, `mergeDetection`, `markMissing`, `removeEntry`).
Each entry has:
- `name`: stable, default `<feature>_<template>_<component>`;
- `feature` (`energy_plant` or `customer`), `template`, `component`, `type` (a key of `component_costs`);
- `size`: `{'source': 'parameter' | 'formula' | 'peak' | 'count', 'expr': ..., 'unit': ...}`;
- `stage_rule`: `'steps'` or `'all_stages'`;
- `source`: found or user.

The detection reads the templates (`parseTemplate`) and proposes these entries:

| IDA type | Component type | Size | Stage rule |
|---|---|---|---|
| `hx` in a customer template | heat exchanger (substation) | parameter QRat (kW) | all stages |
| `hx` in a plant template | heat exchanger station | parameter QRat (kW) | steps |
| `HP_B2B` | heat pump brine-to-brine | formula Q_cond_1 · nUnits (kW) | steps |
| `TANKSTRAT` | tank | formula π · rTank² · hTank (m³) | all stages |
| `BOIL1CIRC` | boiler | parameter QMax (kW); "peak" of the plant's heat into the network when QMax ≥ 99'999 or unset | steps |
| `CHIL1CIRC` | chiller | as the boiler, with cold | steps |

Valves (`VLVKV2BID`) and expansion vessels (`ExpVess2`) are not proposed: the substation and plant prices include them
(economic-scenario-ui, decision of 2026-12-01); the user can add them. The heat pump's `Q_cond_1` is a parameter of
its model resource (`(:RES :N |model| :V "HP_B2B_MODEL")`): taken from a `DB-RESOURCE` block in the template's files
(its folder and the template file beside it), else from IDA's `lib/districts/dbdata.lsp` (the number after the first
dimensioning point). Parameters a template does not set take IDA's defaults (QRat 10000 W, QMax 99'999 kW, nUnits 1,
rTank 0.55 m, hTank 1.2 m).

The network pumps stay the single pump item of the evaluation (D7); they are not entries of the list. A dialog
("Component list…", from the dialog Components) lists the entries and lets the user add, remove and change them,
including the size source and the stage rule.
*Alternatives:* fixed types on the network features only (no heat pumps or tanks); a manual list (sizes don't follow
the model).

**D2 – Size per feature (T11, T12).**
- **parameter / formula:** evaluated from the feature's parameter values: the template's values, overlaid with the
  values the parameter mapping (`public.model_parms`, dialog "Parameter mapping") gives the feature, e.g. QRat of the
  substation = the customer's `"load_w"`. Only mappings into the template itself (macro `:FEATURE`) towards IDA count,
  evaluated as the model build does (`invoke.substituteFields`, `utility.safe_eval`); names compare case-insensitively
  (the mapping may write RTANK for the template's rTank); an expression that cannot be evaluated leaves the template's
  value. A formula is a small expression over parameter names (+, −, ·, /, π, powers), parsed without `eval`.
- **peak:** the maximum over the simulated steps of the plant's heat or cold into the network (`connectionHeatFlows`,
  per plant), or of the pump's electric power. A run over representative weeks takes the maximum over its weeks, and
  the report says so.
- **count:** a fixed number per feature.

A missing parameter or a failed formula gives no size: the entry is costed at 0 and the start check and the report name
it.

**D3 – Cost per component (T5, T6).**
- **Investment:** `componentCost` of its type in the scenario (breakpoints interpolated without extrapolation, or
  *a* + *b* · size^*n*; economic-scenario-ui D4), times the scenario's component cost factor, which the sensitivity
  analysis can vary. A size outside the type's validity range (`outsideRange`) is named by the start check and the
  reports.
- **Maintenance and lifetime:** from the type.
- **Overrides:** `public.component_cost_overrides` (id, scenario_id, component name, feature id or empty for every
  feature, investment_eur, maintenance_pct, lifetime_a; an empty field takes the type's value) replaces the type's
  values for that component.
- **Items:** one investment item per entry, its cost the sum over the features of its template, with the cost per
  feature kept (`feature_costs`): 40 customers × one heat exchanger = one item with 40 costs. A stage's item holds only
  its own features, so the difference to the previous stage is the cost of the new or enlarged components; the saved
  terms stay small.

**D4 – NPV and parts (T9, T13).** The items join the existing investment items. Their investment, replacements and
residual value go into "investment" and "residual value", their maintenance into "maintenance". The NPV parts, the bar
chart and the iteration table keep their columns.
*Alternatives:* a new part "components" (the pumps either change parts or stay apart); a part per type (crowded,
different per project).

**D5 – Example values and old scenarios.** New scenarios (`createScenario` of economic-scenario-ui) get example rows for
every type, each labelled `example`; the sources are listed in `economic_data.py` with the existing example sources.
Old scenarios get the type rows without costs (empty *b*), following the rule that existing projects keep their
values: the start check of the cost optimization and the reports name the types without costs. The overrides table is
created empty.

**D6 – Stages (T10).**
- **"steps":** bought at the start of the stage the component first appears in, for its size there. A later stage
  whose size is larger buys *f*(new) − *f*(old) at its start, with its own lifetime and replacements, like the pumps
  today.
- **"all_stages":** bought once at its first appearance, for its largest size over the stages it exists in: in
  `stagesNpv` each feature's cost is its largest over the stages, so a feature new in a later stage stays in that stage
  and `newItems` gives the difference.

**D7 – Cost model (T9).** The cost model's step prices no component investment: the pump investment was never part of
the step (only the pump energy), and the other components are constant within the step and leave the ΔNPV of a line
unchanged. The pumps stay the single item of the evaluation, the cost function of the type "pumps" on their total
simulated peak power; costs of single pumps (overrides) are not possible.

**D8 – Reports (T13).**
- **Component table per type:** entries, features, size with its source, cost function, investment, maintenance;
  overrides marked; entries without a size or without costs named.
- **Purchase table:** each component's purchases and enlargements, by year.
- **Old runs:** they keep their saved terms and show no component table.

## Risks / Trade-offs

- [Formulas over parameter names depend on IDA's component parameters] → the detection's formulas are tested against
  the parameter names of the installed IDA version, and a missing name gives "no size", named in the report, not an
  error.
- [Peak sizes from representative weeks can miss the year's peak] → the report names the source. The user can switch
  the entry to a parameter once QMax is set in the template.
- [Many items (one per feature and component) slow the NPV] → the items are summed per type, stage and stage rule
  before the present-value calculation; the report keeps the counts.
- [Old scenarios without component costs give a lower NPV than new ones] → the start check and the reports name the
  types without costs, so a comparison across projects is visibly incomplete.

## Migration Plan

`ensureEconomicTables` at the version load:
1. creates `component_cost_overrides` (copied and deleted with its scenario);
2. adds the component type rows without costs to old scenarios (economic-scenario-ui).

`components.json` is created by the detection at the first use (cost optimization, network report, component
dialog), like `energyUse.json`. Saved runs keep their terms.

## Open Questions

None.
