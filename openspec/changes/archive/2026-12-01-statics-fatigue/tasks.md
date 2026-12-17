## 1. Catalogue, parameter and tables

- [x] 1.1 `statics_catalog.py`: Table 14 (both ends, 30 and 50 years, p. 77), Table 15 (p. 78), curve 1 (eq. 81) and curve 2 measured from Figure 29 (p. 85), each with its source
- [x] 1.2 `statics_checks.py`: parameter `fatigue_service_life_a` 30 with its source (4.2, Table 14); added by `upgrade.py` to old projects
- [x] 1.3 `statics_db.py`: `project_class` (A, B, C) in `SECTION_OVERRIDE_COLUMNS` and the model sections, fatigue columns of `statics_result_elements`, both in `ADDED_COLUMNS`; `DB_versionTablesDefault.txt` regenerated
- [x] 1.4 Section override layer: field `project_class` with the values A, B, C

## 2. Fatigue functions

- [x] 2.1 `statics_fatigue.py`: rainflow count (ASTM E1049, half cycles of the residue), eq. (70) at 110 K with m = 4
- [x] 2.2 `statics_fatigue.py`: scaling of an annual run and of period weeks by their weights, service life, Table 14 floor with line-type mapping and the source of N₀ (F1, F2)
- [x] 2.3 `statics_fatigue.py`: S-N curves, N = (k/S)⁴, damage, γ_fat by project class with the override rule (F5, F6)

## 3. Solver and calculation

- [x] 3.1 `statics_fe.py`: Δσ_a and Δσ_t per element, carrier and fibre between the end of the cooling and the end of the reheat, Tresca range (F3)
- [x] 3.2 `statics_solve_db.py`: temperature series per pipe, carrier and segment (one query per table, also period tables) and the pressure minimum beside the maximum
- [x] 3.3 `statics_solve_db.py`: per element of both characteristic runs the scaled thermal range, the pressure part in phase (F4), the curve, N₀, damage and utilisation; B1 in the governing check
- [x] 3.4 Finding `b1_fatigue`; ignored project-class overrides listed; `fatigue_checked` true; time of the fatigue part measured on the template network (under 10 % of the solver time)
- [x] 3.5 Report: section "Fatigue (B1)" (N₀ per line with source and Table 14 end, five worst elements, computed and applied class, notes on fixing bars and B2); the notes "fatigue not checked" and "thermal stresses … not yet" removed

## 4. Tests

- [x] 4.1 `test_statics_fatigue.py`: ASTM E1049 rainflow example, eq. (70) night set-back (about 190 → 250), period weighting, Table 14 ends and interpolation, S-N and Miner of the spec scenarios, class override rule
- [x] 4.2 `test_statics_fe.py`: Tresca range of a restrained straight pipe equals E·α·110 K within 2 %; scaling of a 55 K cycle
- [x] 4.3 `test_statics_model.py`: `project_class` override stored in the model, refused outside A, B, C, version SQL equal to `statics_db`
- [x] 4.4 `test_statics_solve.py` (e2e): fatigue columns filled in the characteristic rows, report section, old version gets the columns, parameter added to an old project

## 5. Translations and documentation

- [x] 5.1 German translations of the new texts; de/en compiled
- [x] 5.2 README.md and CLAUDE.md: fatigue B1 (cycles from the simulation, Table 14 floor, `statics_fatigue.py`)

## 6. Validation

- [x] 6.1 Local: from `districts/` the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py` (824 passed; the 2 failures of `test_mcp_server.py` came from another session's uncommitted `mcp/tools.py` and pass on CI)
- [x] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass (run 46626986505 green after the version-load fix f728324; QGIS 3.44 runs only on a manual run)
