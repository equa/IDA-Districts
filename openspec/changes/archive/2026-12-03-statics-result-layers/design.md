## Context

A statics calculation writes four tables into the version schema (`statics_solve_db.writeResults`):

- `statics_result_elements` (LineStringZ): one row per element, carrier, load step (`heat_up`, `cooling`,
  `reheat`) and friction case (`mu_min`, `mu_max_design`, `mu_max`), so nine rows per element and carrier, with
  stresses, `utilisation`, `governing_check`; the fatigue columns (`fatigue_utilisation`, `fatigue_cycles`, ...) are
  filled only in the characteristic rows (`mu_min`, `mu_max`).
- `statics_result_nodes` (PointZ): one row per mesh node, pipe, step and case with displacements, axial friction and
  the pad at the node (`pad_thickness_mm`, `pad_length_m`, the same in every row of the node).
- `statics_result_findings` (PointZ): rule, severity, line or node, values, text.
- `statics_result_run`: summary (JSON) with the pad runs per pipe (`pads`: pipe, line, start, length, thickness),
  the fatigue section and the counts; `resultState` gives missing, current or out of date.

Today the plugin shows these only as report text (`formatReport`). The layer group "Statics model"
(`statics_layers.py`) loads PostgreSQL layers on the model tables after a build, never at version load. Element and
node rows have no element index: rows of the same element share its geometry.

Decisions taken with the user (decision session, T1–T6): result maps plus a results dialog (T1); envelope by
default with a switch to one step and case (T2); PostgreSQL query layers, no new DB objects (T3); loaded after a
calculation and from the dialog, out-of-date results marked, not hidden (T4); separate static and fatigue layers
(T5); dialog with pipes, findings and pads (T6).

The change must run on QGIS 3.44 (Qt5) and 4.2 (Qt6).

## Goals / Non-Goals

**Goals:**
- Show every stored statics result on the map with a legend that names the view.
- A dialog that lists the problems per pipe, the findings and the pads and leads to them on the map.
- No DB schema change, so versions calculated before this change show their results unchanged.

**Non-Goals:**
- Taking calculated pads over into the overrides as fixed inputs (later change).
- Results of plastic and flexible pipes (`statics-plastic-flexible`).
- Exporting the lists (the QGIS attribute table and the report cover it).
- Loading the group at version load.

## Decisions

### R1 Query layers (T3)
Each layer is a PostgreSQL layer whose data source is a subquery, `uri.setDataSource('', '(<sql>)', 'geom', '',
'id')`, with the row `id` of the result table as key (unique, since every query returns whole rows of one table).
Switching the view sets a new data source (`setDataSource`) instead of a subset string, because the envelope is a
`DISTINCT ON`, not a filter. The SQL is built by pure functions (`elementsSql(schema, view)`, `nodesSql`,
`fatigueSql`, `findingsSql`) that the tests check without QGIS.
- Alternative: views in the version schema. Rejected (T3): upgrade step and `DB_versionTablesDefault.txt` for SQL
  that only the map needs.
- Alternative: memory copies. Rejected: stale after the next calculation and lost when the QGIS project is saved.

### R2 Envelope (T2)
- Elements: `SELECT DISTINCT ON (model_pipe_id, carrier, ST_AsEWKB(geom)) * ... ORDER BY model_pipe_id, carrier,
  ST_AsEWKB(geom), utilisation DESC NULLS LAST`; rows without a verdict sort last, so an element is grey only when
  no row has a verdict. The chosen row carries its `load_step`, `friction_case` and `governing_check`.
- Nodes: `DISTINCT ON (model_pipe_id, ST_AsEWKB(geom))` ordered by the displacement `sqrt(ux² + uy² + uz²)` DESC.
- Step and case: `WHERE load_step = '…' AND friction_case = '…'`. The layer URI is a plain string, and psycopg2's
  `sql.Literal` needs a connection to render one, so the builders accept only the names of `fe.STEP_NAMES` and the
  three friction cases and refuse anything else (`ValueError`); the schema name is refused when it holds a quote.
- The geometry as the element key holds because every row of a run comes from the same mesh; a new run replaces
  all rows (`writeResults` deletes them first).

### R3 Fatigue layer (T5)
Its own query: the envelope over the rows with `fatigue_cycles IS NOT NULL`, ordered by `fatigue_utilisation DESC
NULLS LAST`. It does not follow the view switch: B1 belongs to the repeating cycle cooling → reheat, not to one step.
The layer is added unchecked.

### R4 Styling (T5)
Renderers built in code like `bendRenderer`:
- Elements and fatigue: a `QgsRuleBasedRenderer` on `utilisation` / `fatigue_utilisation` with the rules ≤ 0.5
  green, 0.5–0.8 yellow, 0.8–1.0 orange, > 1.0 red and an ELSE rule in grey (no verdict), line width 1.2 mm. A
  graduated renderer would draw nothing for NULL, so the rules keep the elements without a verdict visible.
