## Context

The feedback list on Districts Modeler 1.1 names four ways project data is lost or corrupted without warning (see
proposal.md). The current code:

- **OSM import** (`osm.py`, `WorkerOSMImport.run`):
  - with "drop" (`checkBoxClearOldFeatures` in `import_osm_dialog.ui`, label key `drop_old_features`) it runs
    `TRUNCATE customers, buildings CASCADE` and/or `TRUNCATE streets CASCADE` in the loaded version;
  - the OSM id is read but never stored, so imported and drawn features cannot be told apart.
- **Project CRS:**
  - `saveProjectConfigSettings` (`ida_ph.py`) calls `updateTableSrid` (`utility_functions/layer_visualization.py`) for
    every version when the SRID text changes;
  - `updateTableSrid` runs `UpdateGeometrySRID` on a fixed list of tables (`geom` only) and on the temp tables, which
    relabels the coordinates without transforming them;
  - the terrain raster (`terrain`, `terrain1`) keeps the CRS of its source file and is not touched.
- **Resource import** (`ida_resources.importResources`):
  - works on the INSERT statements of `export_dict.txt`, unqualified (`INSERT INTO pipes …`) with placeholders such as
    `$pipe_construction_id$`;
  - every entry gets a new id, and `dict_keys` maps old ids to new ones;
  - templates get a new template number and a copy of their folder with the names replaced;
  - pipe series (`pipeSeriesImportSql`) already skip existing names.
- **Template deletion:**
  - the template table dialog (`ida_resources.py`, `saveContent`) deletes all rows and inserts the remaining ones,
    then removes the files of the deleted templates;
  - customers (`customers.template`) and plants (`energy_plants.template`) refer to the template number in each version
    schema, without a foreign key across schemas.

## Goals / Non-Goals

**Goals:**

- G1: the OSM "drop" option says what it deletes and asks before deleting.
- G2: a CRS change keeps the geometries in the right place, or relabels them only when the user says so.
- G3: importing the same resources twice adds nothing; a different entry under an existing name is kept as a copy.
- G4: no template that a version uses can be deleted.

**Non-Goals:**

- Marking OSM features with their OSM id, or skipping OSM features on a re-import (decision T2: the behaviour stays).
- Reassigning the features of a template before its deletion (T5: the user does that by hand).
- Transforming the terrain raster; it carries its own CRS.
- Replacing a local resource with an imported one; a differing entry always comes in as a copy.

## Decisions

### D1: OSM "drop" with its own label and a confirmation (T2)

- The OSM dialog gets the label key `osm_drop_all_features`: "Delete all customers, buildings and streets of the
  version before the import". `drop_old_features` stays for the elevation import, which shares it today.
- `importFromOSM` counts the rows that the TRUNCATE would remove, for the chosen import types only:
  - `customers` and `buildings` with buildings;
  - `streets` with streets.
- `importFromOSM` then asks one question with the counts per table. "No" returns without importing.
- The question goes through a module-level function `confirmDrop(counts)` that tests replace with monkeypatch, because
  the test fixtures refuse modal dialogs.
- *Alternative:* the confirmation in the worker. Rejected: the worker runs in another thread and must not open a dialog.

### D2: CRS change: transform or assign (T3)

- `saveProjectConfigSettings` asks before it writes the new SRID:
  - "Transform the coordinates to EPSG:<new>" (default);
  - "Only assign EPSG:<new>; the coordinates are already in it";
  - "Cancel".
- The question shows the number of features per version. "Cancel" keeps the old SRID in the dialog and in
  `projectConfig.txt`. The question uses the same monkeypatch hook pattern as D1.
- The new SRID is checked first (`SELECT 1 FROM spatial_ref_sys WHERE srid = %s`). An unknown SRID is refused before
  anything changes.
- Transformation: for every version schema and for `temp`, the geometry columns come from `geometry_columns`, not from
  a fixed list, so later tables (statics model, ground collectors, period and result layers) are covered too. Each
  column runs `ALTER TABLE … ALTER COLUMN <col> TYPE geometry(<type>, <new>) USING ST_Transform(<col>, <new>)`, with
  `<type>` from `geometry_columns.type` and the Z/M suffix of `coord_dimension`.
