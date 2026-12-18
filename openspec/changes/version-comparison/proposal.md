## Why

A project grows through child versions: a child extends its mother's network, adds customers or plants, changes pipe
sizes, and is simulated again. The plugin has no way to show what a version changed against its ancestors. Today
there is only the "compare with parent version" option of the pipe diameter style, and it matches lines by `id`.
Rerunning topology or pipe laying in the child renumbers every line, so after that every line counts as "not in the
parent version".

## What Changes

- New button **Compare versions** (`btn_compareVersions`) in the *Map* group of the tab Results & visualization. It
  opens a non-modal dialog:
  - top: the oldest ancestor of the comparison, the match tolerances, Run
  - tab *Map*: layer toggles, the generation for the result differences, the quantity
  - tab *Table*: one row per generation with KPIs and NPV
  - button *Report*
- The comparison covers the **ancestor chain**: the loaded version and its ancestors (`versionhandling.id_base`)
  back to the chosen one. Each generation is one step of a color ramp, and each line piece, customer and plant takes
  the color of the generation it first appears in. For a stage chain, the generations are labelled with their start
  year.
- **Geometric matching.** Lines are cut into pieces against the buffered lines of the older generations, and
  customers and plants are matched by distance. This works when topology or pipe laying renumbered or re-segmented
  the network.
- QGIS **memory layers** in a group "Version comparison", replaced on every run:
  - extension (pieces by generation)
  - new customers and plants
  - removed elements (dashed, in the color of the generation that removed them)
  - changed elements (Δ pipe bundle and Δd, customer load or template, plant template)
  - result differences
- **Result differences** between the loaded version and one generation picked from the chain: Δ supply temperature
  and Δ differential pressure at customers, Δ pipe heat loss. Each is offered only when both versions have the result
  table. A pair whose results cover different periods is "not comparable".
- **Table and report.** Every generation's network figures and KPIs, and its NPV computed fresh with the active
  economic scenario (the evaluation of the Version NPV dialog). A version without results shows "not simulated". The
  report is an HTML report, `writeReport` kind `comparison`.
- The pipe diameter style's "compare with parent version" uses the same geometric matching instead of `id`.
- New read MCP tool `compare_version_chain`: the table of the comparison for the AI connection. The existing
  `compare_versions` (key figures of two versions) stays as it is.
- Texts in English, German, Swedish and Ukrainian.

## Capabilities

### New Capabilities
- `version-comparison`: the comparison along the ancestor chain:
  - the chain and its generations
  - geometric matching of lines, customers and plants
  - the comparison layers (extension, new, removed, changed, result differences)
  - the table with KPIs and the NPV computed fresh with the active scenario
  - the report
  - the MCP tool `compare_version_chain`
  - the pipe diameter style's comparison with the parent version

### Modified Capabilities
<!-- none: version-kpis keeps its requirements; the pipe diameter style's parent comparison has no spec yet and is
specified in version-comparison -->

## Impact

- New: `districts/utility_functions/version_comparison.py` (chain, matching SQL, aggregates; no Qt),
  `districts/version_comparison_dialog.py` (dialog, task, memory layers), the `comparison` report in
  `utility_functions/iteration_report.py`.
- Changed:
  - `districts_dialog_base.ui` and the plugin's button wiring
  - `utility_functions/layer_visualization.py` (`stylePipeDiameterDifference`) and `ida_ph.py` (parent comparison)
  - `utility_functions/version_kpis.py` (KPIs without the economics part, so the NPV is computed once)
  - `mcp/tools.py` with `tools_snapshot.json`, the tool texts in `ai/chat_widget.py`
- Translations: `tr_msg` texts in `i18n/districts_*.ts`, compiled `.qm`.
- Database: no schema change and no new tables. The comparison reads the version schemas and the results.
- Docs: README (Results & visualization), CLAUDE.md.
