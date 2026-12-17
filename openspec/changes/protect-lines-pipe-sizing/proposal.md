## Why

The pipe sizing of the pre-processing tab gives every line of the sized network a new pipe bundle. Existing or
already built sections, or lines with planned reserve capacity, must keep their pipes; today the only way is to
reset them by hand after every run. The hydraulic balancing and the cost optimization already have a list of
protected lines (change protect-lines), the pipe sizing has none.

## What Changes

- The pipe sizing dialog gets the section "Protected lines" below the pipe selection: the list widget of the
  cost optimization (`ProtectedLinesWidget`) with "+", "−" and "Add selected lines".
- The list is the one of the hydraulic balancing and the cost optimization:
  `versions/<version>/dynamic_sizing_protected_lines.json`, read when the dialog opens and saved at every start.
- A protected line keeps its pipe bundle; all other lines are sized as before. After the topology run of the
  sizing a line is protected if it lies on a protected line of the version (matched by geometry).
- At the start, an entry that is not a positive integer stops the sizing with a message naming it; IDs that are
  no line of the sized network are named in an info and not protected in this run.
- The info text of the dialog explains the protected lines (de, en).

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `protected-lines` (added by the open change protect-lines): the protection also applies to the pipe sizing of
  the pre-processing tab; requirements added, the existing ones unchanged.

## Impact

- `districts/ida_pp_dialog.py` (`PipeSizingDlg`: section, list loaded from the version, `protected` to the worker).
- `districts/pipe_sizing.py` (`startPipeSizing`: check, save, IDs of other networks; `WorkerPipeSizing`: the
  protected lines left out of the sized lines).
- `districts/utility_functions/protected_lines.py`: `notProtectedCondition` (SQL condition by geometry).
- Translations (de/en): tooltip, info text `pipe_sizing_info`.
- No DB schema change, no upgrade step. The AI job `run_pipe_sizing` starts through the dialog and so uses the
  list as well.
