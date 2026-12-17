## Context

After a simulation, the version holds per pipe sequence `<seq>` of a bundle the long tables
`line_s_mdot$<seq>` (signed mass flow, segment 1), `line_s_temp$<seq>` (n segments) and `line_s_p$<seq>` (segments
1 = start, 2 = end). It also holds the customers' and plants' connection results (`customer_s_*`,
`energy_plant_s_*`). A period run keeps them per week as `<table>_period<k>`, with the weeks in `periods.json`.
"Show data on map" can already draw the largest `specific_dp` of a line, but it shows no limit and no margin.

Existing pieces this change builds on:
- **Hydraulics:** `hydraulic_balancing.specificPressureLoss` (Darcy–Colebrook, water properties by temperature;
  `waterProperties`) and `cost_model.pressureLoss` / `velocity` (vectorized, Swamee-Jain).
- **Limits:** `model_checks.DEFAULTS` (`v_max_m_s` 3.0, `dp_spec_max_pa_m` 300, `substation_dp_min_bar` 0.5,
  `delta_t_heating_k` 15, `delta_t_cooling_k` 4). The dynamic sizing has its own fields (300 Pa/m, 2.0 m/s) but does
  not save them, because `dynamic_sizing_iter<k>.json` holds only results.
- **Paths:** `cost_model.upstreamPaths(graph, signs, customers)` returns the lines upstream of a node along the
  flow directions of a step.
- **Pairs:** `pipe_pairs.suggestPairs` (the k-th supply with the k-th return of the plants, design temperatures from
  `public.connections.temp`, fallback 70/40 °C).
- **Pipes:** `public.pipes.innerpipediameter`, `piperoughnessfactor`, `p_max_bar`; line → `pipe_bundle_type_id`
  → `bundle_pipes(sequence, pipe_id)`.
- **Validation chain:**
  - `createChildVersion`;
  - the source-file block of `feature_boundaries` (`sourceFileBlock`, a `.prn` with hour, flow and temperature;
    its `applyBoundarySources` binds only the standalone wrapper of an invoked feature, see D9);
  - `representative_periods.PeriodRun` and `PeriodsWidget`;
  - the comparison pattern of `sensitivity.validationResult`.
- **Result display:** query layers and `utilisationRenderer` (classes ≤ 0.5, 0.5–0.8, 0.8–1.0, > 1.0) in
  `statics_result_layers.py`.

Decisions taken with the user (decision session, T1–T8):
- all levels a, b1, b2, b3 (T1);
- every simulated time step, with the minimum and its step stored (T2);
- kg/s stored, kW by a ΔT per pair (T3);
- limits as inputs, the pump limit as a column of `energy_plants` (T4);
- conservative approximation in meshes, validation per line in `<version>_p<k>` (T5);
- a generated sink template with a spike first (T6);
- validation periods as in the cost optimization (T7);
- its own section with a `QTextEdit` description, dialog and layer group (T8).

The change must run on QGIS 3.44 (Qt5) and 4.2 (Qt6).
- The dialog and the description use widgets that exist in both.
- Enums go through `utility_functions/compat.py` (`qt_item_flag`, message levels), as in `statics_results_dialog.py`.
- The renderer reuses the classes of `statics_result_layers`, which already run on both.

## Goals / Non-Goals

**Goals:**
- For each line and pair, a margin of the pipe (a) and the capacity at its end point (b1–b3), each with the
  binding limit and its time step.
- Values that can be traced: every limit with its source, every approximation marked.
- A validation that shows how far the forecast is from IDA Districts.
- A map in the Results and visualization tab, in kg/s or kW, without recalculating when ΔT changes.

**Non-Goals:**
- A hydraulic solve of meshes (the flow split of a new load).
- Capacities that add up: each value assumes one new load at one point.
- Changes to the sizing, the model checks or the cost optimization; a shared limits table.
- The network report and an AI tool (a later change on the same table).

## Decisions

### D1 Allowed flow of a pipe (T1, level a)
For each pipe (line, sequence) and step t, `ṁ_allowed(t)` is the smaller of:
- `ρ(T)·v_max·A`, and
- the flow at which `R(ṁ) = R_max`.

