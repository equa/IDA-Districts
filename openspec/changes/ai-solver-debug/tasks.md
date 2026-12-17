## 1. Solver output

- [x] 1.1 `utility_functions/solver_log.py`: header, step table, module, message categories with hints, tail (`parseScreen`), reading a large file from its end
- [x] 1.2 IDA folders of a version in %TEMP% and under the version folder, newest first, model folder match (`screenFolders`, `matchesVersion`)
- [x] 1.3 Debug command with the solver path and the suggested step (`debugCommand`), trace file and trace search (`traceFile`, `traceSearch`)

## 2. Debug run

- [x] 2.1 Copy of the IDA folder into `<version>\solver_debug\idamod_<time>` without traces, autosave and footprint (`copyForDebug`)
- [x] 2.2 Background start of `IDASolver i=ida_lisp l/<step>` with console log, time limit, one run at a time, status (`startDebug`, `debugStatus`)
- [x] 2.3 `ToolContext.confirm`: question in QGIS for every client; one open question at a time

## 3. Tools and guidance

- [x] 3.1 Tools `solver_log`, `solver_trace`, `solver_debug` in `mcp/tools.py` (only listed folders; defaults: the version's run, the newest trace); `tools_snapshot.json`
- [x] 3.2 Procedure in the MCP server's instructions, the chat tab's system prompt and the `guide` of `solver_log`; texts that promised read-only tools adjusted

## 4. Tests, translation, docs

- [x] 4.1 `test/test_solver_log.py`: categories, header, step, folders, version match, debug command, trace search, copy, background run (stand-in script), time limit, one run at a time, tools with a declined and an accepted question, no second question
- [x] 4.2 Translation: the confirmation text with tr_msg and its German translation, de compiled
- [x] 4.3 Docs: README.md (AI connection) and CLAUDE.md (AI connection)
- [x] 4.4 Manual check with IDA Districts: `solver_debug` on a real run writes `ida_lispL.TRC`; `solver_trace` finds a component in it
- [x] 4.5 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes, including test_static_mypy.py and test_messages.py
- [ ] 4.6 CI validation: commit, push to dev, watch the plugin-tests run until both QGIS jobs pass