- Pads: only nodes with `pad_thickness_mm > 0` (part of the nodes query), size by thickness in three classes
  (40, 80, 120 mm and above); the displacements stay attributes.
- Findings: categorised by `severity` (error red, warning orange), labelled with the rule key (as in the report's
  list by rule); the dialog shows the full translated text.
- Legend labels and layer names are translated; the view goes into the layer name, e.g. "Statics elements
  (envelope)" or "Statics elements (heat-up, μ max design)".

### R5 Loading and state (T4)
`loadStaticsResultLayers(config, view)` replaces the group "Statics results" (like `loadStaticsLayers`), with the
four layers in the order findings, pads, elements, fatigue. The group name gets " (out of date)" when
`resultState` is out of date; with no run it loads nothing and returns `None`. Callers:
- `calculateStatics` → `done(ok)`: after the report, with the view of an open results dialog, else the envelope.
- The results dialog when it opens and when the view changes.
- `buildStaticsModel`: when the result group is shown, it is reloaded so the marker follows the new model state.
Version load removes the group and does not load it again. `removeLayers` removes only the layers and groups it names, so it calls `removeStaticsResultLayers` and, for the same reason, `removeStaticsLayers`: before this change the "Statics model" group of the previous version stayed on the map after a version load (found by the e2e test).

### R6 Results dialog (T6)
`statics_results_dialog.py`, a `QDialog` built in code (no .ui), not modal, one instance per plugin
(`self.dlg_staticsResults`), opened by a new button `btn_statics_results` next to `btn_statics_calculate`.
- Top: view selector (Envelope plus the nine step/case combinations), state line (current / out of date with the
  hint to calculate again), time of the run.
- Tab "Pipes": per pipe and carrier the row of the envelope with the highest utilisation and, from the fatigue
  envelope, the highest fatigue utilisation with its cycles and their source; sorted by utilisation, then fatigue.
  Read by `statics_solve_db.pipeRows(cur, schema, view)` with SQL over the result tables (no layer iteration).
- Tab "Findings": rule, severity, line or node, `findingText`; errors first.
- Tab "Pads": the runs of `summary['pads']` with line, start, length, thickness and the movement they take up (the
  largest lateral displacement of the pipe's pad nodes in the `mu_min` run that sized them); below, the sum of the
  lengths per thickness.
- A click on a row selects the matching feature (elements: the row id; findings: its id; pads: the pad nodes of
  the pipe) on its layer and zooms to it; if the layer is not loaded, it is loaded first.
- `QTableWidget` with `setSortingEnabled`; number cells are a `QTableWidgetItem` subclass that shows the formatted
  text and compares by value (empty last), so they sort as numbers on Qt5 and Qt6.

### R7 Code layout
- `statics_solve_db.py`: the SQL builders (`elementsSql`, `padsSql`, `fatigueSql`, `findingsSql`, `resultViews`) and
  `pipeRows`, `findingRows`, `padRows`, `padSums` (reading only, no QGIS import, so the lists and the tests share
  them).
- `utility_functions/statics_result_layers.py`: renderers, group loading, view switching, view and layer names.
- `statics_results_dialog.py`: the dialog.
- `districts.py`, `districts_dialog_base.ui`: the button and the calls of R5. The .ui file also holds another
  session's uncommitted work; only the new button's lines are committed with this change.

### R8 QGIS 3.44 / 4.2
The renderers and the PostgreSQL provider calls exist in both. Qt enums use the scoped spelling (`Qt.ItemDataRole`,
`QHeaderView.ResizeMode`), which PyQt5 5.15 and PyQt6 both accept, as the plugin already does; geometry and WKB types
use `Qgis.GeometryType` and `Qgis.WkbType`.
No DB schema change, so no `upgrade.py` step.

## Risks / Trade-offs

- [The envelope's `DISTINCT ON` over all rows is slow on a large network] → The tables hold at most a few hundred
  thousand rows; the e2e test logs the load time, and an index on `(model_pipe_id, carrier)` can follow if needed.
- [The map shows out-of-date results as if current] → The group name, the layer names and the dialog's state line
  say "out of date"; a new calculation or build reloads the group.
- [Grouping by geometry breaks if two elements of one pipe and carrier had identical geometry] → Impossible within
  one mesh (elements are consecutive pieces); the test checks that the envelope has exactly one row per element.
- [The step/case names in layer names are long] → Short translated labels ("heat-up", "μ max design").
- [The .ui file has another session's uncommitted changes] → Only the button's lines are staged.

## Migration Plan

No migration: no DB change. Versions with results from earlier runs show them as soon as the dialog opens.
Rollback: revert the commit; the result tables are untouched.

## Open Questions

None.
