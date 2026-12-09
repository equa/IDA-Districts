## Why

The sensitivity analysis varies prices, interest and cost factors, but always for the same plants. The question users bring
to a concept study is another one: does an air heat pump, a ground-source heat pump or a gas boiler give the lowest NPV for
this network, and does the answer still hold when electricity or gas get dearer? Since change component-costs the NPV holds
the plant equipment and since plant-energy-costs the simulated energy per carrier, so a plant concept can be priced; what
is missing is a way to simulate it without hours of network runs per concept. The connections of a template have constant
boundary values only, so a plant cannot be simulated on its own against the load it really sees.

## What Changes

- **Boundary sources of a connection.** The connections dialog gets a source per connection: "constant" (today's values of
  mass flow or pressure and temperature), "source file" (an IDA `.prn` time series, columns picked by name) or "latest
  simulation run" (the version's last network results at that connection, per feature). The source applies to invoked
  (standalone) features; the network build is unchanged.
- **Plant concepts.** A concept gives one or more energy plants of the version another plant template and, optionally,
  other values of mapped parameters (`public.model_parms`). The sensitivity tab lists the concepts (checkbox, new, edit,
  copy, delete); a concept dialog edits them. Concepts are stored per version in `plant_concepts.json`.
- **Estimate of a concept.** Each concept's plants are invoked and simulated standalone with the base version's latest
  run as boundary (per representative period when the base run used periods, weighted by `periods.json`). The plant's
  NPV terms (investment, maintenance, energy per carrier) replace those of the base plant; the network terms stay those of
  the base run. An hourly check of the delivered supply temperature and heat against the base flags a concept "needs
  validation".
- **Crossed with the variants.** Every concept is evaluated under every price and cost variant of the analysis without
  another simulation; the results show the NPV per concept and variant, the share of variants each concept wins and the
  variants where the ranking flips.
- **Validation.** A chosen (concept, variant) pair runs as a full network simulation into `<version>_v<k>`, as the existing
  validation does, and the report compares estimate and simulation.
- **Lists of a concept's template.** A template picked by a concept gets its component and energy-use entries detected
  into the project's lists (`components.json`, `energyUse.json`), marked as used only by concepts.
- Customers are not part of this change; the concept structure (feature type, id, template, parameters) is kept general
  so that customer concepts can follow.

## Capabilities

### New Capabilities

- `feature-boundaries`: the boundary source of a connection (constant, source file, latest simulation run), its storage,
  the series files written at invoke and the time-series input of the invoked model.
- `plant-concepts`: concepts of energy plants (templates, mapped parameters), their storage and dialog, the standalone
  estimate with the boundary from the base run, the hourly deviation check and the detection of a template's entries.

### Modified Capabilities

- `cost-sensitivity`: the results cross concepts with the variants (NPV per pair, win share, ranking flips); the
  validation takes a (concept, variant) pair and builds the concept's plants into the validation version.

## Impact

- Code: `update_boundaries.py` and the connections dialog in `districts.py`; `utility_functions/invoke.py` and
  `utility_functions/files.py` (SOURCE-FILE in the invoked model); new `utility_functions/feature_boundaries.py`,
  `utility_functions/plant_concepts.py` and `plant_concepts_dialog.py`; `sensitivity_widget.py`,
  `utility_functions/sensitivity.py`, `cost_optimization.py` (validation of a concept), `iteration_report.py`;
  `component_list.py` and `energy_use.py` (marking entries of concept templates).
- Database: columns of `public.connections` for the source (mode, file, column names), added by `upgrade.py`.
- Files: `versions/<version>/plant_concepts.json`; series files of invoked features under
  `versions/<version>/invoked_energy_plants/`; `sensitivity.json` gains the concept results.
- Simulation load: one standalone plant run per concept and representative period; full network runs only for
  validations.
