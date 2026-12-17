## Context

- The connections (`public.connections`: type, `p_ctrl`, temp, p, mdot, description) hold the constant boundary values of a
  template's network side. `update_boundaries.py` writes them into the template's PMT2 mux as constants
  `"<ident>_M"` / `"<ident>_P"` and the temperature at `term_a`, where `<ident>` is
  `<conn_bundle_type_id>_<conn_type_seq>_<conn_type_id>_<conn_seq>`.
- "Invoke features" copies a template per feature into `versions/<version>/invoked_<type>s/` (`invokeOneFeature`) and
  "Simulate" runs these models alone (`simulateInvokedFeatures`, `WorkerSimulateFilesAPI`).
- A network run stores per plant and connection `energy_plant_s_temp$<ident>`, `…_mdot$<ident>`, `…_p$<ident>` and the
  plant power `…_power$…`, with the same `<ident>`; a period run keeps them per week as `<table>_period<k>` and writes
  `periods.json`.
- The plugin already writes IDA `SOURCE-FILE` components into models and links their columns (`files.py`, the customer
  load files of `required_load.py`).
- The sensitivity analysis (`sensitivity.py`, `sensitivity_widget.py`) estimates variants by re-pricing a base run and
  validates chosen variants by a cost optimization with `max_iter = 0` into `<version>_v<k>`.
- QGIS 3.44 (Qt5) and 4.2 (Qt6): the new dialogs use only widgets already used elsewhere, enums through
  `utility_functions/compat.py`.

## Goals / Non-Goals

**Goals:**

- A connection's boundary from a constant, a `.prn` file or the latest run, for standalone features.
- Plant concepts compared by NPV within minutes per concept, crossed with the price and cost variants, with the
  standalone estimate's limits made visible and a full simulation for the pairs that matter.

**Non-Goals:**

- Customer concepts (central against decentral): a later change; the data structure allows them.
- Re-sizing the pipes for a concept in the estimate: the network is the base run's; a validation may run a cost
  optimization later, this change validates with `max_iter = 0`.
- Boundaries of features inside a network build: there the connections are coupled, not boundaries.
- CSV files or imported measurements as sources (possible later as converters to `.prn`).

## Decisions

**D1 Source per connection, stored on `public.connections`.** New columns `boundary_mode` (`constant` | `file` | `run`,
default `constant`), `boundary_file` (path, relative to the project folder when inside it), `boundary_col_flow` (column
of mass flow or pressure, following `p_ctrl`) and `boundary_col_temp`. `upgrade.py` adds them
(`addMissingColumns`); existing rows stay `constant`, so old projects behave as before. The connections dialog gets a button
"Boundary sources…" opening `boundary_sources_dialog.py`: every connection with the mode as a dropdown and, for `file`,
a file choice and two column dropdowns filled from the file's header. It saves only the four columns, because the
connections table is saved by position together with the template update (`update_boundaries.py`). *Alternative:* a per-feature table (rejected in the decision session, T7: "latest run" is per
feature anyway; per-feature measured files are a later calibration case).

**D2 One model mechanism for both time-series modes.** At invoke, a connection in mode `file` or `run` gets a
`SOURCE-FILE` component in the invoked wrapper model (the `PMT2mux` per connection outside the plant macro), reading a
generated `.prn` with hour, flow and temperature; the mux binds `|M_var|`/`|P_var|` and the `term_a` inflow
temperature to it (`:B (:MACRO "<ident>_src" FLOW)`) instead of the constant `"<ident>_M"`/`"<ident>_P"` and the fixed
temperature. Both modes write that file (`invoked_<type>s/<Type>_<id>_<ident>.prn`): `run` from the result tables, with
the opposite sign of the mass flow (the results count the supply leaving the plant positive, the wrapper's mux meets the
plant's mux); `file` from the chosen columns, a supply's design-positive mass flow negated as the constants are. One
reader, and the coverage check in one place. A run also sets the invoked model's period to the run's. The template files in the project stay unchanged: the source is applied to the invoked copy only.
*Alternative:* an IDA schedule or table component (no reuse in the plugin; `SOURCE-FILE` is already written and linked).

**D3 Time axis.** A source file must cover the simulation period of the invoked model; a shorter file is refused at invoke
with the period and the file named. Units are fixed and named in the dialog: kg/s, Pa, °C. The start-up days before a
period have no results of their own: the series file repeats the period's first day for them (as the period run starts
its weeks from a steady state).

**D4 Concepts per version.** `versions/<version>/plant_concepts.json`: a list of concepts, each with `name`,
`description` and `features`: `[{type: 'energy_plant', id, template, parameters: {name: value}}]`. Concept 0 is the base
design and is not stored. A concept naming a plant that no longer exists is shown as invalid and skipped by the run.
`utility_functions/plant_concepts.py` holds load, save, validation and the estimate (no Qt).

