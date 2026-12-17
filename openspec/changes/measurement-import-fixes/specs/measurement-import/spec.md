## ADDED Requirements

### Requirement: Variables are read by their header column
The measurement import SHALL read each selected variable from the data column at the position of its name in the file's header line.
A first header token `#` SHALL be dropped, and a first token starting with `#` SHALL lose the `#`.
The first column SHALL be the time in hours since 1 January of the simulated year.
The time column and a column named `order` (in any case) SHALL NOT be offered as variables.
A file SHALL be refused when its data rows have a different number of columns than its header.

#### Scenario: Header without an order column
- **WHEN** a file with the header `# time a b` and the row `0.0 1.0 2.0` is imported with `a` and `b` selected
- **THEN** `a` is stored with the value 1.0 and `b` with the value 2.0

#### Scenario: Hash joined to the time name
- **WHEN** a file with the header `#Time TAir RelHum` is selected
- **THEN** the variables offered are `tair` and `relhum`, and neither `#time` nor `time` is offered

#### Scenario: Header with an order column
- **WHEN** a file with the header `# time order a b` and the row `0.0 0 1.0 2.0` is imported with `a` selected
- **THEN** `a` is stored with the value 1.0, and `order` is not offered as a variable

#### Scenario: Columns in a different order per file
- **WHEN** a directory holds `1.prn` with the header `# time a b` and `2.prn` with the header `# time b a`, and `a` is imported
- **THEN** each file's `a` values come from that file's `a` column

#### Scenario: Header and rows disagree
- **WHEN** a file has the header `# time order a b` and rows of three columns
- **THEN** the file is refused with a message naming the file and both column counts

### Requirement: Every input is checked before anything is written
The import SHALL check every file and setting before it writes to the database, and SHALL write nothing while any problem remains.
It SHALL list all problems found in one message, never a Python traceback.
The checks SHALL cover these cases:
- the source exists;
- a directory holds at least one `.prn` file;
- each file name is an integer ID present in the selected feature layer;
- each file has a header and at least one numeric data row;
- blank lines are skipped;
- the times of each file strictly increase;
- each file contains every selected variable;
- at least one variable is selected;
- an interpolation step, when interpolation is on, is a positive number.

A directory import SHALL take only its files ending in `.prn` (any case) and SHALL ignore other files and subdirectories.

#### Scenario: Bad interpolation step with delete existing data
- **WHEN** "delete existing data" is checked, interpolation is on with an empty step, and the import is started
- **THEN** a message asks for a positive interpolation step, and the existing measurement tables keep all their rows

#### Scenario: One bad file in a directory
- **WHEN** a directory holds `1.prn` (valid) and `2.prn` with a non-numeric value on line 5
- **THEN** a message names `2.prn` and line 5, and no rows of `1.prn` are written

#### Scenario: Several problems
- **WHEN** a directory holds a file `abc.prn` and a file `99.prn` whose ID is not in the layer
- **THEN** one message lists both problems

#### Scenario: Other files in the directory
- **WHEN** a directory holds `1.prn`, `readme.txt` and a subdirectory
- **THEN** only `1.prn` is imported and no problem is reported for the others

#### Scenario: Empty directory or no data rows
- **WHEN** the source is a directory without `.prn` files, or a file with a header and only blank lines
- **THEN** a message names the directory or the file, and no traceback appears

#### Scenario: Times not increasing
- **WHEN** a file holds the times 0, 1, 1, 2
- **THEN** the file is refused with a message naming it

### Requirement: An import is all or nothing
The deletes, table changes and inserts of one import SHALL run in one database transaction on a connection of their own.
If any step fails, the transaction SHALL be rolled back and the version's tables SHALL be as before the import.

#### Scenario: Write error during the import
- **WHEN** "delete existing data" is checked and the insert of the second of two files fails
- **THEN** the existing rows of the table are kept and no row of the first file remains

#### Scenario: Successful import
- **WHEN** two valid files are imported
- **THEN** the rows of both files are committed together

### Requirement: Measurement table names are normalised
The import SHALL normalise every variable name and alias in three steps:
1. lowercase it;
2. replace each run of characters other than `a-z` and `0-9` by `_`;
3. strip leading and trailing `_`.

The dialog SHALL show the normalised names in the variable column and in an edited alias cell.
Table `<feature>_m_<name>` and column `$<name>` SHALL use the normalised name.
The import SHALL refuse a selection in these cases:
- an empty name;
- a name containing `_m_`;
- two selected rows with the same name;
- a table name longer than 63 bytes.

#### Scenario: Alias with uppercase and special characters
- **WHEN** the alias `T-Sup [°C]` is entered for a customer variable
- **THEN** the cell shows `t_sup_c`, and the data is written to table `customer_m_t_sup_c`, column `$t_sup_c`

#### Scenario: Duplicate names
- **WHEN** two selected variables get the aliases `T Sup` and `t-sup`
- **THEN** the import is refused with a message naming `t_sup`

#### Scenario: Re-import with delete existing data
- **WHEN** a file is imported twice into the same normalised name with "delete existing data" checked
- **THEN** the table holds the rows of the second import only

### Requirement: Tables of an older column spelling
An existing measurement table without the column `$<name>` SHALL be dropped and re-created within the import's transaction when "delete existing data" is checked.
Without that option, the import SHALL refuse with a message naming the table.

#### Scenario: Mixed-case column of an older import
- **WHEN** table `customer_m_tsup` exists with the column `$Tsup`, `tsup` is imported, and "delete existing data" is checked
- **THEN** the table is re-created with the column `$tsup` and holds the new rows

#### Scenario: Older table without delete existing data
- **WHEN** the same table exists and "delete existing data" is not checked
- **THEN** a message names `customer_m_tsup` and says to check "delete existing data", and nothing is written

### Requirement: Measurement tables are indexed
Each measurement table that an import writes to SHALL have an index on `(fid, time)`.
New rows SHALL take their `id` from the table's sequence, set past the highest existing `id` first.

#### Scenario: Import into an older table
- **WHEN** a table created by an older import (no index, ids written without the sequence) receives new rows
- **THEN** it has an index on `(fid, time)` and the new ids follow the highest existing id

### Requirement: The import runs in the background
The import SHALL run in a background worker, so QGIS stays responsive.
While it runs, the dialog SHALL show its progress and the import button SHALL be disabled.
On success, a message SHALL give the number of files and values imported and the table names, and the dialog SHALL close.
On problems or an error, the dialog SHALL stay open and list them.

#### Scenario: Successful run
- **WHEN** a valid directory of three files is imported
- **THEN** the progress bar runs to 100 %, the message reports three files with their value count, and the dialog closes

#### Scenario: Run with problems
- **WHEN** a file of the directory is refused
- **THEN** the dialog stays open, lists the problem, and the import button is enabled again
