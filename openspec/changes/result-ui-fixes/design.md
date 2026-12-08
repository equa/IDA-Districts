## Context

The feedback list on Districts Modeler 1.1 names five result and UI problems (see proposal.md). The current code:

- **Measurement import:** `importMeasurementData` → `checkImportData` (`ida_rv.py`) uses `config['versionName']` in its
  SQL without checking that a version is loaded.
- **OSM preview:** `on_tab_changed` (`districts.py`), when the import tab opens:
  - builds an XYZ layer on `tile.openstreetmap.org` and renders it with `QgsMapRendererParallelJob`;
  - saves the image as `osm_snapshot.png` and shows it in `labelOsmPreview`;
  - offline, the tile requests fail and QGIS's network logger reports them; an invalid layer raises an exception.
- **Open network model:** `showOpenModel` opens `submodels[0]` only. The dialog `OpenModelDialog` (checkable
  `combo_submodels`) and `ida_mosim.openModel`, which opens every checked sub-model, exist but are inside a disabled
  string block.
- **Plant KPIs:**
  - `outputs.py` builds, for plants and for customers alike, a sensor that sums the meter power `P` of the template
    connections, then a `Gain` (default gain), then `SEPSIGN`;
  - the positive part goes to EMETER `Qsup_heat_*`, the negative part to `Qsup_cold_*`, and `Qsup_*` is
    positive − negative;
  - for customers heat leaves the network; for plants it enters it, and the feedback reports the plant's heat in
    `Qsup_cold_ep`.
- **Loop-in connection:**
  - `PipeLayingAlgorithm.py` has a branch `customer_connection_mode == 'loop-in-connection'`, and the dropdown entry in
    `ida_pp_dialog.py` has been commented out since the initial commit;
  - the topology check `checkLoopInConnections` reports chained connections as errors.

## Goals / Non-Goals

**Goals:**

- G1: no import writes into an unset version.
- G2: the import tab works offline without error messages.
- G3: every sub-model of a network can be opened from the plugin.
- G4: `Qsup_heat_ep` and `Qsup_cold_ep` mean what their names say, positive.
- G5: no unreachable feature code for loop-in connections.

**Non-Goals:**

- Recomputing plant KPIs of versions simulated before the change.
- Loop-in connections as a feature (a change of its own if wanted).
- An offline OSM tile cache.

## Decisions

### D1: Measurement import needs a version (T11)

- `importMeasurementData` checks `config['versionName']` before `checkImportData`.
- Without a loaded version it shows the existing `no_version_loaded` message and returns.

### D2: OSM preview offline (T12)

- Before rendering, `on_tab_changed` sends one request to the tile server (`QgsNetworkAccessManager.blockingGet` on
  the tile 0/0/0, timeout 2 s).
- If it fails, the layer is not created, `labelOsmPreview` shows the text "OSM preview not available offline", and no
  message is pushed.
- An invalid layer does the same instead of raising.
- The request goes through `QgsNetworkAccessManager`, so it honours the QGIS proxy settings that the tile layer uses
  too.
- *Alternative:* `urllib` like the Overpass download. Rejected: it ignores the QGIS proxy, so behind a proxy it would
  report offline while the tiles load.

### D3: Open several sub-models (T13)

- `showOpenModel` with one sub-model opens it directly, as today.
- With more than one, it shows `OpenModelDialog` with the sub-models (none checked, plus "check all"), and
  `ida_mosim.openModel` opens each checked one with its own `WorkerOpenModelCmd`.
- The disabled string block is replaced by this code.
- `OpenModelDialog` gets `update_progress` and `update_finished` if it lacks them (`openModel` connects to them).

### D4: Plant KPI sign (T14)

1. Gate: confirm the sign before changing the model.
   - The IDA convention (confirmed by the user): heat going into the network is positive, heat leaving it negative;
     the heat balance follows it by multiplying every sensor by −1 (`outputs.py`, `hb_*` gains).
   - The KPI sensor has no −1, so it counts heat from the network into the component as positive.
   - Existing results confirm this:
     - `hc_network` (1 January): plant −73 938 in `Qsup_cold_ep`, while its heat balance shows the plant +6.2 MW
       into the network;
     - `low_temp_cost_opt` is dominated by cooling (customers reject heat, plants take it out), consistent with the
       same reading.
   - So the sign does not depend on the template, and no new simulation was needed for the gate.
2. `outputs.py` gives the plant `Gain` the parameter `(:PAR :N |k| :V -1)`, the form the heat balance already uses, so
   heat into the network is positive and goes to `Qsup_heat_ep`, heat taken out to `Qsup_cold_ep`, and `Qsup_ep` is
   heat − cold. The customer KPIs stay: they count demand, i.e. heat leaving the network for the customer, as
   positive.
3. The network report and the MCP key figures read the columns unchanged.
   - The report notes under the KPI table, when it holds plant supply KPIs: "Energy plants: heat fed into the network
     counts as heating, heat taken out of the network as cooling."
   - A version whose network was built before the change also gets the note that its plant KPIs were simulated with
     the old sign convention, asking to build and simulate again.
   - The age comes from the file `versions/<version>/kpi_convention.json` (`{"plant_kpi_sign": 2}`), written by the
     network build together with the plant KPI macro (`writeKpiConvention`), read by `loadKpiConvention` (no file:
     1). A file of the build is used, not the simulated outputs, because a model built before the change can be
     simulated after it.
- *Alternative:* flip the sign when loading results. Rejected: the `.prn` files and the model would keep the wrong
  meaning, and every reader of the files would need the same correction.

### D5: Loop-in connection removed (T15)

- The `loop-in-connection` branch of `PipeLayingAlgorithm.py` and the commented dropdown line go;
  `customer_connection_mode` keeps "shortest-way-connection".
- `checkLoopInConnections` and its use in the topology stay.
- The mode is not saved anywhere (it comes only from the dropdown), so `connectCustomersStreet` always lays the
  shortest-way connections, whatever mode value it is given.

### D6: QGIS versions

- All of it runs on QGIS 3.44 and 4.2.
- `QgsNetworkAccessManager.blockingGet` and `QgsNetworkRequest`/`QNetworkRequest` exist in both; the request's
  timeout attribute uses the enum names of `utility_functions/compat.py`.

### D7: Upgrade

- No schema change.
- The marker of D4 is written at the next network build; an older build has none, which reads as the old convention.

## Risks / Trade-offs

- [The sign might depend on the template's connection direction] → checked in D4 step 1: the heat balance of both
  projects on this PC follows the network convention with the same −1 for every template, so the KPI sensor's
  orientation is the same for all; the ida test of the heating sample checks the result after every change.
- [Only the heating sample is simulated in the tests; a plant taking heat out is not simulated] → the sign is one
  `Gain` for all plants, so the heating case tests the orientation; the cooling case follows from SEPSIGN.
- [The 2 s connection check delays the import tab on a slow line] → it runs once per opening of the tab and only when
  the tab is opened; the timeout bounds it.
- [Removing loop-in loses code someone may want] → it stays in the git history; a feature change would start from
  there.

## Migration Plan

- Nothing to migrate in the DB.
- Plant KPIs of existing versions keep their stored values until the version is simulated again; the report says so
  (D4).
- Rollback: reverting the commit. Versions simulated in between have the new sign, which the reverted report no longer
  notes.

## Open Questions

(none)
