## Context

- A child version is a schema copy of its mother (`hydraulic_balancing.createChildVersion`, `copy_schema`). The link
  is `public.versionhandling.id_base`; `db.getParentVersion` returns the mother when its schema exists.
- Rerunning topology or pipe laying empties `lines`, `customers`, `energy_plants`, … with TRUNCATE
  (`utility_functions/topology.py`, `ida_pp_dialog.py`). A child's ids then have nothing in common with its mother's,
  and its lines can be split at other points.
- The only comparison today is `layer_visualization.stylePipeDiameterDifference`, which matches by `id`.
- Results are per-element time series tables (`line_s_temp$<seq>`, `line_s_qamb`, `customer_s_<output>$<conn>`, …)
  with a `fid`. Which tables exist depends on each version's requested outputs.
  `version_kpis.resultsBasis` tells `full_year`, `periods`, `simulated_period` or `none`.
- The NPV of a version: `cost_optimization.versionNpvRow` with the inputs of `version_npv_dialog.defaultInputs`.
  The Version NPV dialog and the cost optimization compute it the same way.
- The decisions were taken in a decision session (T1–T7). They are the decisions D1–D7 below.
- Platforms: QGIS 3.44 (Qt5) and 4.2 (Qt6). The dialog uses the enums of `utility_functions/compat.py`. Memory
  layers (`QgsVectorLayer(..., 'memory')`) and the categorized and graduated renderers exist unchanged in both.

## Goals / Non-Goals

**Goals:**
- Show on the map what each generation of the ancestor chain added, removed and changed, also after a topology
  rebuild.
- Show result differences between the loaded version and one generation of the chain.
- Show a table and a report with the KPIs and the NPV of every generation, all with the same scenario and the same
  inputs.

**Non-Goals:**
- No comparison of siblings or of two free versions on the map. `compare_versions` (key figures) already covers that
  for the AI connection.
- No staged NPV (`stagedNpv`) in the comparison: each generation is evaluated as its own network.
- No stored comparison: nothing is written to the database or the version folders, except the report file.
- No time series plots of the differences: they are aggregates per element.
- No comparison of the templates' contents beyond "another template" or "another load".

## Decisions

### D1 Scope: the ancestor chain (T1)
The chain is g0 (the chosen ancestor) … gN (the loaded version), read along `id_base`. The ancestor picker lists
only the ancestors whose schema exists, and the default is the direct mother. A version with no mother cannot
compare (the button stays enabled and the dialog tells why). The color ramp has N+1 steps (the project's ramp,
`rampColor`, as the Δd style uses). The legend reads `g<k> <version>`, or `<version> (<start year>)` when the
version is a stage in the 'Stages' table of g0: stages are the children of the version holding the table
(`version_npv_dialog.defaultInputs`).
*Alternatives:* a single pair (child–mother) gives a one-color "ramp". A free pair has no direction for "extension".

### D2 Geometric matching (T2)
All in PostGIS, in `version_comparison.py`, as SQL on the version schemas (the same SRID within a project).
- **Lines, origin generation.** Start from the lines of gN. For k = N-1 … 0, cut the pieces that are still open
  against `ST_Buffer(lines of gk, tol, 'endcap=flat')` (`ST_Intersection` / `ST_Difference`, prefiltered with
  `ST_DWithin` on the GiST index). A part outside the buffer belongs to generation k+1. A part inside goes on to
  k-1. What is still covered after g0 belongs to g0.
  An old line covers a piece only where it runs along it: its buffer counts only if its overlap with the piece is
  longer than `least(4 tol, 0.6 × piece length)`. A crossing or a branch touching the line overlaps by about 2 tol
  (a union of all buffers would mark half a buffer width of a new branch as old). The same rule makes the partner
  of a line.
  "First appears" therefore means: present without a break since that generation. A line that was removed and
  added again counts as new.
- **Line, attribute partner.** Each piece keeps the line of the older generation whose buffer contains it. At a
  junction, where two buffers overlap, the longer overlap wins. This is the source of Δ pipe bundle and Δd and of the
  result partner.
- **Removed and added.** For each pair (gk, gk+1), the parts of gk's lines outside the buffer of gk+1's lines are "removed in
  gk+1". The same rule applies to points.
- **Points.** Customers and plants are matched to the nearest point of the older generation within `tol_point`
  (`ST_DWithin`, one partner each, the nearest first). A point without a partner is new in that generation.
- **Tolerances.** `tol` = 0.5 m and `tol_point` = 2 m. Both can be changed in the dialog and are kept in the QGIS
  settings (no project data).
- Lines are matched only to lines of the same network (`lines.network`; the project has no network kind column), so
  two networks in the same street do not match each other.
- An outside part shorter than `tol` counts as covered, so a slightly shifted line leaves no slivers.
*Alternatives:* whole lines by percentage overlap would draw a line that is half old and half new in one color.
Matching by `id` breaks after every rebuild. `network_stages.lineMatches` (a line lies on an older one with a share
of 99 %) is the stricter rule of a stage chain, where lines may only be split, never extended; it cannot give pieces
and stays separate.

