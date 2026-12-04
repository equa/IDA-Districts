## Context

The statics model (`statics-model`) classifies each model pipe by `pipe_series.system_type`: `rigid_single`,
`rigid_twin`, `bare_plastic`, `flexible_plastic`, `flexible_metal` (pipes without a series count as rigid). The steel
solver (`statics-steel-solver`, `statics-en13941`, `statics-fatigue`) calculates the rigid pipes only: the others are
listed as skipped lines (`not a rigid steel pipe`), and a node joining both gets the finding
`connection_not_calculated`; on the rigid side that node is a free end.

Data available for the other pipes:
- `pipe_series`: `t_max_continuous_c`, `t_max_peak_c`, `t_min_c`, `sigma_ax_max_n7mm2` (isoflex 150, isocu 110),
  `safety_factor`, `standard`, `description` with the catalogue source;
- `pipe_series_pressure_ratings` (years, temperature, pressure): isopex H and S as a grid 1–50 years × 10–95 °C,
  isoclima as single points, after DIN 16893 with the safety factor included (`test/flexible_pipe_catalog.py`);
- `pipes.p_max_bar`, `pipes.min_bend_radius_m` (checked by the model build), carrier and casing dimensions in the
  model pipes, the carrier material's `youngs_modulus_n7mm2` and `thermal_expansion_17kelvin`;
- simulated temperatures per pipe and segment (`line_s_temp$<seq>`, also `<table>_period<k>` weighted by
  `periods.json`), already read for fatigue (`simulatedCycles`), and the simulated pressure maxima.

Sources: the isoplus catalogue chapter 3 "Flexible Verbundsysteme" (Stand 15.12.2011, Korr. 2402; not committed,
cited by section and page): isoflex 3.2.1 (p. 3: 120/140 °C, 25 bar, σ_ax 150), isocu 3.4.1 (p. 5: σ_ax 110),
isopex 3.5.1 (p. 6: no expansion compensation and no fixed points; 29 a at 80 °C + 1 a at 90 °C + 100 h at 95 °C,
other profiles by ISO 13760, never above 95 °C), Y-pieces 3.7 (p. 12: transitions at statically neutral points,
compensation before them; a rigid piece of at least 2.50 m between a tee and a system change on its branch).
EN 15632 is not on this PC and is cited only where isoplus names it. Practice treats these systems as
self-compensating and checks them against the manufacturer's limits, not by a stress analysis.

Decisions taken with the user (decision session, T1–T5): checks without FE (T1); plastic lifetime by Miner's rule
from the simulated temperatures with the pressure ratings (T2); transitions by the movement of the rigid end and
the 2.5 m rule (T3); a result table of their own, a layer and the dialog (T4); the metal axial stress limited by
soil friction (T5).

The change must run on QGIS 3.44 (Qt5) and 4.2 (Qt6); it adds no Qt code beyond what `statics-result-layers` uses.

## Goals / Non-Goals

**Goals:**
- A verdict for every flexible and plastic pipe where the data allow one, with the source of each limit.
- Transitions that say how far the rigid end moves, instead of "not calculated".
- Results in the same places as the steel results (table, findings, report, map, dialog).

**Non-Goals:**
- An FE of flexible pipes, or the flexible pipe as a spring on the rigid end (changes the steel solver).
- Soil and traffic load on plastic pipes (ring deflection), and the minimum bend radius (already in the model build).
- Pipes without a series or without a system type: they stay rigid by the model's rule.

## Decisions

### P1 Which pipes (T1)
The checks run for every model pipe whose system type is not rigid. Twin pipes give one row per carrier. A pipe
whose series has no row for a needed value gets the check without a verdict and the reason (e.g. no pressure
ratings), never a default from another series.

### P2 Temperature and pressure (T1)
- Temperature: the simulated maximum per carrier (all segments, also the period tables), else the design temperature
  (section override, else the parameter) against `t_max_peak_c`. Only without simulation results the design temperature
  also against `t_max_continuous_c`: with them, Miner's sum (plastic) and the peak cover continuous operation, and the
  steel default of 120 °C would otherwise fail every isopex pipe at 80 °C (found during the implementation).
  `t_min_c` (isoclima −40 °C) against the simulated minimum.
- Pressure: the simulated maximum, else the design pressure, against `pipes.p_max_bar`.
- Each check is a finding row like the steel checks (`value`, `limit`, `source`), rules `flex_temperature_peak`,
  `flex_temperature_continuous`, `flex_temperature_min`, `flex_pressure`.

### P3 Lifetime of plastic pipes (T2)
For `flexible_plastic` and `bare_plastic` pipes with pressure ratings:
1. Hours per temperature: the simulated series per carrier and segment in 1 K classes; a period run weights each week
   by its hours' weights (`periods.json`), as `simulatedCycles` does; the segment with the largest damage governs.
   Without simulation results: the design temperature for the whole year.
2. Permissible time t(T, p) at the operating pressure p (P2): per rating temperature, log10(years) is interpolated
   linearly against the pressure between the table's years (the rating lines are straight in log time); between rating
   temperatures linearly in T. Below the lowest rating temperature the lowest column applies (on the safe side).
   Outside the table's years the line is extended and the result marked `extrapolated`; a class above the highest
   rating temperature, or above `t_max_peak_c`, has t = 0 (an error finding).
