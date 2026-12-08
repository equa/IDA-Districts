## Context

`statics-en13941` checks A1 with the force-controlled actions only (EN 13941-1 7.2.2.2) and leaves the thermal
stresses of bends, T-pieces and small angular deviations to fatigue; the report says "fatigue not checked". This
change adds limit state B1, low cycle fatigue (EN 13941-1 6.4.3, 6.7, 7.2.3, Table 17), cited as before as
"EN 13941-1" (SN EN 13941-1+A1:2022 = EN 13941-1:2019+A1:2021) with clause, table, formula and printed page.

What the plugin has:
- The FE solver runs each part three times (lower friction characteristic, upper friction factored, upper friction
  characteristic), each through the states heat-up, cooling to the laying temperature and reheat; `results()` gives
  σ_a and σ_t per element, carrier and fibre with the Annex C factors.
- Simulated series per pipe sequence: `line_s_temp$<seq>` and `line_s_p$<seq>` (columns `fid`, `time`, `segment`,
  value), after a period run also `<table>_period<k>`; the period weights in `versions/<version>/periods.json`
  (weight per simulated hour, the weights of a year add up to 8760).
- Line types `transmission_pipe`, `distribution_pipe`, `service_pipe` (template `line_types`), matching the rows of
  Table 14.
- The project class of Figure 1 per section (`sc.projectClass`), so far only reported.

QGIS 3.44 and 4.2; the new code is numpy only, no Qt or enum difference. The override layer gets one field
through the existing column lists. Project DB: one parameter row (`upgrade.py`); version tables: the new columns
added at version load through `statics_db.ADDED_COLUMNS`.

## Goals / Non-Goals

**Goals:**
- A B1 verdict for every steel element, with the cycles of the planned operation where a simulation exists.
- Every number traceable: N₀ and its source, the stress range split into thermal and pressure part, the curve,
  γ_fat and the project class it came from.

**Non-Goals:**
- High cycle fatigue B2 (7.2.3.1: large pipes with small cover under heavy traffic, pipes above ground; the
  standard refers to Eurocode 3).
- Fixing bars of twin pipes (Annex E.3.4–E.3.6; the twin pipe is one beam without its bars).
- The detailed method of EN 13445-3 (7.2.3.3), Neuber correction, elastic-plastic fatigue models (6.7.1, second
  paragraph).
- Result layers on the map: change `statics-result-layers` for all statics results.

## Decisions

### F1 Load cycles from the simulation (6.4.3, 6.7.2, eq. 70)
- Per pipe, carrier (sequence) and segment the temperature series is counted by rainflow (ASTM E1049, four-point
  method, half cycles of the residue counted as 0.5); N₀ per year = Σ nᵢ·(ΔTᵢ/110)⁴ (eq. 70, m = 4 as the S-N curve).
  The segment with the largest N₀ governs the pipe.
- Annual run: the count is scaled by 8760 h / simulated hours. Period run: each week is counted on its own and
  scaled by the sum of its hours' weights divided by its hours, then the weeks are added.
- N₀ for the service life = N₀ per year × `fatigue_service_life_a`.
- A twin pipe takes the larger N₀ of its two carriers (its thermal bending comes from both).
- Alternatives: Table 14 only (ignores the operation the plugin simulates); rainflow without the floor (breaks
  6.7.2).

### F2 Table 14 as the floor
- Line type → row: `transmission_pipe` → transmission, `service_pipe` → house connection, every other type →
  distribution.
- With a count: N₀ = max(count, lower end); without simulation results: the upper end (Table 14 note 1: the
  operation is unknown).
- Columns 30 and 50 years; a service life between them interpolated linearly; below 30 the 30-year column, above 50
  the 50-year column scaled with the years (the standard gives no rule; stated in the source).
- The source of N₀ (simulation, Table 14 lower end, Table 14 upper end) is kept per element row.

### F3 Stress range (6.7.1, Table 16, eq. 58, 59)
- States: the end of the cooling (cold) and the end of the reheat (hot), the repeating cycle; the first heat-up
  carries one-time effects (prestress, first slip, pad settling) and is left out.
- Per element, carrier and fibre: Δσ_a and Δσ_t between the two states with the Annex C factors as in A1; the hot-spot
  range is the Tresca range max(|Δσ_a|, |Δσ_t|, |Δσ_a − Δσ_t|), the largest fibre governs.
- Both characteristic runs (μ_min and μ_max) are evaluated; each element row gets its own values, the larger
  governs the finding. γ_a = γ_m = 1.0 (7.2.3.1), so the factored run is not used.
- Thermal part scaled to ΔT_ref: S_T = S_model·110/ΔT_model, ΔT_model = hot minus cold temperature of the
  carrier, stored in the row (eq. 70 presupposes stresses proportional to ΔT).

### F4 Pressure in phase (Table 16)
- Δp per pipe = simulated maximum minus simulated minimum of |p| (`line_s_p$`, also the period tables); without
  results the design pressure (0 to p).