### D3 Memory layers, recomputed on every run (T3)
`version_comparison.compare(cur, chain, options)` returns plain data (WKT and attributes). The dialog builds memory
layers from it in the group "Version comparison", which is removed and created again on every run (like
`statics_result_layers.resultGroup`):
- `comparison_lines` (pieces: `generation`, `version`, `partner_id`, `bundle`, `partner_bundle`, `d`, `d_partner`)
- `comparison_points` (customers and plants: `kind`, `generation`, `partner_fid`, changes)
- `comparison_removed` (lines and points)
- `comparison_results` (D5)

The layers are not saved in the QGIS project: reopening the project means running again.
The same function feeds the table, the report and the MCP tool, so there is one piece of SQL.
*Alternatives:* tables in the version schema would go stale, need `upgrade.py`, and be copied into every child.
Query layers would rerun the cutting on every redraw.

### D4 Changed elements
These are compared between the loaded version and the generation picked for the results (D5), so the map shows one
pair:
- a piece whose bundle differs from its partner's (Δd of the chosen pipe sequence, as the Δd style does)
- a customer whose template or load attributes differ
- a plant whose template differs

They are drawn on top of the extension.

### D5 Result differences: one map pair, all generations in the table (T5)
- The map pair is gN and one gk picked in the dialog (default gN-1).
- The quantities offered are those whose result tables exist in both versions:
  - minimum supply temperature at the customer (`customer_s_temp$…`, the supply pipe)
  - minimum differential pressure at the customer
  - annual pipe heat loss (`line_s_qamb`, summed over the simulated time)
- The statistic can be changed (min, mean, max; sum for energies).
- Δ = gN − gk, per matched element through the partner of D2. New elements are "new" and get no Δ. The renderer is a
  diverging ramp around 0, as for Δd.
- **Comparable only with the same result coverage:** the same basis and the same simulated days, and for periods
  the same weeks in `periods.json`. Otherwise the result layers are not made and the dialog says why. With equal
  coverage, unweighted aggregates compare like with like.

### D6 NPV computed fresh with the active scenario (T6)
For each generation with results, `versionNpvRow` runs with the active economic scenario and **the same inputs for
all generations**: the loaded version's saved Version NPV inputs (`version_npv.json`), or `defaultInputs`.
`stages=None`, so each generation is its own network. A generation without enough results shows "not simulated"
(from the evaluation without `npv`). Stored `version_npv.json` files of the ancestors are not read.

The table's KPIs come from `version_kpis.versionKpis` with a new switch `with_economics=False`, so the evaluation does not
run twice. The table also holds the geometric figures of D2 per generation: trench added and removed, customers added
and removed, plants added and removed, and the connected load added (the new customers' `*load_w` attributes; the
customers hold no annual demand), each against the previous generation.
The header names the scenario with its interest rate and period (`scenarioText`; the scenarios have no price year).

### D7 UI: one button, one non-modal dialog (T7)
`btn_compareVersions` sits in `groupBox_map`, next to Show data on map and Statics results. `VersionComparisonDialog`
follows `statics_results_dialog.py`:
- top: ancestor, tolerances, Run
- tab *Map*: layer checkboxes, result generation, quantity, statistic, pipe sequence for Δd
- tab *Table*
- button *Report*

Run starts a `QgsTask` (the pattern of `statics_task.py`: a connection opened in the main thread, a progress signal).
It works in stages: geometry first, then the KPIs and the NPV per generation. The layers are made in the main thread
when the task finishes. Switching the result quantity or the statistic rerenders without a new run when the data is
already there, and otherwise reruns only the result query.

### D8 Pipe diameter style with the parent version
`stylePipeDiameterDifference` no longer reads the parent's diameters by `id`. It takes, for each line of the loaded
version, the partner of D2 with the longest overlap (chain g0 = mother, gN = loaded, lines only). The style stays a
categorized renderer on the `lines` layer, keyed by `id` of the loaded version. "No pipe in the parent version" now
means "no partner within `tol`".

### D9 MCP tool `compare_version_chain`
A read tool with the arguments `ancestor` (default: mother) and `scenario_id` (default: active). It returns the
chain, the table of D6 and the geometric summary of D2, without geometries. The name `compare_versions` is already
taken by the key figure comparison of two versions, which stays unchanged. Like all read tools, it runs on a
rolled-back transaction in the main thread. The texts go into `ai/chat_widget.py` and `tools_snapshot.json`.

### D10 No schema change
No new tables, columns or DB objects, so nothing in `upgrade.py` and no migration. Old projects work as they are. The
only file written is the report under `versions/<version>/reports/`.

## Risks / Trade-offs

- [Cutting is slow for large networks or long chains] → `ST_DWithin` prefilter on the GiST indexes, cutting only the
  pieces still open, progress per generation in the task. Tested on the largest sample with a time budget in the test.
- [Parallel lines within `tol`, such as two networks in the same street, match each other] → match only lines of
  the same `network`; the tolerance can be changed in the dialog.
- [A customer moved by more than `tol_point` counts as removed and new] → the tolerance is visible in the dialog;
  the legend says "matched within x m".
- [The NPV per generation takes a few seconds each and blocks the MCP tool in the main thread] → the dialog runs it
  as a task; the MCP tool's description names the duration, as `version_kpis` already does for its economics.
- [Result coverage differs between generations] → D5 refuses the map pair with a reason; the table still shows each
  generation's own figures, with its results basis next to them.
- [The memory layers are lost on project reopen] → accepted (T3); the dialog makes them again with one click.
- [Different requested outputs between versions] → only the quantities present in both versions are offered.
