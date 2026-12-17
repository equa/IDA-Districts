## 1. OSM drop (D1)

- [ ] 1.1 `import_osm_dialog.ui`: label key `osm_drop_all_features` for the drop checkbox; `drop_old_features` stays for the elevation import
- [ ] 1.2 `districts.importFromOSM`: count the rows of the chosen import types, ask through `confirmDrop(counts)`, return on "No"
- [ ] 1.3 Tests (e2e): label of the OSM dialog; declined keeps customers and buildings and starts no import; accepted deletes them; streets only names only streets; no question without drop

## 2. Project CRS (D2)

- [ ] 2.1 `saveProjectConfigSettings`: refuse an SRID missing from `spatial_ref_sys`; ask transform / assign / cancel with the features per version (hook as in 1.2); cancel keeps the old SRID
- [ ] 2.2 `updateTableSrid`: columns from `geometry_columns` for every version and `temp`; transform with `ALTER COLUMN … TYPE geometry(<type>,<srid>) USING ST_Transform`, assign with `UpdateGeometrySRID`; one transaction, rollback with version and table named
- [ ] 2.3 Tests (e2e): a point transformed 2056 → 21781 within 1 m with its type kept; assign keeps the coordinates; cancel and an unknown SRID change nothing; a table beyond the old list transformed; a failing table rolls back all versions

## 3. Resource import (D3)

- [ ] 3.1 Staging schema `resource_import` (tables `LIKE public.<t> INCLUDING DEFAULTS`, own sequences), statements run with `SET LOCAL search_path`, schema dropped in `finally`
- [ ] 3.2 Bottom-up comparison with the target (values without id, references mapped, child rows in order); equal entries dropped and their references mapped to the existing ids
- [ ] 3.3 Copies "<name> (imported)" / "(imported <n>)" for named entries that differ; move of the remaining rows to `public` with new ids
- [ ] 3.4 Templates: equal by name, connection bundle type and masked `.idm`; equal ones reused without copying files, others copied as today
- [ ] 3.5 Summary per table (reused, copied with names, added) through a hook as in 1.2
- [ ] 3.6 Tests (e2e): importing twice adds no row and no template folder; a changed material comes in as "(imported)", a third as "(imported 2)"; a pipe on an equal construction gets the existing id; a failing import leaves the tables and no staging schema; a network build after the import has the same pipes

## 4. Template deletion (D4)

- [ ] 4.1 `saveContent` of the template tables: before deleting, count the uses of each deleted template in every version (`customers` or `energy_plants`); refuse with template, version, kind and count; an unreadable schema counts as a use
- [ ] 4.2 Tests (e2e): a template used in a version that is not loaded is refused and keeps its row and folder; an unused template is deleted with its files

## 5. Translations and documentation

- [ ] 5.1 Every new text with `tr_msg` (questions, refusals, summary) and the label key with German translations; de and en compiled
- [ ] 5.2 README.md and CLAUDE.md: OSM drop confirmation, CRS transform or assign, the import's reuse and copies, the template guard

## 6. Validation

- [ ] 6.1 Local validation: from districts/, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including test_static_mypy.py and test_messages.py
- [ ] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs (4.2 and 3.44, manual run) pass
