## Context

The measurement import (`ImportMeasuremntsDialog` in `ida_rv_dialog.py`, logic in `ida_rv.py`) writes `.prn` files
into version tables `customer_m_<alias>`, `energy_plant_m_<alias>` or `line_m_<alias>`. Each table has the columns `id`,
`fid`, `time`, `geom` and `"$<alias>"`. The current code:

- `getSourceVars` takes the variable names from the first line of the first file. It drops the tokens `#time`, `#`,
  `time` and `order`, comparing case-sensitively, and lowercases the rest.
- `importMeasurementData` reads variable *i* from data column *i*+2. It creates a table, truncates it or deletes the
  file's ID, interpolates, and writes with `COPY` using ids from `max(id)+1`.
- The plugin's connection is autocommit (`dbConnect`). Each `TRUNCATE`/`DELETE` is committed before the interpolation
  step is checked and before later files are parsed.
- Table names are unquoted, but the column `"$<alias>"` is quoted. `checkTableNameExists` compares the alias as typed.
- Readers find the variables by table name (`getResultVars`: `split_part(table_name,'_m_',2)`) and read the column
  `"$<var>"`.

The user settled the open choices in a decision session:

- T1: read by header position.
- T2: recognise time and `order` columns in any case.
- T3: check everything before writing.
- T4: in a directory, use only `.prn` files, and every file must contain the selected variables.
- T5: index the tables on `(fid, time)`.
- T6: read the file ID the same way when checking and when importing.
- T7: all or nothing (Q1 a).
- T8: normalise names (Q2 a).
- T9: run in a background worker (Q3 a).

The change must run on QGIS 3.44 (Qt5) and 4.2 (Qt6). It uses only widgets and enums already wrapped in
`utility_functions/compat.py` / `dialog.py` (`checkState`, `qt_item_flag`).

## Goals / Non-Goals

**Goals:**

- G1: every imported value comes from the column whose header names it.
- G2: a failed import leaves the database exactly as before.
- G3: every bad input ends in a message that names the file, line or setting, never a traceback.
- G4: table and column names are valid, lowercase and predictable from the dialog.
- G5: QGIS stays responsive during an import.

**Non-Goals:**

- Other file formats (CSV, Excel) or a time column other than hours since 1 January of the simulated year.
- Renaming or migrating existing `_m_` tables that nobody re-imports.
- Changing the readers of the `_m_` tables.

## Decisions

### D1: Parsing in a pure module (T1, T2, T3)

New module `utility_functions/measurement_prn.py`, with no QGIS or DB imports so pytest covers it directly:

- `headerNames(line)`: split on whitespace.
  - A first token `#` is dropped. A first token starting with `#` loses the `#`.
  - Each name is normalised (D3).
  - Column 0 is the time, whatever its name.
