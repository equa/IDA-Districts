## 1. Pump table (D1)

- [x] 1.1 `template_graph.py`: `PUMP_TYPES` as a table type → power variable (NMF `PUMP`, `PUMPMCTRL`, `PUMPCIRC`, `PUMPECTRL`, `PUMPUPE` → `PPUMP`; `|pumpLimitFlow|`, `|pumpVarSpeed|` → `|Pel|`); `PUMP_VARIABLE` removed and its users changed
- [x] 1.2 `detectPumps`: the variable as the component lists it (bars and case ignored in the match), else the table's spelling

## 2. Unknown pump-like components (D2)

- [x] 2.1 `NOT_PUMP_TYPES` (heat pumps, `Bi2UniSwitchPump`) and the warning `unknown_pump` for a type containing "pump" outside the table; the macro warning covers table and unknown types
- [x] 2.2 `network_pumps_dialog.warningText`: text for `unknown_pump` through `tr_msg`

## 3. Tests (D5)

- [x] 3.1 `test_network_pumps.py`: `test_low_temperature_sample` expects `pump_cooling_sub`, `pump_heating_sub` with `|Pel|`; snippets for every table type, the variable as written, `unknown_pump`, the exclusions, the macro warning for an unknown type
- [x] 3.2 Test (unit): the pump power output on `|Pel|` of the sample's Modelica pump `pump_heating_sub` (`test_pump_power_output_on_a_modelica_pump`); no simulation test (D5)
- [ ] 3.3 Check of `Pel` (T2, by hand once the updated IDA Districts is installed): project from `low_temperature_network`, version `ideal_heat_source`, pump power requested, simulate 1 January, `customer_s_ppump` holds `pump_heating_sub`; record the result in design.md

## 4. Translations and documentation

- [x] 4.1 German translation of the `unknown_pump` text; de and en compiled
- [x] 4.2 README.md (detected pump types, the warning) and CLAUDE.md (pump table in `template_graph.py`)

## 5. Validation

- [x] 5.1 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (with `-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py (959 passed)
- [ ] 5.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs (4.2 and 3.44, manual run) pass
