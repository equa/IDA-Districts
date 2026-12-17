## 1. Parsing and names (D1, D3)

- [x] 1.1 New `utility_functions/measurement_prn.py` (no QGIS/DB): `normaliseName`, `headerNames`, `selectableNames`, `readPrn` (line parser instead of the planned `np.loadtxt`, for line numbers; `MeasurementFileError`: non-numeric line, column count, no rows, times not increasing), `fileId`, `aliasProblems`
- [x] 1.2 Tests `test_measurement_prn.py`: the headers `# time a b`, `#Time a b`, `# time order a b`; columns by name per file; blank lines; column-count mismatch; no rows; non-numeric line number; times not increasing; `12.5.prn`; normalisation `T-Sup [°C]`; empty, duplicate, `_m_` and too-long names

## 2. Settings and dialog (D2, D3, D6)

- [x] 2.1 `dataSourceDialog`/`getSourceVars`: variables from the first `.prn` file of the source via `selectableNames`; empty directory → message instead of IndexError
- [x] 2.2 `ImportMeasuremntsDialog`: alias cells normalised on commit (`itemChanged`, signals blocked); `QProgressBar`, hidden problem list (`QPlainTextEdit`), `update_progress`, `update_status`, `update_finished`
- [x] 2.3 `importSettings(dlg)`: plain dict of source, feature type, checked variables with alias/min/max, `dt_s`, delete options; settings problems (no variable, step, aliases) shown at once without a worker
- [x] 2.4 `importMeasurementData(dlg, config, plugin_dir)`: keeps the version check, reads base year and SRID in the main thread, starts the worker with `startWorkers`; `showImportMeasurements` wiring updated

## 3. Worker and transaction (D2, D4, D5, D6)

- [x] 3.1 New `measurement_import.py`: `WorkerImportMeasurements(QRunnable)` with its own `dbConnect` connection, `autocommit = False`, `closesOwnConnection`; signals progress, status, finished(dict), error
- [x] 3.2 Check phase: `.prn` files only, `fileId`, `readPrn`, selected variables per file, IDs in one `= ANY(%s)` query, older column spelling (D4); all problems in one list, first 20 shown with "… and N more"
- [x] 3.3 Write phase in one transaction: drop/create, truncate or delete by IDs, `CREATE INDEX IF NOT EXISTS (fid, time)`, `setval` of the id sequence, per file interpolation and `COPY (fid, time, geom, "$<name>")`; commit, rollback on any exception
- [x] 3.4 Remove the replaced code from `ida_rv.py` (`checkImportData`, the old `importMeasurementData` body, `copy_string_iterator_mData`, the `getMaxIdSchema` use) and keep `limitValue`, `clampValue`; `interpolationHours` moved to `measurement_prn.py` (no import cycle)
- [x] 3.5 Tests (e2e, test DB): values by header position; bad file in a directory writes nothing; a write error rolls back the truncate; re-import with delete existing data; older table with `$Tsup` re-created or refused; index and ids after the sequence; interpolation as before
- [x] 3.6 Tests (unit, fake worker signals): `update_finished` closes the dialog on success and lists problems on failure; settings problems start no worker; the existing no-version test still passes

## 4. Translations and documentation

- [x] 4.1 New `tr_msg` texts (file, column, time, name, table and success messages) with German translations; de and en compiled
- [x] 4.2 Description text `description_importPRNData` (de/en): the header rule (first column time in hours, names by header) and the normalised table names
- [x] 4.3 README.md and CLAUDE.md: the measurement import (`measurement_prn.py`, `measurement_import.py`, header rule, all or nothing, normalised names)

## 5. Validation

- [ ] 5.1 Local: from `districts/`, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including `test_static_mypy.py` and `test_messages.py`
- [x] 5.2 Manual check in QGIS 4.2: import a directory of `.prn` files with interpolation, show the data on the map
- [ ] 5.3 CI: commit, push to `dev`, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass; QGIS 3.44 by a manual run before the merge to `main`
