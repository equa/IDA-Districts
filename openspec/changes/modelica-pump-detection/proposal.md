## Why

The network pump detection (`template_graph.detectPumps`) knows only the NMF pump types `PUMP`, `PUMPMCTRL` and
`PUMPCIRC`, and it reads every pump's power from `PPUMP`.

- The IDA Districts samples installed on 3 December 2026 use the Modelica pump `|pumpVarSpeed|` in
  `low_temperature_network/4_simplified_consumer_hp`. The detection finds no pump there, so the pump power of these
  customers is never requested, and their pump energy is missing from the economic evaluation, the cost optimization
  and the network report, without a warning.
- The same holds for the installed pump types `PumpECtrl` and `PumpUPE` (NMF) and `pumpLimitFlow` (Modelica).
- `test_network_pumps.py::test_low_temperature_sample` fails on the reinstalled samples, locally and on the CI runner.

## What Changes

- The detection uses a table of pump types, each with the variable of its electrical power:
  - NMF pumps `PUMP`, `PUMPMCTRL`, `PUMPCIRC`, `PUMPECTRL`, `PUMPUPE` with `PPUMP`;
  - Modelica pumps `|pumpLimitFlow|` and `|pumpVarSpeed|` with `|Pel|`.
- A component whose type contains "pump" but is not in the table (heat pumps and switches excluded) is not detected;
  the detection reports it as a warning in the "Network pumps" dialog, where it can be added by hand as today.
- The plugin keeps working with an IDA Districts installation that lacks `pumpVarSpeed`: the detection reads only the
  template text and never the installed library.
- Saved pump lists (`networkPumps.json`) keep their entries; a new detection adds the newly recognised pumps.

## Capabilities

### New Capabilities

- `network-pump-detection`: which components of a plant or customer template count as network pumps, the variable
  of their electrical power, and the warnings for pumps that are not analysed.

### Modified Capabilities

(none)

## Impact

- Code: `utility_functions/template_graph.py` (pump table, detection, warnings), `network_pumps_dialog.py` (warning
  text).
- Data: no DB change; `networkPumps.json` unchanged in format.
- Results: projects whose templates use one of the new pump types get their pump power and pump energy after the
  next detection and simulation.
- UI texts: one new warning with its German translation.
- Tests: `test_network_pumps.py` (table types on template snippets, the new sample's pumps, the warning), an ida
  test of the simulated `pumpVarSpeed` power that skips without the model in the installation.
