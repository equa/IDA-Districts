## Why

`statics-steel-solver` was built without the text of EN 13941-1: its soil stiffnesses, several limits and the
component factors were plugin defaults marked "to be confirmed", and the bend and tee stresses gave a utilisation
only. The standard is now at hand (SN EN 13941-1+A1:2022 = EN 13941-1:2019+A1:2021). This change brings the solver
and the checks in line with it, so the statics give verdicts under the standard (open tasks 8.3 and 8.5 of the
archived change).

## What Changes

- Steel: E(T) and α(T) by EN 13941-1 eq. (2) and (3); design strength σ_d = R_p0.2(T)/γ_m with R_p0.2(T) of the
  material standard for P235GH, eq. (1) with R_m as fallback for steels without elevated values.
- Soil: axial friction by eq. (8) (displaced soil weight subtracted), μ 0.4 / 0.2 by Table 11, slip u_u 1 mm;
  lateral soil by eq. (14) with p_u = γ·Z·K_q (Figure 10) and v_u by Table 12 (dense sand in the upper case, loose
  sand in the lower case); PUR, cushion and soil as springs in series (6.5.5); upward resistance Q by eq. (40)–(42).
- Components (Annex C): bend flexibility k_b and stress intensification i_a2, i_a5, i_ap; directly welded T-pieces
  with k_1, k_2, k for run and branch; small angular deviations with eq. (C.20).
- Three runs per part: lower friction characteristic (displacements, pads), upper friction with factored actions
  (pressure × 1.25, start-up/shut-down temperature × 1.2, Table 9) for the EN checks, upper friction characteristic
  for the manufacturer check.
- Limit states of Table 17 (γ_m 1.1): A1 from the force-controlled actions (7.2.2.2), A2 ratcheting, C1 local buckling, C2
  global (upheaval) buckling; PUR compressive stress (7.3.1), PUR axial shear (7.3.2), cushion stress, small angular
  deviations (Table 7); project class (Figure 1) reported.
- The isoplus allowed axial stress (190 N/mm²) only where the pipe series gives it, reported apart from the EN
  checks.
- The edition of the standard named in every limit's source and in the report.
- **BREAKING** for stored projects: parameters `stress_range_allow_n7mm2`, `hoop_stress_allow_n7mm2`,
  `buckling_safety`, `lateral_slip_m` and `sigma_ax_allow_n7mm2` are removed (replaced by the standard's
  formulas); results of earlier runs become out of date.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `statics-steel-solver`: soil, steel properties, component factors, load runs, checks and report under
  EN 13941-1.
- `statics-model`: the solver parameters added and removed.

## Impact

- Code: `utility_functions/statics_fe.py` (soil curves, component factors, stress evaluation),
  `statics_checks.py` (parameters, limit states), `statics_catalog.py` (K_q, v_u, R_p0.2 tables),
  `statics_solve_db.py` (three runs, checks, report); `statics_db.py` (obsolete parameters removed).
- DB: parameter rows added and removed by `upgrade.upgradeProjectDB`; templates: the steel material of the isoplus
  rigid pipes named P235GH.
- Tests: `test_statics_fe.py`, `test_statics_checks.py`, `test_statics_solve.py` updated to the standard's
  formulas; the isoplus tables stay as comparisons with their documented deviations.
- Translations (de/en), README.md, CLAUDE.md.