**D5 Same connection layout.** A concept's template must offer every connection of the base plant (matched by
`conn_type_id` and `conn_seq`), because the boundary series come from those connections. The concept dialog lists only
templates whose bundle type fits and says why others are missing. *Alternative:* map connections by role (supply /
return) between different bundle types (more freedom, but ambiguous for plants with several circuits).

**D6 Parameters.** The parameters a concept can set are the mapped parameters of its template (`public.model_parms` with
the template's macro). In the standalone run they go into the invoked model like the feature's mapped values; the
components' sizes use the same values (`featureParameters` of component-costs).

**D7 The estimate.** For each checked concept and each period of the base run (one period for a full-year run):

1. invoke the concept's plants with mode `run` forced on every connection (whatever the template says) and the base
   version's series of that period;
2. simulate them, in parallel with the existing worker and its limit on parallel IDA runs;
3. read the plant's results (temperatures, mass flows, power, energy use per carrier) from the invoked models' outputs;
4. the concept's NPV = the base evaluation with, for the replaced plants only, the component items of the concept's
   template (`componentItems` for the concept's features), its maintenance and its energy per carrier weighted by
   `periods.json`; pipes, trench, network pumps, losses and penalties stay those of the base run.

Re-pricing under every variant of the analysis (`applyOverrides`) needs no new simulation (T5).

**D8 Deviation check.** Per concept and period, hour by hour: the supply temperature delivered against the base run's,
and the heat delivered against the base run's. A concept is flagged "needs validation" when the supply temperature is
more than 1 K below the base for more than 5 % of the hours or the heat is more than 2 % below the base over the
(weighted) year. The three thresholds are run settings with these defaults and are saved with the results. The
comparison uses the time steps of the concept's run, which saves more sparsely than the network run; the base run is
interpolated onto them. A supply temperature counts only while its connection carries more than 1 % of the plant's peak
flow in the base run: without flow the temperature is not the plant's.

**D9 Results.** `sensitivity.json` gets `concepts`: per concept its plants, flag, deviation figures and the NPV per
variant. The tab and the report show concepts as rows: NPV of the base variant, minimum, median, maximum over the
variants, the share of variants it wins, and the variants where the best concept changes (`flips` over concepts). The
report states that the estimate keeps the base run's network.

**D10 Validation of a pair.** "Validate…" offers (concept, variant) pairs. The validation version `<version>_v<k>` is the
base copied, the concept's plants switched to their templates with the concept's parameters written as the features'
mapped values, then the existing validation run (`max_iter = 0`, the variant's overrides). `validationResult` compares
the concept's estimated NPV with the simulated one.

**D11 A template's entries.** When a concept picks a template, `detectComponents` and the energy-use detection add its
entries to `components.json` and `energyUse.json` if missing, with the field `concept_only: true` while no plant of any
version uses the template; the component and energy-use dialogs mark such entries. A run with the template in a network
clears the mark (the loaded version decides).

## Risks / Trade-offs

- [The estimate misses network feedback: a plant with another supply temperature changes losses, flows and comfort] →
  the deviation check flags such concepts; the report says that the network is the base run's; the validation simulates
  the pair with the network.
- [The `SOURCE-FILE` outputs cannot be linked to the PMT2 mux like the constants in every template] → first task: a
  test (ida) on the default plant template with mode `run` and `file`, comparing a standalone run against the network
  run it was fed from; the build refuses a template whose mux lacks the constants, naming it. Spike result: the link
  works and the standalone plant reproduces the network's flows and supply temperature. The rewritten wrapper, form
  and sf-macro must keep the plugin's encoding and CRLF line ends, because IDA stops on a model with bare LF ("No
  method in generic function VERSION ... NIL"). A model saved by IDA carries `:V` values and extra attributes such as
  `:IE` on FROM-TIME, which the rewrite tolerates. The SOURCE-FILEs sit in the feature's sf-macro, and the wrapper
  binds them with `(:SYSTEM "sf-macro" ...)`.
- [Start-up days without results] → the first day repeated (D3); the deviation check skips the start-up days.
- [Many runs: concepts × periods] → parallel workers within the existing limit; standalone plant models run in minutes;
  the run shows the count before it starts.
- [Concept templates enlarge the project's lists] → `concept_only` marks; entries of a template without features cost
  nothing in the base NPV.
- [A concept's template with another connection layout] → only fitting templates offered (D5).

## Migration Plan

`upgrade.py` adds the four columns to `public.connections` at every version load; existing rows get `constant`, so an
old project builds and invokes exactly as before. A project without `plant_concepts.json` has no concepts; an old
`sensitivity.json` without `concepts` loads as before. Rollback: the columns are ignored by older plugin versions.

## Open Questions

None. The decision session (T1–T12) settled the scope; D5 (same connection layout) and D8 (thresholds) are proposals of
this design for confirmation.
