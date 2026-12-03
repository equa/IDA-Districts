## Why

The feedback list on Districts Modeler 1.1 names five problems around results and the UI that are still in the code:

- the `.prn` measurement import runs without a loaded version;
- the OSM preview of the import tab produces error messages offline;
- "Open network model" opens only the first sub-model;
- the energy plants' KPIs `Qsup_heat_ep` and `Qsup_cold_ep` appear with swapped meaning (heat counted as negative
  cold);
- a hidden pipe-laying mode `loop-in-connection` is in the code but not reachable.

## What Changes

- **Measurement import:** the `.prn` import refuses without a loaded version, with the existing message.
- **OSM preview:**
  - the import tab checks the tile server with a short request before it renders;
  - offline, it shows a placeholder with "OSM preview not available offline" and pushes no error.
- **Open network model:** with more than one sub-model, a dialog lets the user check the sub-models to open, and each
  checked one opens; with one sub-model it opens directly, as today.
- **Plant KPIs:**
  - existing results and the heat balance confirm the sign first (heat into the network is positive in IDA);
  - the plant sensor's gain becomes −1, as in the heat balance, so `Qsup_heat_ep` is the heat the plants feed into the
    network (positive) and `Qsup_cold_ep` the heat they take out (negative, as the customers' cold value);
  - **BREAKING** for results: versions simulated before differ in sign from those simulated after; the network report
    notes the convention.
- **Loop-in connection:**
  - **BREAKING** (code only): the unreachable mode `loop-in-connection` and its commented dropdown entry are removed;
  - the topology check `checkLoopInConnections` stays.

## Capabilities

### New Capabilities

- `measurement-import`: the `.prn` measurement import needs a loaded version.
- `osm-preview`: the import tab's OSM preview with and without a connection.
- `open-network-model`: opening one or several sub-models of the network model in IDA Districts.
- `plant-kpis`: the meaning and sign of the energy plants' supply KPIs.

### Modified Capabilities

(none)

## Impact

- Code:
  - `ida_rv.py` (`checkImportData`);
  - `districts.py` (`on_tab_changed`, `showOpenModel`);
  - `ida_mosim.py` (`openModel`) and `ida_mosim_dialog.py` (`OpenModelDialog`);
  - `outputs.py` (plant `Gain`);
  - `utility_functions/reports.py` (the note);
  - `PipeLayingAlgorithm.py` and `ida_pp_dialog.py` (loop-in removed).
- DB: no schema change.
- Results: plant KPI columns change sign for versions simulated after the change.
- UI texts: the offline placeholder, the report note, German translations.
- Tests: unit tests (import check, preview offline), ida tests (plant KPI sign, two sub-models).