`R` is the specific pressure loss with Swamee-Jain (as `cost_model.pressureLoss`), with `ρ` and `μ` from
`waterProperties` at the pipe's mean simulated temperature of that step. Swamee-Jain differs from Colebrook by
less than 1 %, it is explicit, and it vectorizes. `R(ṁ)` is monotone, so `ṁ_allowed` follows from a vectorized
bisection over all steps at once.

Level a = `min_t (ṁ_allowed(t) − |ṁ_sim(t)|)`, with its step. The utilisation `|ṁ_sim| / ṁ_allowed` at the
pipe's largest flow is stored for the map.
- A pipe already above its limit gets a negative margin and a utilisation > 1.
- The criterion (R_max or v_max) is the one giving the smaller `ṁ_allowed`.

Alternative considered: Colebrook iteration per value (as `specificPressureLoss`). Rejected: exact, but scalar,
and the difference does not change a verdict.

### D2 Paths and the approximation (T5, b1–b3)
A point N is the end node of line L in the direction of the simulated flow. At each step, the paths of the supply
sequence s are `cost_model.upstreamPaths` along the signs of `ṁ_s(t)`. The return sequence r uses the same lines
in the opposite direction.

Δṁ is added in full to every pipe of the upstream set:
- in a tree, this is exact;
- in a mesh or with several feeding plants, the Δṁ splits in reality, so the full Δṁ on each branch is
  conservative.

A line is marked `approximate` when its upstream set at the binding step contains a node with more than one
inflow, or more than one plant. When N's line has no flow at a step (|ṁ| < 1 % of its peak), there is no
direction. That step then uses the graph path to the nearest feeding plant over the network topology, and is marked
`approximate` as well.

A bidirectional pair is computed in the direction the user orders it (s → r). The reversed pair can be added in the
dialog as a pair of its own.

Alternative considered: a linearized network solve. Rejected for this change (T5). It would replace the path
function without changing the table or the UI.

### D3 Levels b1, b2, b3 (T1)
- **b1:** `min over the path pipes of (ṁ_allowed − |ṁ_sim|)` per step, then the minimum over steps. This is closed
  form and needs no bisection.
- **b2 (plant pressure as simulated):** the extra loss of the path is
  `Σ (R(ṁ_i + Δṁ) − R(ṁ_i))·L_i` over the supply and return pipes. It lowers the differential pressure:
  - of N itself: simulated `p_s − p_r` at the end node of L (segment 2 of `line_s_p$`), minus the loss of the whole
    path;
  - of every customer whose path shares pipes with N's: minus the loss of the shared part.
  
  b2 is the largest Δṁ, found by bisection per step, for which all of them stay ≥ Δp_min.
- **b3 (the plant compensates):** the plant raises its pressure difference by the largest added loss of the paths
  concerned, so the customers keep their simulated Δp. b3 is the largest Δṁ for which:
  - the plant's simulated Δp plus that raise stays ≤ `energy_plants.dp_max_bar`; and
  - the larger end pressure of every supply pipe (`line_s_p$s`) plus the raise stays ≤ its `p_max_bar`.
  
  The return pressure is held by the pressure maintenance. The raise lifts every supply pressure of the network, so
  the rating is checked on every supply pipe, not only on the path.

The differential pressures of customers, plants and the node come from the line pressures at that node (supply minus
return), so b2 and b3 need only `p_lines`, and the geodetic part cancels. In a tree, the customers sharing the path
up to line j are those downstream of j; their smallest slack per line comes from one pass per flow pattern, so a
customer's shared loss is the added loss from the plant down to j. Outside a tree, every customer that shares any
path line is checked against the whole path's added loss (conservative). Customers without flow at a step do not
bind.

b2 and b3 are two operating assumptions, so they are not combined into one minimum. The dialog and the layers show
two connection capacities:
- **"without changing the plant":** min(b1, b2);
- **"plant raises its pressure":** min(b1, b3), only when `dp_max_bar` is set.

Alternative considered: a single minimum of b1, b2 and b3. Rejected because b3 assumes what b2 excludes: with a
fixed plant pressure, b3's limits are never reached first.

### D4 Time steps and sources (T2)
The steps are those of the version's line results:
- a period run reads `<table>_period<k>` from `periods.json` (as `cost_model_data`);
- any other run reads its tables, whatever their period.

Unlike `cost_model_data.checkSources`, a run shorter than a year is accepted, because a minimum needs no weights.
The computation is an array per pipe over the steps, using `cost_model_data.series`. For each level the minimum,
its step and (for a period run) the week are stored.

