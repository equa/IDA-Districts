## 1. Tables and upgrade

- [x] 1.1 `utility_functions/pipe_potential_db.py`: SQL of the version table `pipe_potential` (D7) and the column `energy_plants.dp_max_bar`; `upgrade.py` creates both on version load; `DB_versionTablesDefault.txt` updated (D11)

## 2. Pure functions

- [x] 2.1 `utility_functions/pipe_potential.py`: allowed flow per pipe and step (Swamee-Jain, `waterProperties`, vectorized bisection to R_max, v_max), margin, criterion, utilisation at peak (D1)
- [x] 2.2 `pipe_potential.py`: upstream sets per step from `cost_model.upstreamPaths`, return lines, graph path to the nearest plant for steps without flow, `approximate` flag for multiple inflows or plants (D2)
- [x] 2.3 `pipe_potential.py`: b1 as path minimum, b2 by bisection against Δp_min of the node and the customers sharing the path, b3 against the plant's `dp_max_bar` and the pipes' `p_max_bar`; minimum over steps with step and binding element (D3)
- [x] 2.4 `pipe_potential.py`: kW conversion with c_p and ΔT per pair, default ΔT from design temperatures or 15 K / 4 K (D5)

## 3. Data access and results

- [x] 3.1 `pipe_potential_db.py`: sources (period tables or plain tables, runs shorter than a year accepted), series of line mdot/temp/p, customer and plant pressures, pipes per line and pair, topology graph; reasons for missing outputs (D4)
- [x] 3.2 `pipe_potential_db.py`: write `pipe_potential` in one transaction, mean simulated ΔT; `pipe_potential.json` with limits, sources, ΔT per pair, load time; out-of-date check (D6, D7)

## 4. UI

- [x] 4.1 `districts_dialog_base.ui` and `districts.py`: section "Pipe potential" after "map" with read-only `QTextEdit` description and `btn_pipePotential`; messages without version or connection (D8)
- [x] 4.2 `pipe_potential_dialog.py`: tab "Inputs" (limits with source and the sizing's 2.0 m/s in the tooltip, pairs with ΔT, plant limits saved to `energy_plants.dp_max_bar`), Calculate in a worker with progress and cancel (D6, D8)
- [x] 4.3 `pipe_potential_dialog.py`: tab "Results" with a, both capacities, binding limit, step, approximate; selection and zoom; out-of-date marker (D8)
- [x] 4.4 `utility_functions/pipe_potential_layers.py`: group "Pipe potential" with the five query layers, kg/s or kW by the ΔT constant in the SQL, `utilisationRenderer`, categories by criterion; redraw on unit or ΔT change without recalculation (D5, D8)

## 5. Validation

- [ ] 5.1 Spike (ida): a sink macro by hand in an NMF and a Modelica test project, per connection a `PMT2mux` with `M` from a `SOURCE-FILE` inside the macro, connection rows pressure-controlled; standalone invoke and network run; check flow and pressure; record the outcome and, if it fails, the switch to the fallback in design.md D9
- [ ] 5.2 `utility_functions/sink_template.py`: generate the sink macro per bundle type (or the fallback from 5.1), own pressure-controlled `public.connections` rows, `.prn` path written into the validation version's copy, reuse, `pipe_potential_sink` marker; topology skips it outside validation versions (D9)
- [ ] 5.3 `pipe_potential_dialog.py` tab "Validation": `PeriodsWidget`, default weeks of the base run, after an annual run three weeks plus the week of t*, optional year (D10)
- [ ] 5.4 Validation run per selected line: child version `<version>_p<k>`, customer at the end node, topology, `.prn` with Δṁ*, build, `PeriodRun`, load results; failures recorded and the next line validated (D10)
- [ ] 5.5 Comparison: utilisation of the binding criterion at t*, largest utilisation per criterion with its step, error %, "another limit or hour binds", sample note; saved per line in `pipe_potential.json` and listed in the tab (D10)

## 6. Tests

- [x] 6.1 `test_pipe_potential.py`: allowed flow and margin of the DN 100 scenario, pipe over its limit, b1 bottleneck, b2 customer binding, b3 plant limit and missing limit, approximate in a ring, steps without flow, kW conversion and ΔT change
- [x] 6.2 `test_pipe_potential_db.py` (e2e): old version upgraded (empty table, NULL column, nothing else changed), period run and one-month run as sources, missing `p_lines` reasons, one transaction kept on cancel, `pipe_potential.json` and out-of-date marker
- [x] 6.3 `test_pipe_potential_db.py` (e2e, dialog steps of `TestPipePotential`): button without version, calculation writes the five layers, selection in the list selects on the map, ΔT change redraws without calculation
- [ ] 6.4 `test_sink_template.py` (e2e): template created once per bundle type, other templates' `public.connections` rows unchanged, pressure-controlled sink rows, topology skip in ordinary versions
- [ ] 6.5 `test_pipe_potential_validation.py`: periods choice (annual base with t* outside the weeks, period base), comparison with a stand-in run (error, other binding limit, failed simulation); one `ida` test validating a tree line end to end

## 7. Translations and documentation

- [ ] 7.1 Section description, dialog texts, layer names, reasons and comparison texts with `tr`/`tr_msg` and German translations; de/en compiled
- [ ] 7.2 README.md (pipe potential and its validation) and CLAUDE.md (`pipe_potential*.py`, `sink_template.py`, `pipe_potential` table, `energy_plants.dp_max_bar`, `pipe_potential.json`, `<version>_p<k>`)

## 8. Validation

- [ ] 8.1 Local: from `districts/`, the QGIS Python runs `-m pytest` (with `-m "not ida"` without IDA Districts) and it passes, including `test_static_mypy.py` and `test_messages.py`; `npx openspec validate --all`
- [ ] 8.2 CI: commit the change's artifacts with its code, push to `dev`, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
