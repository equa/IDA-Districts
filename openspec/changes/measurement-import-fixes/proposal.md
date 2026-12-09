## Why

The `.prn` measurement import (import tab, button "Import measurements") writes wrong data or loses data without notice:

- It reads the *i*-th selected variable from data column *i*+2. That is right only for a header `# time order a b`. With
  `# time a b` it stores the neighbouring column's values or crashes. With `#Time a b` it offers `#time` as a variable.
- The connection commits every statement immediately. "Delete existing data" truncates the tables before the
  interpolation step and the files are checked, so a bad step or a bad file leaves the tables empty.
- Blank lines, files without data rows, non-`.prn` files in a directory and an empty directory end in a traceback.
- An alias with uppercase letters creates a lowercase table but a mixed-case column. The delete options then never find
  the table, so re-imports duplicate the rows. An alias with spaces or `-` breaks the SQL.
- The import runs in the main thread. QGIS freezes during a large import, and the dialog closes without a message.

## What Changes

- Variables are read by their position in the header. A leading `#` (alone or in front of the first name) is dropped.
  The first column is the time. A column named `order` (any case) is never offered.
- Every file and every setting is checked before anything is written. All problems are listed together, and nothing is
  written while any problem remains.
- A directory import takes only its `.prn` files. Every file must contain the selected variables. The times of a file
  must increase.
- All deletes and inserts of one import run in one transaction (all or nothing).
- Variable names and aliases are normalised to lowercase `a-z`, `0-9` and `_`, and the dialog shows the result. Empty,
  duplicate or too long names and names containing `_m_` are refused.
- An existing measurement table whose value column has a different spelling is dropped and re-created when "delete
  existing data" is checked. Otherwise the import refuses with the table's name.
- The measurement tables get an index on `(fid, time)`.
- The import runs as a background worker with its own connection and a progress bar. It ends with a message giving the
  number of files and rows imported, or listing the problems found. The dialog stays open after a failure.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `measurement-import`: added by the change `result-ui-fixes` (not yet archived). This change adds requirements for
  the column mapping, the checks before writing, the all-or-nothing write, the normalised names, the index and the
  background run with its closing message.

## Impact

- Code: `ida_rv.py` (`dataSourceDialog`, `getSourceVars`, `checkImportData`, `importMeasurementData`,
  `copy_string_iterator_mData`), `ida_rv_dialog.py` (`ImportMeasuremntsDialog`: progress bar, problem list, alias
  normalisation), `districts.py` (`showImportMeasurements`). New pure module
  `utility_functions/measurement_prn.py` and worker `measurement_import.py`.
- Database: version tables `<feature>_m_<name>` get an index, created at the next import. Existing tables with a
  mixed-case column are re-created only on request. No change to `upgrade.py`.
- Readers of the `_m_` tables (`getResultVars`, show on map, plots) are unchanged.
- New user messages, with German translations.