### D5 kg/s and ΔT (T3)
The table stores kg/s only. The kW value is `Δṁ · c_p · ΔT_pair`, with `c_p` = 4.19 kJ/(kg·K). `ΔT_pair` comes
from the dialog:
- default: the pair's design temperatures (`pipe_pairs`);
- fallback: `delta_t_heating_k` (15 K), or `delta_t_cooling_k` (4 K) for a cooling pair.

The layer SQL carries `ΔT_pair` as a constant, so changing ΔT rewrites the layers' sources without a new
calculation. The mean simulated ΔT of each line (mean of `temp$s − temp$r` over the steps with flow) is stored
next to it for information.

### D6 Limits and their source (T4)
- **R_max, v_max and Δp_min** are dialog fields. The defaults are `model_checks.DEFAULTS`, marked
  "default (model checks)"; an edited value is marked "project". The dynamic sizing saves no limits, so it is not
  a source. Its 2.0 m/s default is shown in the field's tooltip so the difference is visible.
- **The plant limit** is the new column `energy_plants.dp_max_bar`, entered in the dialog's plant table. Without
  it, b3 is "not calculated: no plant limit".

The values, sources and ΔT per pair are saved in `versions/<version>/pipe_potential.json`, together with the
results' load time. The dialog marks results as out of date when results were loaded after the calculation, or
when the inputs changed.

### D7 Result table
Version table `pipe_potential`, one row per (line, pair, level), level in `a`, `b1`, `b2`, `b3`. The columns are:
- `lid`, `supply`, `return_seq`, `level`;
- `mdot_kg_s` (minimum margin or capacity), `time`, `period`;
- `criterion` (`R_max`, `v_max`, `dp_min`, `dp_plant`, `p_max`);
- `binding_lid`, `binding_seq`, `binding_cid` (for b2), `binding_epid` (for b3);
- `utilisation` (level a: at the peak), `approximate`, `reason` (why a level is empty);
- `dt_sim_k`.

The table has no geometry. The layers join `lines`. The table is replaced by each calculation, in one
transaction.

### D8 UI (T8)
**The tab section.** In `tab_results_visualization`, a section "Pipe potential" after "map", like the other
sections: a read-only `QTextEdit` with the description and the button `btn_pipePotential`. The description says:
- the four levels and what limits them;
- kg/s vs kW;
- that capacities do not add up;
- the approximation in meshes;
- what a validation does.

Its text is in the `.ts` files (de/en), like the other sections' rich texts.

**The dialog** `pipe_potential_dialog.py` has three tabs:
- "Inputs": limits with source, the pair table with ΔT, the plant limits.
- "Results": a list per line with a, min(b1, b2), min(b1, b3), binding limit, time, approximate; selection and
  zoom as in `statics_results_dialog.py`.
- "Validation": `PeriodsWidget`, "Validate…" for the selected lines, and the table of validations.

Calculate runs a worker (`QRunnable` as `WorkerShowOnMap`) with a progress bar and cancel.

**The layer group "Pipe potential"** holds PostgreSQL query layers:
- "Pipe margin", "Capacity without changing the plant" and "Capacity with plant raise": graduated, kg/s or kW
  as chosen;
- "Utilisation": `utilisationRenderer`;
- "Binding limit": categorized by criterion.

The group is replaced on each calculation, and when the unit or ΔT changes.

### D9 Sink template (T6)
The network build does not use a feature's standalone wrapper (`invoked_<type>s/<Name>.idm`, written by
`templateFiles.WriteTemplateFiles.writeIdm`). It copies only the feature's inner macro (`CopyTemplateMacro`) and
inserts it as `Customer_<cid>`. The boundary source of `feature_boundaries` binds the wrapper's `PMT2mux`
constants, so it acts only in standalone runs, never in the network. The sink therefore has to be a template
macro of its own.

`utility_functions/sink_template.py` generates, per bundle type of a pair, a customer template "pipe potential sink
<bundle>". Its macro holds, for each connection of the bundle, a `PMT2mux` on the macro's terminal whose mass flow
`M` is bound to a `SOURCE-FILE` inside the macro (the block of `feature_boundaries.sourceFileBlock`):
- on the supply connection, the column for Δṁ drawn;
- on the return connection, Δṁ fed back at `T_supply − ΔT_pair`;
- on the other connections of the bundle, zero.

