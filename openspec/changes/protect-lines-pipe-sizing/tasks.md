## 1. Sizing

- [x] 1.1 `protected_lines.notProtectedCondition(alias, version, lids)`: SQL condition by geometry (overlap within a 1 cm buffer above min(0.1 m, half the line's length)), `TRUE` without IDs
- [x] 1.2 `WorkerPipeSizing`: argument `protected`, condition added to the selection of the lines to size in both modes

## 2. Dialog and start

- [x] 2.1 `PipeSizingDlg`: section "Protected lines" with `ProtectedLinesWidget` below the pipe selection, filled from `loadProtectedLines` (error in the QGIS log on failure); `doSizing` passes `sized_protected`
- [x] 2.2 `startPipeSizing`: invalid entries stop with an error naming them; `saveProtectedLines` (failure as a warning); IDs not in the sized network named in an info and left out of the run

## 3. Tests

- [x] 3.1 test_protected_lines.py: `notProtectedCondition` without IDs and with IDs
- [x] 3.2 test_workflow.py `test_pipe_sizing` (e2e): the longest line protected with a copy of its bundle keeps it through topology and save; the list file holds it; the list cleared for later tests

## 4. Translations and documentation

- [x] 4.1 tr_msg with German translation for the new tooltip (label and messages reuse the protect-lines texts); info text `pipe_sizing_info` (de/en) explains the protected lines; translations de/en compiled
- [x] 4.2 README.md and CLAUDE.md: no change needed (the README does not describe the protected lines or list version files for them; CLAUDE.md names no protected-lines files)

## 5. Validation

- [x] 5.1 Local: from districts/, test_protected_lines.py, test_messages.py and test_static_mypy.py pass; test_workflow.py up to test_pipe_sizing passes for the heating template (`-m "not ida"`)
- [ ] 5.2 CI: commit, push to dev, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