- Assignment: the same column list, with `UpdateGeometrySRID` as today.
- All of it runs in one transaction: an error rolls back every version, and the old SRID stays.
- *Alternative:* keep the fixed table list of `updateTableSrid`. Rejected: tables added since then would keep the old
  SRID next to transformed ones.

### D3: Resource import through a staging schema (T4)

- Entries such as connections have no name, and pipe constructions are only equal together with their layers. So the
  comparison works on rows, not on statement text:
  1. `importResources` creates a temporary schema `resource_import` with the resource tables
     (`CREATE TABLE … (LIKE public.<t> INCLUDING DEFAULTS)` and their own sequences);
  2. it runs the statements there with `SET LOCAL search_path TO resource_import, public`, with the id mapping as
     today;
  3. it compares the staged rows with `public` bottom-up, along the dependencies.
- Comparison, bottom-up:
  1. materials, connections;
  2. connection types (with their connections), connection bundle types (with their types), pipe constructions (with
     their layers);
  3. pipes, pipe bundle types (with their pipes);
  4. templates.
- An entry is "equal" when all its columns except `id` are equal, with its references already mapped to the target's
  ids, and its child rows are equal in order. An equal entry is dropped from staging, and its references point to the
  existing id.
- A named entry (material, pipe construction, pipe, bundle types, templates) whose name exists but whose values differ
  is renamed "<name> (imported)", or "(imported 2)" and so on if that is taken too. An unnamed entry that differs is
  simply added.
- The remaining staged rows move to `public` with new ids; the schema is dropped in a `finally`.
- Templates:
  - "equal" means the same name after the template number, the same connection bundle type after mapping, and the same
    `.idm` with the template name and the connection names masked;
  - an equal template is reused, and its files are not copied;
  - a different one comes in as a copy, as today.
- A summary dialog (no modal in tests: the same hook pattern) lists per table: reused, copied (with the new names),
  added.
- *Alternative:* parse the statement text and compare strings. Rejected: values are formatted differently by the
  exporting project (e.g. `NULL` against `''`), and the child rows of constructions and types would need a parser of
  their own.

### D4: Template deletion refused while in use (T5)

- Before `saveContent` of the template tables deletes anything, it collects the deleted template numbers and counts,
  in every version schema (`getProjectVersionNames`), the rows of `customers` (customer templates) or `energy_plants`
  (plant templates) with that `template`.
- Any use refuses the whole save: a message lists template, version, feature kind and count, and the table stays as it
  was in the dialog. No row is deleted and no file is removed.
- This is the same pattern as the ground collector types (`ground_collectors_dialog.py`).

### D5: QGIS versions

- All of it runs on QGIS 3.44 and 4.2.
- The questions and the summary use `QMessageBox` with the enum names of `utility_functions/compat.py` (Qt5/Qt6
  differ in the scoped enums of the standard buttons). No other Qt difference is touched.

### D6: Upgrade

- No schema change: no table or column is added.
- D3's staging schema exists only during an import.
- D2 changes the geometry columns of existing tables only when the user changes the SRID.

## Risks / Trade-offs

- [A transformation of a large project takes long and locks the version tables] → it runs in one transaction with a
  progress message per version; the dialog says that it may take a while; a test on the test DB measures a small
  project.
- [A geometry outside the area of the new CRS gives `ST_Transform` errors or infinite values] → the transaction rolls
  back and the message names the version and table; nothing is half-transformed.
- [Stored lengths (`lines.length` and the like) no longer match a geometry measured in the new CRS] → lengths are
  metres in either projected CRS and stay as stored; recomputing them is the network build's job, as after any
  geometry edit.
- [D3 changes the import's id mapping, a place where errors only show in a later network build] → e2e tests: import the
  export of the test project twice (no new rows, no new template folders); a changed material comes in as
  "(imported)"; a network built after the import has the same pipes as before.
- [A template is used only in a version whose schema is missing or damaged] → a version schema that cannot be read
  counts as "in use" (refused with that version named), so the guard errs on the safe side.
- [`layer_visualization.py` is being changed by another open change (statics-result-layers)] → D2 touches only
  `updateTableSrid`; the work starts after that change is committed.

## Migration Plan

- Nothing to migrate: no schema change.
- Rollback is reverting the commit; projects stay readable either way.

## Open Questions

(none)