The `.prn` path is written into the macro of the validation version's copy.

The template's rows in `public.connections` are **pressure-controlled** (`p` set, `mdot` empty), and their
`boundary_mode` stays `constant`. The standalone invoke step, which runs for every customer, then fixes the
pressure in the wrapper while the macro fixes the flow, so the flow is never fixed twice. The template is created
once per bundle type and reused.

The rows are marked as generated (`description` prefix `pipe_potential_sink`), so that:
- the template dialogs list them under their own name; and
- the topology skips them in ordinary versions (they only occur in `_p<k>` versions).

**Spike** (task 6.1, before the rest of the validation): build such a macro by hand in an NMF and a Modelica project.
Run the standalone invoke and a network run with the two opposite mass-flow boundaries, and check flow and pressure.
If IDA rejects it (for example a singular system), the fallback is a copy of the nearest customer's template, used
only when it can carry the macro-internal source. Otherwise the validation of that line is refused with the reason.
Groups 2–5 (calculation, table, dialog, layers) do not depend on the spike and come first.

### D10 Validation (T5, T7)
"Validate…" on the selected lines runs one after the other. For each line L:
1. Create the child version `<version>_p<k>` (`createChildVersion`, next free k).
2. Insert a customer with the sink template at L's end point, and run the plugin's topology on the child version.
3. Write the `.prn`: Δṁ* = the chosen capacity (min(b1, b2) by default, or min(b1, b3)), constant over the period.
4. Build the network model and run `PeriodRun`, then load the results.

The periods come from the `PeriodsWidget` (T7):
- default: the base run's weeks (`periods.json`);
- after an annual run: three representative weeks plus the week of t\*, if it is not among them;
- optionally: a whole year.

Weights are not used.

The comparison, in the form of `validationResult`, contains:
- the forecast Δṁ*, its binding criterion and t\*;
- in the child version at t\*: the utilisation of that criterion (R/R_max of the binding pipe, Δp_min/Δp of the
  binding customer, Δp/dp_max of the plant);
- per criterion over all simulated steps: the largest utilisation and its step, which shows whether another limit
  or hour becomes binding;
- the error of the forecast: `100·(utilisation − 1)`;
- the versions, and the note when the periods are a sample after an annual run.

The comparisons are saved in `pipe_potential.json` per line.

### D11 Upgrade of old projects
On every version load, `upgrade.py`:
- creates `pipe_potential` if it is missing; and
- adds `energy_plants.dp_max_bar numeric` (NULL) with `ADD COLUMN IF NOT EXISTS`.

`DB_versionTablesDefault.txt` gets both, so new versions match. Old versions get an empty table and no plant
limit, so b3 is not calculated until a limit is entered. Nothing is migrated, and nothing is deleted on rollback:
an older plugin ignores the table and the column.

## Risks / Trade-offs

- **[The spike fails, and a wrapper without an inner model does not run]** → Fallback: a copy of a customer
  template with mass-flow connections (D9). Lines whose nearest customer is pressure-controlled are refused with
  the reason. Calculation, table and layers do not depend on the validation.
- **[Strongly meshed networks underestimate the capacity]** → Marked `approximate`, and the description says so.
  The validation measures the gap. A solve can replace D2 later.
- **[Runtime of b2/b3 on annual runs with many lines]** (lines × steps × bisection) → Vectorized over the steps;
  the bisection stops at 1 % of Δṁ; steps with zero load are skipped. Worker with progress bar and cancel.
- **[Missing output `p_lines`]** → Each level that cannot be computed gets its
  `reason` ("outputs missing: …"), as `model_checks.outputsMissing` does. a and b1 need only mdot and temp.
- **[Users add up capacities of several points]** → Tooltip, description and report text say that each value
  assumes one load at one point.
- **[The limits differ from the dynamic sizing's (2.0 vs 3.0 m/s)]** → The source of each value is shown, and
  the tooltip names the sizing's default. A shared table is out of scope.
- **[Generated sink templates show up in the project's template lists]** → Marked as generated, named after the
  bundle type, and reused instead of duplicated.

## Migration Plan

`upgrade.py` creates the table and the column at the next version load (D11). No data is migrated. Rollback: the
older plugin ignores both, and generated sink templates stay as ordinary rows without harm.

## Open Questions

None. The template question is resolved by the spike (task 1), with the fallback decided in D9.