- `selectableNames(names)`: the names without column 0 and without `order`.
- `readPrn(path)`: returns `(names, data)`.
  - Reads line by line, skipping blank lines and `#` lines. `np.loadtxt` was planned but replaced: its error
    messages don't give the file's line number reliably.
  - `interpolationHours` moves here from `ida_rv.py`, so the worker doesn't import `ida_rv` (which imports the worker).
  - It raises `MeasurementFileError` with the file and the reason in these cases:
    - a non-numeric value (the line number, from numpy's message);
    - a row whose column count differs from the header;
    - no data rows;
    - times that are not strictly increasing, because `np.interp` would give wrong values silently.
- `fileId(path)`: the stem from `os.path.splitext(os.path.basename(path))`. It must be an integer (`str.isdigit`), so
  `12.5.prn` is refused instead of being read as 12 (T6).
- *Alternative:* reuse `feature_boundaries.prnHeader`. Rejected: it keeps `#Time` as a name, and it returns `[]` for a
  numeric first line instead of an error.

### D2: Settings read in the main thread, checks in the worker (T3, T4, T9)

- `importSettings(dlg)` in `ida_rv.py` copies the dialog into a plain dict:
  - `source` and `feature_type`;
  - `variables`: a list of `{name, alias, min, max}` for the checked rows;
  - `dt_s`: `None` when interpolation is off;
  - `delete_all` and `delete_ids`.
- Settings problems are found here and shown at once, before a worker starts:
  - no variable checked;
  - interpolation on without a positive number;
  - an invalid alias (D3).
- The worker gathers every problem into one list before writing:
  - The source path must exist.
  - A directory contributes only its `*.prn` files, matched case-insensitively. Other files and subdirectories are
    ignored. Without any `.prn` file, it is a problem.
  - For each file: `fileId` (D1), `readPrn` (D1), and each selected variable present in that file's header. The
    column is looked up by name in each file, so files may order their columns differently.
  - All IDs are checked against the feature layer in one query: `SELECT id … WHERE id = ANY(%s)`.
  - Existing tables are checked against D4.
- If the list is not empty, the worker ends without writing. The dialog shows the first 20 problems and "… and N more".
- The variable list of the dialog still comes from the first `.prn` file of the source, but the check above makes
  sure every file has the selected variables.

### D3: Normalised names (T8)

- `normaliseName(text)`:
  1. lowercase;
  2. replace each run of characters other than `a-z0-9` by `_`;
  3. strip leading and trailing `_`.

  For example, `T-Sup [°C]` becomes `t_sup_c`.
- The variable column of the dialog shows normalised header names, so the default alias is already valid.
- Editing an alias cell normalises its text when the cell is committed (`itemChanged`, with signals blocked while
  writing back).
- `aliasProblems(variables, feature_type)` refuses:
  - an empty name;
  - a name containing `_m_` (it breaks `getResultVars`);
  - two checked rows with the same name;
  - a table name `<feature>_m_<name>` longer than 63 bytes (PostgreSQL's identifier limit, which would truncate it
    silently).
- *Alternative:* quote names as typed. Rejected in Q2: every reader of the `_m_` tables would change.

### D4: Existing tables with an old column spelling (T8)

- An existing `<feature>_m_<name>` without the column `$<name>` was imported with a mixed-case alias, so the new rows
  can't be written into it.
- With "delete existing data" checked: the table is dropped and re-created in the transaction (D5).
- Otherwise: it is a problem: "Table <t> has the column <c> of an older import; check 'delete existing data' to
  re-create it."
- The check reads `information_schema.columns` in the version schema.

### D5: One transaction on the worker's own connection (T7)

- The worker opens its connection with `dbConnect` and sets `conn.autocommit = False`. `closesOwnConnection` closes
  it.
- For each selected name, in order:
  1. `DROP TABLE` (D4 case) or `CREATE TABLE IF NOT EXISTS`, as today, with the name normalised.
  2. `TRUNCATE` if `delete_all`. Otherwise `DELETE … WHERE fid = ANY(<imported ids>)` if `delete_ids`.
  3. `CREATE INDEX IF NOT EXISTS <table>_fid_time_idx ON … (fid, time)` (T5).
  4. `setval` of the `id` sequence to `max(id)`. Older imports wrote explicit ids without advancing the sequence.
- Then, per file and name: the geometry of the feature, the interpolation as today (`interpolationHours`, `np.interp`,
  `clampValue` before it), and `COPY … (fid, time, geom, "$<name>")`. `id` comes from the sequence, so
  `getMaxIdSchema` is no longer needed.
- `commit` at the end. On any exception: `rollback`, then the error message. The tables are then as before the
  import (G2).
- `TRUNCATE` takes an exclusive lock until the commit. A map layer on the same table waits for the import, which is
  acceptable for a user-started import.

### D6: Background worker and dialog (T9)

- `WorkerImportMeasurements(QRunnable)` in the new `measurement_import.py`, built like `WorkerLoadResults`.
  - Signals: `progress(int)`, `status(str)`, `finished(dict)` and `error(str)`.
  - Progress: checks 0–30 %, then writing per file 30–100 %.
  - `finished` carries either `{'ok': True, 'files': n, 'rows': m}` or `{'ok': False, 'problems': [...]}`.
- `importMeasurementData(dlg, config, plugin_dir)` keeps the version check (spec of `result-ui-fixes`), runs
  `importSettings`, and starts the worker with `startWorkers([worker], dlg.btn_import)`, which disables the button
  until the worker is done.
- `ImportMeasuremntsDialog` gets:
  - a `QProgressBar`;
  - a read-only problem list (`QPlainTextEdit`, hidden until needed);
  - `update_progress`, `update_status` and `update_finished`.
- On success: message bar "N files, M values imported into <tables>", and the dialog closes.
- On problems: they are listed in the dialog, which stays open.
- The base year (`loadNetworkSimData(...)['calc_time_from']`) and the SRID are read in the main thread and passed to
  the worker, so it reads no plugin files.

## Risks / Trade-offs

- [Header layout with `order` in the header but not in the data] → `readPrn` refuses the file because of the column
  count, instead of reading shifted values. The message names the file and both counts.
- [A large file read whole into memory] → `np.loadtxt` holds one file at a time. A year of 1-minute data with 10
  columns is about 40 MB, which is acceptable. Files are processed one by one.
- [One transaction over a very large import holds locks and WAL] → acceptable for an import the user starts. The
  progress bar shows it is running.
- [Normalised names differ from the typed alias] → the dialog shows the normalised name before the import, and the
  closing message lists the table names.
- [Older mixed-case tables stay unreadable to show on map until re-imported] → D4 tells the user how to re-create them.
  Migrating them unasked is a non-goal.

## Migration Plan

- No schema change in `public` and no `upgrade.py` step. The index and the sequence fix are applied per table at the
  next import of that table.
- Rollback: revert the code. Tables created by the new import have the same layout as before, plus an index.

## Open Questions

(none)
