## Why

Since `statics-en13941` the A1 check takes force-controlled actions only (EN 13941-1 7.2.2.2); the thermal stresses
of bends, T-pieces and small angular deviations, usually the governing ones, have no verdict and the report says
"fatigue not checked". EN 13941-1 checks them by limit state B1, low cycle fatigue (6.7, 7.2.3, Table 17). The plugin
has the simulated temperature and pressure series of every pipe, so the load cycles can come from the planned
operation instead of only the table values.

## What Changes

- Equivalent full cycles N₀ per pipe and carrier: rainflow count of the simulated temperatures (`line_s_temp$`,
  also the period weeks with their weights), converted to ΔT_ref = 110 K with m = 4 (eq. 70) and scaled to the
  service life; never below Table 14 for the line type (transmission, distribution, house connection): the lower
  end where a count exists, the upper end without simulation results.
- Stress range per element: Tresca range of σ_a and σ_t (eq. 58, 59, Annex C factors) over the repeating cycle
  (cooling → reheat) of both characteristic runs, the larger governing, scaled to 110 K; the pressure range
  (simulated minimum to maximum, without results 0 to the design pressure) added in phase.
- S-N curve 1 of Figure 29 (S = 5000·N^(−1/4), eq. 81) for all elements, curve 2 (fillet welds) for the elements
  next to a closed one-time compensator.
- Miner's sum D·γ_fat ≤ 1 (eq. 71) with γ_fat of Table 15 from the project class; a new section override
  `project_class` raises the class of Figure 1 for the risk assessment of 4.4.1.
- New parameter `fatigue_service_life_a` (30 years by default; 50 takes the second column of Table 14).
- Results: fatigue columns in `statics_result_elements`, finding `b1_fatigue`, a fatigue section in the report;
  the notes "fatigue not checked" and "thermal stresses of bends and tees not yet checked" go away. Fixing bars of
  twin pipes and high cycle fatigue (B2) stay unchecked and the report says so.
- Results of earlier runs become out of date (new parameter in the solver fingerprint).

## Capabilities

### New Capabilities
- `statics-fatigue`: load cycles from the simulation and Table 14, stress ranges, S-N curves, Miner's sum,
  results and report of limit state B1.

### Modified Capabilities
- `statics-steel-solver`: the checks name B1 for the thermal stresses of bends and tees; the report drops the
  "fatigue not checked" note and gets the fatigue section.
- `statics-model`: parameter `fatigue_service_life_a`; section override `project_class`.

## Impact

- Code: new `utility_functions/statics_fatigue.py` (rainflow, eq. 70, Table 14 floor, S-N curves, Miner; pure
  functions); `statics_catalog.py` (Table 14, Table 15, curve 2); `statics_fe.py` (stress ranges between two
  states); `statics_solve_db.py` (series reading, fatigue per element, finding, report); `statics_db.py` and
  `statics_checks.py` (override column, parameter).
- DB: version tables `statics_sections` (column `project_class`) and `statics_result_elements` (fatigue columns),
  added to old versions at load; parameter row added by `upgrade.py`; `DB_versionTablesDefault.txt` regenerated.
- Map: the section override layer gets the field `project_class`. Result layers on the map are a separate change
  (`statics-result-layers`).
- Tests: `test_statics_fatigue.py` (new), `test_statics_checks.py`, `test_statics_model.py`,
  `test_statics_solve.py` (e2e).
- Translations (de/en), README.md, CLAUDE.md.
