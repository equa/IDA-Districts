## Context

The pipe sizing (`pipe_sizing.py`, dialog `PipeSizingDlg` in `ida_pp_dialog.py`) copies the version's lines into
`temp.lines`. In the mode "energy demand of the customers" (default) it first runs the network topology
(`WorkerGenerateNetworkTopology`), which rebuilds `temp.lines` from `temp.streets_help`: lines are split at
junctions, merged and numbered anew; the pipe bundle of each line is carried over. `WorkerPipeSizing` then
selects the lines of the network (without collector lines, `notCollector`) and sets a sized bundle on each.
"Save" writes `temp.lines` back (`saveTempTables` for the network, or an UPDATE of the bundles in the mode
"energy demand of the lines").

The change protect-lines added the list file `dynamic_sizing_protected_lines.json` (`protected_lines.py`), used by
the hydraulic balancing; the cost optimization reads the same file and has the reusable widget
`ProtectedLinesWidget` (`protected_lines_widget.py`).

QGIS 3.44 (Qt5) and 4.2 (Qt6): only `QListWidget`/`QPushButton` through the existing widget, no Qt5/Qt6
difference beyond `compat.py`. No DB schema change, no `upgrade.py` step.

## Goals / Non-Goals

**Goals:**
- Lines chosen by ID or on the map keep their pipe bundle in the pipe sizing, in both sizing modes.
- One list per version for every sizing tool.

**Non-Goals:**
- A separate list for the pipe sizing.
- Protecting a line for single sequences only.
- Junction zeta values: they are still recalculated for the whole network (also at protected lines).

## Decisions

**D1 – The shared list.** The pipe sizing reads and writes `dynamic_sizing_protected_lines.json` like the
hydraulic balancing and the cost optimization. A line the user wants to keep is kept by every tool.
*Alternative:* an own file for the pipe sizing – a line protected in one tool would be resized by the other.

**D2 – Matched by geometry.** `notProtectedCondition(alias, version, lids)` gives an SQL condition: the line
overlaps none of the protected lines of the version's schema (length of the line inside a 1 cm buffer of a
protected line above min(0.1 m, half the line's length)). The worker adds it to the selection of the lines to
size; protected lines are not selected and keep the bundle copied into `temp.lines`. In the topology mode the
IDs of `temp.lines` differ from the version's, so an ID comparison would protect the wrong line; a line that
only touches a protected line at its end is not protected. A merged line containing a protected piece is
protected as a whole (it keeps the bundle it had, which the topology merge requires to be equal).
*Alternative:* compare IDs – correct only in the mode "energy demand of the lines".

**D3 – Checks at the start.** As in the hydraulic balancing: an entry that is not a positive integer stops the
start with an error naming the entries; IDs that are no line of the sized network are named in an info and left
out of this run, but stay in the list and the file (they can belong to another network). The valid list is
saved before the sizing; a failed save is a warning, the sizing runs.

**D4 – Dialog.** The section "Protected lines" (label in the style of the other section titles) with
`ProtectedLinesWidget` below the pipe selection, filled from the file when the dialog opens (an unreadable file
gives an empty list and an error in the QGIS log). The checked IDs are passed to the worker as `protected`
(`dlg.sized_protected`). The info text `pipe_sizing_info` explains the list.

## Risks / Trade-offs

- [A protected line is undersized for the load behind it] → accepted: the user chose to keep it; the hydraulic
  balancing reports protected lines above the max. specific pressure loss.
- [A line next to a protected one overlaps it by more than 10 cm (e.g. duplicated geometry)] → it is protected
  too; such overlaps are a topology error found by the topology check.
- [Line IDs change when the network is rebuilt from scratch] → IDs not in the network are named at the start (D3).

## Open Questions

None.
