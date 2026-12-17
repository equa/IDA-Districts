## 1. Component list (D1, D2)

- [x] 1.1 `utility_functions/component_list.py`: `components.json` (load, save, entries with name, feature, template, component, type, size, stage_rule, source), using the list functions of `network_pumps`
- [x] 1.2 Detection from the templates (`parseTemplate`) with the table of D1 (no valves and expansion vessels; the network pumps stay the pump item); QMax at 99'999 or unset proposes "peak"; a heat pump's Q_cond_1 from its model resource (template DB-RESOURCE or IDA's dbdata.lsp)
- [x] 1.3 Size evaluation: parameter, formula (own parser: + − · / π, powers, parameter names; no `eval`), peak (plant heat or cold into the network), count; "no size" for a missing parameter; per feature the template's values overlaid with the parameter mapping (`public.model_parms`, macro :FEATURE)
- [x] 1.4 `component_list_dialog.py`: the entries with size source and stage rule, add, remove, change, detect again
- [x] 1.5 Tests: detection on the default and HP templates, the formula parser (valid, invalid, missing name), sizes per source, the dialog (no IDA)

## 2. Costs (D3, D5)

- [x] 2.1 `ensureEconomicTables`: table `public.component_cost_overrides`; the type rows of D1 with example costs in `createScenario` and without costs in old scenarios; the example sources in `economic_data.py`
- [x] 2.2 `loadScenario`: types and overrides into the scenario dict; the component cost factor in `applyOverrides` and in the sensitivity parameter rows
- [x] 2.3 The component dialog of economic-scenario-ui: all types and a second table for the overrides of the chosen scenario, saved row by row
- [x] 2.4 Tests (e2e): example costs of a new scenario (economic-scenario-ui), an override replacing one feature's component, the sizes per customer from the parameter mapping

## 3. NPV, stages and cost model (D4, D6, D7)

- [x] 3.1 `network_economics`: one investment item per entry, its cost summed over the features with the cost per feature kept; components without size or costs collected for the check
- [x] 3.2 `network_stages.newItems`: stage rule "steps" (cost difference at the stage start) and "all_stages" (once, largest size)
- [x] 3.3 Cost model: no change needed; the step prices no component investment (the pump investment never was in it), the components are constant in the step (D7)
- [x] 3.4 Start check of the cost optimization: entries without size, types without costs
- [x] 3.5 Tests: two substations of 5000 € each (e2e), the stage rules (boiler 500 → 700 kW, a customer new in stage 2, a substation growing later) and the notes of the start check (unit)

## 4. Reports (D8)

- [x] 4.1 Cost optimization report and network report: component table per type, overrides marked, entries without size or costs named, the size source of a peak from representative weeks named
- [x] 4.2 Purchase table with the components' purchases and enlargements
- [x] 4.3 Tests: the report sections of a run with components (e2e), an old run without them

## 5. End to end

- [x] 5.1 Test (ida): a cost optimization over two stages with components: the NPV contains the component items, the report their table

## 6. Translations and documentation

- [x] 6.1 Every new text with `tr_msg` and a German translation, de compiled
- [x] 6.2 README.md and CLAUDE.md: `components.json`, the component dialog, the overrides, the size sources

## 7. Validation

- [x] 7.1 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes (with `-m "not ida"` without IDA Districts), including test_static_mypy.py and test_messages.py (QGIS 4.2, 2026-12-02: 879 passed, 48 skipped; test_dynamic_pipe_sizing failed once on an IDA timeout opening the model and passed alone)
- [x] 7.2 CI: commit, push to dev and watch the plugin-tests run until both QGIS jobs pass (manual run 46893845781: QGIS 4.2 and 3.44 green)