- Its hoop range i_ap·Δp·d_o/(2t) (and the axial part of a restrained pipe, ν·Δσ_t) is added to every equivalent
  full cycle with the sign that gives the larger Tresca range; it is not scaled with ΔT.
- S = Tresca(S_T components + pressure components); the pressure part is stored as S − S_T.
- Alternatives: temperature only (leaves out an action of Table 16, unconservative); a separate pressure count with
  added damages (unconservative for coinciding cycles, (a + b)⁴ > a⁴ + b⁴).

### F5 S-N curves (7.2.3.2, Figure 29)
- Curve 1, butt welds: S = 5000·N^(−1/4) MPa (eq. 81), all elements; it includes the butt weld (C.3.1: no extra
  factor).
- Curve 2, fillet welds: the elements touching a point with a closed one-time compensator. Figure 29 gives no
  formula. Measured from the scanned figure (both curves traced pixel by pixel on the log grid, 262 px per decade of
  N, 200 px per decade of S; curve 1 traced gives k = 4951 at m = 4 against 5000, so the reading is within 1 %):
  curve 2 is not parallel to curve 1 but flatter, S ≈ 3090·N^(−1/4.58), 1129 MPa at N = 100 and 413 MPa at
  N = 10 000. The plugin takes m = 4 and k = 3570 MPa, the lower envelope of the traced curve between N = 100 and
  10 000: m = 4 keeps eq. (70) and Table 14 (both for m = 4; 6.7.2 asks for the same m in N₀ and in the check) valid;
  the envelope touches the curve at N = 100 and lies up to 14 % below it at N = 10 000. Its source names "Figure 29
  curve 2, traced, lower envelope with m = 4" (a verdict is given, as for K_q).
- Nᵢ = (k/S)⁴ (eq. 72); the curve name is stored per row.

### F6 Miner's sum and γ_fat (eq. 71, Table 15)
- D = N₀/N(S); utilisation = D·γ_fat; verdict fail above 1, finding `b1_fatigue` with S, N₀, curve, γ_fat and the
  clause.
- γ_fat = 5 / 6.67 / 10 for project class A / B / C.
- Class per section: the class of Figure 1 (`sc.projectClass`), raised by the section override `project_class`
  (text A, B or C) where the risk assessment (4.4.1) asks for it; an override below the computed class is ignored
  and reported.

### F7 Parameter
- `fatigue_service_life_a` = 30, source "EN 13941-1 4.2, Table 14"; in the solver fingerprint.

### F8 Results and report
- `statics_result_elements` gets `fatigue_s_thermal_n7mm2`, `fatigue_s_pressure_n7mm2`, `fatigue_dt_model_k`,
  `fatigue_cycles`, `fatigue_cycles_source`, `fatigue_curve`, `gamma_fat`, `fatigue_damage`,
  `fatigue_utilisation`, filled in the rows of the two characteristic runs; B1 enters the governing check of the
  element.
- Report: section "Fatigue (B1)" with N₀ per line and its source and the Table 14 end, the five worst elements,
  the computed and the applied project class; notes: fixing bars and B2 not checked. The notes "fatigue not
  checked" and "thermal stresses of bends and tees not yet checked" are removed; `fatigue_checked` = true.

### F9 Code layout and upgrade
- `utility_functions/statics_fatigue.py`: rainflow, eq. 70, Table 14 floor, scaling, S-N, Miner (pure, no QGIS or
  DB). Tables 14, 15 and curve 2 in `statics_catalog.py` with their pages (77, 78, 85).
- `statics_fe.py`: stress components of two states per element and fibre.
- `statics_solve_db.py`: series reading (one query per table, grouped by `fid`, `segment`, ordered by `time`),
  fatigue per element, finding, report.
- `statics_db.py`: `project_class` in `SECTION_OVERRIDE_COLUMNS`, the result columns, both in `ADDED_COLUMNS` for old
  versions; `DB_versionTablesDefault.txt` regenerated (`test_statics_model.py` compares). `statics_checks.py`:
  the parameter. Old projects: parameter row by `upgrade.py`; results of earlier runs out of date by the fingerprint.

## Risks / Trade-offs

- [Proportional scaling under friction] Friction slips and sticks, so the stress is not exactly proportional to
  ΔT; small cycles that do not reverse the friction are overestimated. → Conservative; eq. (70) presupposes it;
  named in the design and the report.
- [Curve 2 read off a chart] No formula in the standard; the traced curve is flatter than m = 4. → Lower envelope
  with m = 4 (conservative, up to 14 % in S at N = 10 000); only at one-time compensators; the source states it.
- [One simulated year for 30 years] A mild year gives too few cycles. → Table 14 lower end as the floor.
- [Series volume] An annual run has 8760 values per pipe, carrier and segment. → One query per table, rainflow in
  numpy; time measured on the template network (target: under 10 % of the solver time).
- [Twin pipe] Two carriers in one beam with one N₀ (the larger). → Conservative; fixing bars stay unchecked and
  reported.
- [Pressure in phase] Overestimates where pressure and temperature swing apart. → Small part of S (about 10 MPa
  for 6 bar on DN 100); stored apart so it can be seen.
