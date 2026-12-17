## 1. Catalogue and parameters

- [x] 1.1 `statics_catalog.py`: K_q of EN 13941-1 Figure 10 (φ′ 15–45°, Z/D 0–20, interpolated), v_u of Table 12, R_p0.2(T) of P235GH, Table 7 angles, each with its source
- [x] 1.2 `statics_checks.py`: parameters of E7 (new, changed, removed) with sources naming EN 13941-1:2019+A1:2021 and the clause
- [x] 1.3 `statics_db.ensureStaticsParameters` deletes the removed keys; `DB_projectTablesDefault.txt` regenerated
- [x] 1.4 Templates `heating_network` and `db_default_values`: steel material of the isoplus rigid pipes named P235GH

## 2. Solver

- [x] 2.1 Steel properties E(T), α(T) by eq. (2), (3) per element and state (E1)
- [x] 2.2 Axial friction by eq. (8) with σ_v by eq. (9)–(11), slip 1 mm (E2)
- [x] 2.3 Lateral curve by eq. (14) with p_u (Figure 10) and v_u (Table 12) per case, PUR, cushion and soil in series (E3)
- [x] 2.4 Upward capacity Q by eq. (40)–(42) (E3)
- [x] 2.5 Bend flexibility k_b (C.1–C.3, angle reduction) and factors i_a1, i_a2, i_a5, i_ap; tee run and branch factors (C.17, Table C.4); kink factor (C.20) (E4)
- [x] 2.6 Element stresses σ_a and σ_t by eq. (58), (59), membrane and resulting equivalent stresses (Tresca) (E4)

## 3. Runs and checks

- [x] 3.1 Three runs per part with factored actions in the EN run (E5)
- [x] 3.2 A1 (force-controlled only, 7.2.2.2), A2, C1, C2, PUR compression and shear, cushion stress, kink angle, project class (E6)
- [x] 3.3 Manufacturer check on the characteristic run only for series with an allowed axial stress (E6)
- [x] 3.4 Result rows with the run; report with the edition, clauses and project classes
- [x] 3.5 Pads placed by the PUR compressive stress (7.3.1) on the factored run, thickness raised for the pad compression of the lower friction run (E3a)

## 4. Tests

- [x] 4.1 `test_statics_catalog` cases in `test_statics_checks.py`: K_q, v_u, R_p0.2(T), Table 7
- [x] 4.2 `test_statics_fe.py`: eq. (8) friction length, lateral curve (eq. 14), Q (eq. 40–42), Annex C factors, E.6 twin split; isoplus comparisons with their documented deviations
- [x] 4.3 `test_statics_checks.py`: A1, A2, C1, C2, PUR, cushion, kink angle, project class, manufacturer check only for its series
- [x] 4.4 `test_statics_solve.py` (e2e): parameters upgraded (obsolete keys removed), three runs in the result rows, report with the edition
- [x] 4.5 `test_statics_model.py`, `test_flexible_pipe_catalog.py`, `test_pipe_series.py` follow the changed defaults and template material

## 5. Translations and documentation

- [x] 5.1 German translations of the new texts; de/en compiled
- [x] 5.2 README.md and CLAUDE.md: EN 13941-1 as the basis of the statics checks

## 6. Validation

- [x] 6.1 Local: from `districts/` the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py`
- [x] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
