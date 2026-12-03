## Why

The statics calculation (`statics-steel-solver`, `statics-en13941`, `statics-fatigue`) stores utilisations,
displacements, pads and findings with geometry in four result tables per version, but shows them only as report
text. To see where a network is critical, where pads go and which line a finding belongs to, the user needs the
results on the map and a list that leads to them.

## What Changes

- A layer group "Statics results" with four PostgreSQL query layers on the result tables (no copies, no new DB
  objects):
  - "Statics elements": coloured by utilisation (≤ 0.5, 0.5–0.8, 0.8–1.0, > 1.0; grey without a verdict);
  - "Statics fatigue": coloured by the fatigue utilisation (B1), always the envelope of the cycle, off by default;
  - "Statics pads": the result nodes with a pad, sized by pad thickness, with the displacements as attributes;
  - "Statics findings": by severity, labelled with the rule.
- A view per group: the governing envelope by default (per element the row with the highest utilisation over all
  load steps and friction cases, per node the largest displacement), or one load step and friction case. The view
  is chosen in the results dialog; the layer names and the legend state it.
- A results dialog (new button "Statics results"): the view, the result state with a warning when the results are
  out of date, the time of the run, and three tabs:
  - "Pipes": the worst element per pipe and carrier (line, governing check, step, case, utilisation, worst fatigue
    utilisation and its cycles);
  - "Findings": rule, severity, line or node and the text, errors first;
  - "Pads": each pad with line, thickness, length and the movement it takes up, and the pad lengths per thickness
    as a sum.
  A click on a row zooms to the feature and selects it.
- The group loads after a successful calculation and when the results dialog opens, never at version load.
  Out-of-date results stay visible; the group name says "(out of date)".
- Not in this change: taking calculated pads over into the overrides as fixed inputs (later change), result layers
  of the plastic and flexible pipes (`statics-plastic-flexible`).

## Capabilities

### New Capabilities
- `statics-results`: the result layers, their envelope and step/case views, styling, loading and out-of-date
  marking, and the results dialog with pipes, findings and pads.

### Modified Capabilities
None: the result tables, the result state and the report stay as specified in `statics-steel-solver`.

## Impact

- Code: new `utility_functions/statics_result_layers.py` (queries, renderers, layer group), new
  `statics_results_dialog.py`; `districts.py` (button, loading after the calculation); `districts_dialog_base.ui`
  (button next to "Calculate"); `statics_solve_db.py` (reading the pipe, finding and pad lists for the dialog).
- DB: none. The layers read the existing `statics_result_*` tables; old versions with results work unchanged.
- Tests: `test_statics_result_layers.py` (queries and renderers without DB; e2e on a calculated version).
- Translations (de/en), README.md, CLAUDE.md.
