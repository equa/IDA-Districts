## Context

- `template_graph.detectPumps(path)` builds the fluid graph of a template (.idm), starts at the network connections
  (`PMT2mux_<bundle>_<seq>_<type>_<conn>`, `<bundle>_<seq>_Flowmeter2`) and returns the components it reaches whose
  type is in `PUMP_TYPES = ('PUMP', 'PUMPMCTRL', 'PUMPCIRC')`, each with `PUMP_VARIABLE = 'PPUMP'`.
- Pumps in the template's macros (other .idm files of the folder) are not analysed; they give the warning
  `macro_pump`.
- `network_pumps.py` writes the found pumps into `networkPumps.json`; `outputs.py` requests each entry's variable as
  output `ppump_c`/`ppump_ep`; the economics price the summed pump power.
- The samples installed on 3 December 2026 use `|pumpVarSpeed|` (Modelica, ports `|liq1|`/`|liq2|`) in
  `low_temperature_network/4_simplified_consumer_hp`. The fluid graph reaches `pump_heating_sub` and
  `pump_cooling_sub` from `PMT2mux_3_1_3_1`/`_2` and correctly not the hot water pump `dhw_pump_sub`; only the type
  table stops the detection.
- The installed library (`lib\Components`, 11 November 2026) has no `pumpVarSpeed`. It has `PumpECtrl` and `PumpUPE`
  (NMF, `PPump`) and `pumpLimitFlow` (DistrictsMo, Modelica, `Power Pel`).
- `energy_use.py` already detects components by a table `DETECTED_TYPES` (type → variable), including the Modelica
  heat pump `HP_B2B` with `|P_el_total|`, and keeps the variable as the template writes it.

## Goals / Non-Goals

**Goals:**

- G1: every pump type available in IDA Districts today is detected with the variable of its electrical power.
- G2: a pump-like component the detection does not know is reported, never silently dropped.
- G3: no dependence on the installed IDA Districts library.

**Non-Goals:**

- Detecting pumps inside macros (still the `macro_pump` warning).
- Checking that a template's component types exist in the installed library.
- Changing the pump power estimate or the economics of pump energy.

## Decisions

### D1: Pump table (T1, T2)

- `PUMP_TYPES` and `PUMP_VARIABLE` become one table `PUMP_TYPES = {type: variable}`:
  - `PUMP`, `PUMPMCTRL`, `PUMPCIRC`, `PUMPECTRL`, `PUMPUPE` → `PPUMP`;
  - `|pumpLimitFlow|`, `|pumpVarSpeed|` → `|Pel|`.
- The type is matched as the template writes it (`:T |pumpVarSpeed|` keeps its bars, as `|hx|` in `energy_use.py`).
- The variable is taken as the template writes it when the component lists it (with or without bars, any case), the
  table's spelling otherwise, as `energy_use.detectEnergy` does.
- `Pel` of `pumpVarSpeed` is given by the user (T2); it cannot be read on this PC (see Risks).
- *Alternative:* a type matched by the word "pump". Rejected (T1): it would count `Bi2UniSwitchPump` (a switch) and
  guess variables.

### D2: Unknown pump-like components (T3)

- A component of the template whose type contains "pump" (case-insensitive, bars ignored), is not in the table and is
  not excluded gives the warning `('unknown_pump', <template file>, <component> (<type>))`, whether or not the graph
  reaches it.
- Excluded: heat pumps (type containing "heatpump", `HP_B2B`, `HP_B2B_`) and `Bi2UniSwitchPump`; the exclusions live
  next to the table (`NOT_PUMP_TYPES`).
- The "Network pumps" dialog shows it: "{feature} template {name}: component {component} looks like a pump but its
  type is not known; add it if it moves network water." Adding it by hand (variable or estimate) is the existing path.
- In macros the `macro_pump` warning covers the table types and the unknown pump-like types alike, since macros are
  not analysed.

### D3: No dependence on the installed library (T2)

- The detection reads only the template text, as today; nothing looks into `lib\Components`.
- A template using `pumpVarSpeed` simulates only with an IDA Districts that has the model; that is IDA's limit, not
  the plugin's, and no plugin function (detection, outputs, cost optimization, report) fails because of it.

### D4: Saved pump lists

- `networkPumps.json` keeps its format and entries. "Detect" adds the newly recognised pumps as `found`, as for any
  new pump; entries added by hand stay.

### D5: Tests (T4)

- `test_network_pumps.py` reads the installed samples as today; `test_low_temperature_sample` expects
  `pump_cooling_sub`, `pump_heating_sub` with `|Pel|` (skips when the sample is missing, as today).
- Template snippets cover each table type, the variable as written, the warning and the exclusions.
- A unit test writes the pump power output onto `|Pel|` of the sample's `pump_heating_sub`; the plugin side is
  thereby tested without IDA.
- No simulation test: the test projects always load `base1`, which `low_temperature_network` lacks, and the installed
  library has no `pumpVarSpeed`, so such a test could not run here. IDA's acceptance of `Pel` is checked once by hand
  with the updated IDA Districts (task 3.3).

### D6: QGIS versions

- Runs on QGIS 3.44 and 4.2; pure Python without Qt in `template_graph.py`, the warning text through `tr_msg` in the
  dialog. No Qt5/Qt6 difference is touched.

### D7: Upgrade

- No DB schema change; nothing in `upgrade.py`.

## Risks / Trade-offs

- [`Pel` of `pumpVarSpeed` is not verified on this PC] → given by the user, and `pumpLimitFlow` of the installed
  library names its power `Pel` too; a manual simulation with the updated IDA Districts checks it (task 3.3).
- [The samples change again and the expected names in `test_low_temperature_sample` with them] → accepted (T4): the
  test is meant to follow what IDA Districts ships.
- [A pump type added to IDA later is missed] → D2 warns about it in the dialog; the table gets a line.
- [`PumpECtrl`, `PumpUPE` and `pumpLimitFlow` are in no sample] → covered by snippet tests only; their variable names
  are read from the installed `.nmf`/`.mo` files.

## Migration Plan

- Nothing to migrate. Existing pump lists gain the new pumps when "Detect" runs again; the pump power is requested at
  the next build and simulated with it.
- Rollback: reverting the commit; pumps found in between stay in `networkPumps.json` as ordinary entries.

## Open Questions

(none)
