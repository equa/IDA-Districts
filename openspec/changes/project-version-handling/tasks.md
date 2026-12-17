## 1. Version names and defaults (D1, D2)

- [ ] 1.1 `treeItem_rename` and `treeItem_saveAs`: `checkString` before `checkIfVersionIsNew`; description-only rename stays possible
- [ ] 1.2 `show_DefaultsLinesDialog`, `…CustomersDialog`, `…PlantsDialog`: refuse without `config['versionName']` with the existing message `no_version_loaded`
- [ ] 1.3 Tests: rename and save as with an invalid name change nothing (fakes, as test_version_rename.py); description-only rename; the three defaults refuse without a version

## 2. Project import (D3)

- [ ] 2.1 Name dialog beside `ProjectSaveAsDialog`: default from the ZIP's `DB_info.txt` (read without extracting), else the ZIP stem; checks `checkString`, `checkDBName` and the folder
- [ ] 2.2 `WorkerImportProject`: argument `target_name`; SQL file by DB_info's name or the only top-level `*.sql`; database and folder under `target_name`; `DB_info.txt` rewritten; an existing folder fails before the database is created
- [ ] 2.3 Tests (e2e): import under the default name; a second copy under another name; a renamed ZIP; refusal on a folder without database and on an invalid name

## 3. Create project (D4)

- [ ] 3.1 `NewProjectDlg`: remove the four checkboxes, `group_box_autsave` and `update_checkbox_dbDefaultValues`; `createNewProject` with the fixed filters
- [ ] 3.2 Tests (e2e): the dialog has no checkbox; a project from a sample has no result tables, no `.prn` and no invoked folders

## 4. Inheritance (D5, D6)

- [ ] 4.1 `SQL_scripts.txt`: `my_trigger_update_function` updates only where the descendant has the old value (`<c>::text IS NOT DISTINCT FROM <old>`, raw old value); failures into `public.inheritance_errors`; the table in `SQL_scripts.txt`
- [ ] 4.2 `upgrade.py` (`upgradeProjectDB`): replace the update function from `SQL_scripts.txt`, create `public.inheritance_errors` if missing
- [ ] 4.3 One check function that reads unshown rows of `inheritance_errors`, warns with count and first message, marks them shown; called after `afterCommitChanges` of the version layers and after the plugin's own edits
- [ ] 4.4 Tests (e2e): p → c → g with an inherited and a kept value (numeric, text, NULL, geometry); insert reaching g; a failing column reported while the others are written; upgrade of a project with the old function

## 5. Translations and documentation

- [ ] 5.1 New `tr_msg` texts (import name, refusals, inheritance warning) and the version-handling text with German translations; de and en compiled
- [ ] 5.2 README.md and CLAUDE.md: import name, content of a new project, inheritance rule and `inheritance_errors`
- [ ] 5.3 Note for the XWiki maintainer (Getting started: load options removed, version handling as in D5), recorded in this change's proposal Impact and sent to the user

## 6. Validation

- [ ] 6.1 Local validation: from districts/, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including test_static_mypy.py and test_messages.py
- [ ] 6.2 CI: commit, push to dev and watch the plugin-tests run (`gh run watch`) until both QGIS jobs (4.2 and 3.44, manual run) pass
