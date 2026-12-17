## 1. Parameters and tables

- [x] 1.1 `statics_checks.py`: parameters `transition_max_movement_mm` (no value, "to be confirmed"), `transition_min_rigid_m` 2.5 (isoplus 3.7 p. 12), `flex_free_end_angle_deg` 30 ("plugin assumption"); added by `upgrade.py` to old projects; in the solver fingerprint
- [x] 1.2 `statics_db.py`: table `statics_result_flexible` in `STATICS_TABLES_SQL` and `RESULT_TABLES`, version upgrade; `DB_versionTablesDefault.txt` regenerated (P6, P7)

## 2. Pure functions

- [x] 2.1 `statics_flexible.py`: temperature hours in 1 K classes per carrier and segment, period weights (P3)
- [x] 2.2 `statics_flexible.py`: permissible time from the ratings (log time against pressure, linear in temperature, lowest column below, zero above, extrapolated flag), Miner's sum, lifetime, utilisation (P3)
- [x] 2.3 `statics_flexible.py`: straight runs between free ends with the angle parameter, friction-limited axial stress σ = min(E·α·ΔT, f·L/2/A) with `statics_fe.soil` (P4)
- [x] 2.4 `statics_flexible.py`: temperature and pressure checks with sources, transition movement (no verdict while "to be confirmed") and rigid stub length (P2, P5)

## 3. Calculation and results

- [x] 3.1 `statics_solve_db.py`: read series, ratings, material values and simulated series of the non-rigid pipes; flexible rows per pipe and carrier; skipped list only for pipes still not checkable (P1)
- [x] 3.2 `statics_solve_db.py`: transitions from the steel run's node rows and the model geometry; `connection_not_calculated` no longer written (P5)
- [x] 3.3 `statics_solve_db.py`: `writeResults` for `statics_result_flexible`, findings with texts, summary `flexible`, report section "Flexible and plastic pipes" (P6)
- [x] 3.4 `statics_result_layers.py` and `statics_results_dialog.py`: layer "Statics flexible pipes" with the utilisation renderer, flexible rows in the tab "Pipes" with selection and zoom (P6)

## 4. Tests

- [x] 4.1 `test_statics_flexible.py`: rating interpolation and the spec scenarios (10 years at 80 °C and 7.7 bar, extrapolation at 70 °C and 6 bar, zero above 95 °C), period weights, Miner's sum, friction-limited stress (8 m passes, 150 m fails), free-end angle, transition rules
- [x] 4.2 `test_statics_model.py`: new parameters with their sources in an old project, table SQL equal to `DB_versionTablesDefault.txt`
- [x] 4.3 `test_statics_solve.py` (e2e): a heating_network version with an isopex line (series and ratings from the template): flexible rows, no skip for it, transition findings instead of `connection_not_calculated`, report section, old version gets the table
- [x] 4.4 `test_statics_result_layers.py` (e2e): five layers, flexible layer not switched by the view, flexible rows in the tab "Pipes" with selection

## 5. Translations and documentation

- [x] 5.1 Finding texts, report section, layer name and dialog texts with `tr_msg` and German translations; de/en compiled
- [x] 5.2 README.md (flexible and plastic pipes in the statics) and CLAUDE.md (`statics_flexible.py`, `statics_result_flexible`)

## 6. Validation

- [ ] 6.1 Local: from `districts/` the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py`
- [ ] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
