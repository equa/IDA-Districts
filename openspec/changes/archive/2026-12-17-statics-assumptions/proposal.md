## Why

A statics run on a project created from a template fails on most pipes, and much of that comes from assumptions
nobody chose. On `base1` of the template heating_network (326 pipes, no overrides) 274 pipes have an error:

- the design temperature is the default 120 °C with conventional laying, which alone exceeds the manufacturer's axial
  stress on 60 pipes and the strain range on 142;
- the line type never reaches the fatigue check (`readInputs` does not read it), so every line counts as a
  distribution pipeline of EN 13941-1 Table 14;
- without simulation results the upper end of Table 14 is taken for every project, although its Note 1 puts
  continuous and low-temperature operation at the lower end;
- the 45 line ends at buildings are free and slide up to 136 mm, which no built house entry allows;
- every T-piece is directly welded, the type with the highest stress factors.

The assumptions are spread over the parameter table and are not shown where the calculation starts. A template run
should use the assumptions of its design and show them; what then stays red (oblique bends, T-pieces in sliding
zones) is what a pipe designer would object to as well. Template geometry is not changed.

## What Changes

- **Fix:** the line type of a section reaches the fatigue check. `service_pipe` and `customer_pipe` are house
  connections, `transmission_pipe` is a transmission pipeline, every other type a distribution pipeline.
  **BREAKING** for results: house connections get 1000 to 2500 cycles instead of 250 to 500.
- **Operation** (new parameter `fatigue_operation`): without simulation results "unknown or fluctuating" takes the
  upper end of Table 14 (default, as today), "continuous or low temperature" the lower end (Table 14 Note 1). With
  results nothing changes: the counted cycles, never below the lower end.
- **Laying method of the project** (new parameter `laying_method`): the method of every section without an override
  (default conventional, as today); cold, conventional or thermal prestressing.
- **Line ends at buildings** (new parameter `building_ends`): an end of a line at a customer or an energy plant is
  held (default) or free. A point override wins per end: `fixed_point` holds, the new kind `free_end` frees. The
  report gives the largest force on a held end; a free end is reported with its movement against the new parameter
  `end_max_movement_mm` (no value, source "to be confirmed": no verdict until set). **BREAKING** for results: ends
  were free.
- **Start window:** the window of "Calculate statics" lists the assumptions of the run with value and source: design
  temperature, design pressure, laying temperature, laying method, operation, line ends at buildings, T-piece type,
  and the number of section and point overrides. A button opens the statics parameters; the list is read again
  afterwards. The design temperature stays the higher of the parameter and the simulated maximum.
- **Template values:** a template folder may hold `staticsParameters.json` (key, value, source); creating a project
  from the template writes these values into `public.statics_parameters`. The plugin's template heating_network
  gets one: design temperature and laying method from its supply temperature, a prefabricated T-piece type, the
  operation. New projects without the file keep the defaults (120 °C, directly welded).
- The report names the new assumptions; results of earlier runs become out of date.
- Not in this change: grouping the findings by the bend or T-piece that causes them (change
  statics-findings-by-place), a tool that proposes geometry fixes, changes to template geometry, the samples in the
  IDA Districts installation (they get the file with an IDA release).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `statics-model`: statics parameters (the keys `laying_method`, `fatigue_operation`, `building_ends`,
  `end_max_movement_mm`; values of a template), overrides by location (point kind `free_end`).
- `statics-steel-solver`: calculate statics (assumptions in the start window), laying methods (the project's method),
  line ends at buildings (new requirement), statics report (assumptions, force on held ends).
- `statics-fatigue`: load cycles (row of Table 14 by line type, the end of the range by the operation).
- `statics-results`: the envelope and the lists pick the same row of an element when utilisations are equal.

## Impact

- Code: `utility_functions/statics_solve_db.py` (inputs, building ends, findings, summary), `statics_checks.py`
  (parameters, laying method), `statics_fatigue.py` (rows, operation), `statics_db.py` (parameter choices and
  labels, point kinds, upgrade of the kind check), `statics_fe.py` (reaction at held ends, if not available),
  `statics_progress_dialog.py` and its caller in `districts.py`, `statics_report.py`, `statics_layers.py` (value
  map of the kind), project creation in `ida_ph.py` / `utility_functions/workers.py`,
  `DB_projectTablesDefault.txt`, `DB_versionTablesDefault.txt`, `templates/heating_network/staticsParameters.json`.
- Project DB: four new rows in `public.statics_parameters`, added by `upgrade.py` at project load. Version DB: the
  check of `statics_points.kind` allows `free_end`, changed by the upgrade at version load.
- Results: every stored statics result becomes out of date (new parameters in the solver fingerprint).
- Translations (de, sv), README, CLAUDE.md, the wiki map if it names the statics parameters.
- QGIS 3.44 and 4.2; no new dependency.