3. Miner's sum per year D = Σ hᵢ / (8760 · tᵢ); lifetime 1/D years against `fatigue_service_life_a` (30);
   utilisation = service life · D. The ratings already hold the safety factor (DIN 16893), so none is added.
   An extrapolated time is capped at 1000 years (only makes D larger); above the peak the lifetime is 0 and the
   utilisation 100, so results stay finite for JSON and the numeric columns.
- Alternative: limits only (blind between the limits). Alternative: ISO 9080 reference curves (not on this PC, PE-X
  only).

### P4 Axial stress of flexible metal pipes (T5)
For `flexible_metal` pipes: per straight run between free ends (junctions, line ends, transitions, and bends whose
deflection is at least `flex_free_end_angle_deg`, default 30°, a plugin assumption with that source), the friction
per metre f from `statics_fe.soil` (eq. 8) with the cover, soil and casing of the section and μ of the upper
friction case; σ = min(E·α·ΔT, f · L/2 / A) with ΔT = design temperature − laying temperature, A the carrier's
steel or copper area; against `sigma_ax_max_n7mm2`. Rule `flex_axial_stress`. A run with branches takes its total
length (on the safe side).
- Alternative: fully restrained E·α·ΔT (fails nearly every isoflex and isocu line at its rated 120 °C: ≈ 261 and
  203 N/mm²). Alternative: no stress check (long runs unnoticed).

### P5 Transitions (T3)
A transition is a model node joining a rigid and a non-rigid pipe.
- Movement: the largest |axial| and |lateral| displacement of the rigid end over the steel run's load steps and
  friction cases (`statics_result_nodes` rows of that node), against `transition_max_movement_mm`. Its source is
  "to be confirmed" (isoplus asks for a neutral point without a number), so the finding reports the movement without
  a verdict until the user sets the value, as for every limit without a confirmed source. Rule `transition_movement`.
- Rigid piece: if the non-rigid pipe leaves a tee through a rigid stub, the rigid length from the tee to the
  transition (model geometry) against `transition_min_rigid_m` (2.5, isoplus 3.7 p. 12). Rule
  `transition_rigid_piece`.
- `connection_not_calculated` is no longer written; the transition rules take its place. Without a converged steel
  part at the node, the movement is reported as not calculated.

### P6 Results (T4)
- Version table `statics_result_flexible`: id, geom (LineStringZ), model_pipe_id, carrier, line_id, system_type,
  series_id, t_max_c, t_source, pressure_bar, p_max_bar, lifetime_a, damage_per_a, extrapolated, run_length_m,
  sigma_ax_n7mm2, sigma_max_n7mm2, utilisation, governing_check. Written with the other result tables in
  `writeResults` (truncated first), listed in `RESULT_TABLES`.
- Findings in `statics_result_findings` with their texts and, new, their location (model node, else the middle of the
  model pipe): `writeResults` left it empty before, so the layer "Statics findings" of `statics-result-layers` drew
  nothing (found during the implementation); the summary gets `flexible` (counts, worst five, skipped
  with reason); the report a section "Flexible and plastic pipes". The skipped-lines list keeps only pipes still not
  checked (e.g. no series data).
- Map: `statics_result_layers` adds the layer "Statics flexible pipes" (query on the table, the utilisation renderer),
  not switched by the view. The dialog's tab "Pipes" appends the flexible rows (check name, utilisation; step and
  case empty).
- The new parameters enter the solver fingerprint, so earlier results become out of date.

### P7 Code layout and upgrade
- `utility_functions/statics_flexible.py`: pure functions (temperature hours, rating interpolation, Miner's sum,
  friction-limited stress, run lengths, transition rules), no QGIS or DB.
- `statics_solve_db.py`: reading the series, ratings and material values of the non-rigid pipes, the flexible rows,
  transition findings, report, `writeResults`.
- `statics_checks.py`: the three parameters with their sources; `upgrade.py` adds the rows to old projects.
- `statics_db.py`: the table in `STATICS_TABLES_SQL`, `RESULT_TABLES` and the version upgrade; the same SQL in
  `DB_versionTablesDefault.txt` (`test_statics_model.py` compares them). Old versions get the table at load and
  their results are out of date by the fingerprint.

## Risks / Trade-offs

- [The pressure ratings are extrapolated beyond 50 years or above 95 °C] → Marked `extrapolated`; above the highest
  rating temperature the time is 0 and the check fails, never extrapolated upwards.
- [The free-end angle of 30° is an assumption] → A parameter with the source "plugin assumption"; the report names it.
- [The transition movement has no limit until the user sets one] → Reported per transition with the value, so the
  planner sees the movements; the report names the open source.
- [Branches in a metal run make the run length uncertain] → The total length is taken (on the safe side); the report
  lists such runs.
- [isoplus data from 2011] → Each source names the catalogue version; the series rows can be edited.

## Migration Plan

`upgrade.py` adds the parameter rows and the version table; earlier results are out of date by the new parameters
and need a new calculation. Rollback: revert the commit; the table stays empty and unused.

## Open Questions

None.
