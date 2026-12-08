## Why

"Calculate statics" checks only rigid steel pipes. Lines with flexible plastic pipes (isopex, isoclima), flexible
metal pipes (isoflex, isocu) and bare plastic pipes are skipped and listed, and each connection to a rigid pipe gets
the finding "connection to a non-rigid pipe not calculated". These pipes have limits of their own: a temperature
and pressure profile for the lifetime of the plastic, an axial stress limit for the metal ones, and laying rules at
the transitions to rigid pipes. The plugin holds the data for them (series limits, pressure ratings, simulated
temperatures and pressures), so it can check them instead of skipping them.

## What Changes

- Flexible and plastic pipes are checked without FE, as practice does for these self-compensating systems:
  - temperature: the simulated maximum (else the design temperature) against the series' peak limit, the design
    temperature against its continuous limit;
  - pressure: the simulated maximum (else the design pressure) against the pipe's `p_max_bar`;
  - lifetime of plastic pipes by Miner's rule (ISO 13760, as isoplus cites it): the simulated hours grouped by
    temperature (representative weeks weighted), the permissible time at the operating pressure from the series'
    pressure ratings (DIN 16893), interpolated logarithmically; the lifetime against the service life
    (`fatigue_service_life_a`); without simulation results the design temperature as continuous load; an
    extrapolation beyond the table is marked;
  - axial stress of flexible metal pipes, limited by soil friction: per straight run between free ends,
    σ = min(E·α·ΔT, friction per metre · L/2 / A) against the series' σ_max, with the friction of the steel solver
    (EN 13941-1 eq. 8).
- Transitions between rigid and flexible pipes: the largest axial and lateral movement of the rigid end from the
  steel run against a new parameter `transition_max_movement_mm` (source "to be confirmed": reported without a
  verdict until set), and the rigid piece of at least 2.5 m between a tee and a transition on its branch (isoplus).
  These replace the finding "connection to a non-rigid pipe not calculated".
- Results: a new version table `statics_result_flexible` (one row per pipe and carrier), findings in the existing
  table, a report section "Flexible and plastic pipes", a fifth layer "Statics flexible pipes" in the group
  "Statics results" and the flexible pipes in the results dialog's tab "Pipes".
- New statics parameters: `transition_max_movement_mm`, `transition_min_rigid_m` (2.5), `flex_free_end_angle_deg`
  (the bend angle that ends a straight run). Results of earlier runs become out of date.
- Not in this change: an FE of flexible pipes, the flexible pipe as a spring on the rigid end of the steel model,
  soil and traffic load on plastic pipes (ring deflection).

## Capabilities

### New Capabilities
- `statics-flexible`: checks of flexible plastic, flexible metal and bare plastic pipes (temperature, pressure,
  lifetime, friction-limited axial stress) and of the transitions to rigid pipes, with their results.

### Modified Capabilities
- `statics-steel-solver`: non-rigid lines are no longer only skipped; the connection finding is replaced by the
  transition checks of `statics-flexible`; the report gets the flexible section.
- `statics-model`: the statics parameters gain the three new keys.
- `statics-results`: the result group gets the layer "Statics flexible pipes"; the dialog's tab "Pipes" lists the
  flexible pipes.

## Impact

- Code: new `utility_functions/statics_flexible.py` (pure functions: temperature hours, rating interpolation,
  Miner's sum, friction-limited stress, transition rules); `statics_solve_db.py` (inputs, flexible rows, transition
  findings, report, result table); `statics_checks.py` (parameters); `statics_db.py` (table, upgrade);
  `statics_result_layers.py` and `statics_results_dialog.py` (layer, list).
- DB: version table `statics_result_flexible` (created by `upgrade.py` for old versions, in
  `DB_versionTablesDefault.txt`); three rows in `public.statics_parameters`.
- Tests: `test_statics_flexible.py` (pure functions), e2e in `test_statics_solve.py` and
  `test_statics_result_layers.py`.
- Translations (de/en), README.md, CLAUDE.md.
