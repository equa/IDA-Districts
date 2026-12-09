## Context

The feedback list on Districts Modeler 1.1 names five gaps in project and version handling (see proposal.md). The
current code:

- **Version names:**
  - creating a version checks `checkString` (`treeItem_add`, `addBaseVersion`);
  - rename (`treeItem_rename`) and "Save as" (`treeItem_saveAs`) only check that the name is new; the name goes
    straight into `ALTER SCHEMA … RENAME`, `copy_schema` and the folder name;
  - `checkString` shows its own message.
- **Defaults dialogs:** `show_DefaultsLinesDialog`, `…CustomersDialog` and `…PlantsDialog` (`districts.py`) check only
  `self.conn`. The defaults are column DEFAULTs in the loaded version's schema.
- **Project import:**
  - `importProject` (`districts.py`) passes `project_name=False` to `WorkerImportProject`;
  - the folder is named after the ZIP stem, the database after `DB_info.txt`'s `projectName`, and the SQL file inside
    the ZIP is looked up as `<ZIP stem>.sql`;
  - the export writes all three with the same name, so a renamed ZIP finds no SQL file, and a folder of that name is
    reused (`makedirs(exist_ok=True)`);
  - the clash check covers only the database name.
- **Create project:**
  - `NewProjectDlg` builds four load-option checkboxes that are not added to the layout (hidden since `8235588`,
    2026-05-07);
  - `createNewProject` reads them, so they are always unchecked: no DB results, no `.prn`, no invoked folders.
- **Inheritance:**
  - `insertDBTriggers` creates insert, update, delete and truncate triggers on the loaded version's tables;
  - their functions (`SQL_scripts.txt`, created when a project is created or imported) forward each change to all
    descendants from `get_version_hierarchy`, matched by `id`;
  - the update function writes the parent's new value unconditionally and swallows errors with `RAISE NOTICE`.

## Goals / Non-Goals

**Goals:**

- G1: no way of naming a version bypasses the name rules.
- G2: an imported project's folder and database always have the same name, chosen by the user and checked before
  anything is created.
- G3: "Create project" shows no option that does nothing, and the documentation says what a new project contains.
- G4: a value changed in a child version survives a later change of the same value in its parent.
- G5: a forward that fails is visible.

**Non-Goals:**

- Inheritance from a child back to its parent, or triggers on versions other than the loaded one.
- Protecting a child's deleted or inserted features from the parent's deletes and inserts (they are forwarded as
  today).
- Editing the XWiki page from this repository.
- Renaming an existing project.

## Decisions

### D1: Name rules for rename and "Save as" (T6)

- `treeItem_rename` and `treeItem_saveAs` call `checkString(versionName)` before `checkIfVersionIsNew`, as
  `treeItem_add` does.
- A refused name returns before any SQL; the dialog stays open, and `checkString`'s own message tells the user why.
- In the rename, keeping the current name to edit only the description stays possible: the current name passed the
  rules when it was given.

### D2: Defaults dialogs need a loaded version (T7)

- The three `show_Defaults*Dialog` methods check `self.config['versionName']` after `self.conn`, as `showOpenModel`
  does. Without a loaded version they show the existing message `no_version_loaded` ("Please load a project version!") and open nothing.

### D3: Project import under a chosen name (T8)

- `importProject`:
  1. after the file choice, reads `DB_info.txt` from the ZIP (`zipfile`, without extracting);
  2. opens a name dialog (a small class beside `ProjectSaveAsDialog`) with that name as the default;
  3. on OK checks `checkString`, `checkDBName` and that `pathProjects/<name>` does not exist; a refusal keeps the
     dialog open;
  4. passes the name to the worker in a new argument `target_name`.
- `project_name` keeps its meaning: creation from a sample (`db_tables.sql`, `db_results.sql`).
- `WorkerImportProject` with `target_name`:
  - extracts as today;
  - looks for the SQL file as `<DB_info name>.sql`, else the only `*.sql` at the top level of the ZIP;
  - creates the database and the folder `pathProjects/<target_name>`, and rewrites `DB_info.txt` there with
    `{'projectName': target_name}`;
  - an existing folder is never merged: the worker checks it again and fails before creating the database.
- A ZIP without `DB_info.txt` proposes the ZIP stem.
- *Alternative:* rename the database after the import (`ALTER DATABASE … RENAME`). Rejected: it needs a second
  connection without the open one, and a failure in between leaves a half-named project.

### D4: Create project without load options (T9)

- The four checkboxes, `group_box_autsave` and `update_checkbox_dbDefaultValues` are removed from `NewProjectDlg`.
- `createNewProject` passes the fixed filters of today: `no_db_results=True`, `filter_extensions=['.prn']`,
  `filter_folders=['invoked_customers','invoked_energy_plants']`.
- README says what a new project contains. A task notes the Getting started update (load options gone, version
  handling as in D5) for the XWiki maintainer.

### D5: Inheritance keeps a child's own values (T10)

- In `my_trigger_update_function`, the UPDATE forwarded to a descendant writes a column only where the descendant
  still holds the parent's old value:
  `UPDATE "<v>".<t> SET <c> = <new> WHERE id = <id> AND <c>::text IS NOT DISTINCT FROM <old>`.
  - The comparison uses the raw old value before the quoting step that today turns NULL into a quote.
  - Geometry compares as its text (EWKB hex), the same form the function reads.
- Over a chain parent → child → grandchild each descendant is checked on its own: a grandchild that inherited its
  child's own value keeps it, because that value is not the parent's old value.
- Failures:
  - the `EXCEPTION` branch inserts a row into a new table `public.inheritance_errors` (time, source version, target
    version, table, id, column, message);
  - after a layer's edits are committed (`QgsVectorLayer.afterCommitChanges`, connected where the version layers are
    loaded), the plugin reads the new rows, shows one warning with their count and the first message, and marks them
    as shown;
  - a table rather than `RAISE WARNING`, because QGIS's own connection runs the edits and its notices do not reach the
    plugin.
- Insert, delete and truncate stay as they are.
- *Alternatives:*
  - a per-project switch for forwarding (T10 option c): rejected, it does not fix the overwrite;
  - compare with `IS NOT DISTINCT FROM` on the typed column: rejected, the function only has text values in hand, and
    casting each type adds a failure path per type.

### D6: Upgrade

- `upgradeProjectDB` (`upgrade.py`):
  - runs the update function block of `SQL_scripts.txt` again (`CREATE OR REPLACE FUNCTION`);
  - creates `public.inheritance_errors` if it is missing.
- New and imported projects get both from `SQL_scripts.txt`, which holds the new function and the table.
- The triggers themselves are unchanged and are recreated at every version load.

### D7: QGIS versions

- All of it runs on QGIS 3.44 and 4.2.
- `afterCommitChanges` exists in both.
- The name dialog uses the widgets of `ProjectSaveAsDialog` (no Qt5/Qt6 difference beyond the enums of
  `utility_functions/compat.py`).

## Risks / Trade-offs

- [Text comparison of floats differs from the stored text (e.g. `1.0` against `1`)] → both sides are the column's own
  text output (`$1.%I` of OLD and `%I::text` of the row), so equal stored values give equal text; a test covers
  numeric, text, NULL and geometry columns.
- [A child that set a value equal to the parent's old value by chance is updated] → that is the meaning of "inherited
  unless changed": the value is indistinguishable from an inherited one; documented.
- [`afterCommitChanges` is not fired for edits made by plugin code through psycopg2 (e.g. sizing results)] → those
  edits run on the plugin's own cursor; after them the same check reads `inheritance_errors`; the check is one
  function, called from both places.
- [Removing the load options removes a way to take over a sample's results] → it was not reachable since May either;
  the project import of an exported sample keeps that way open.
- [Import dialog reads `DB_info.txt` from a ZIP of an older plugin version without it] → the ZIP stem is the fallback
  name, as today.

## Migration Plan

- `upgrade.py` replaces the update trigger function and creates `public.inheritance_errors` in existing projects at
  the next version load.
- Rollback: reverting the commit and loading a version brings the old function back only for new projects. An
  upgraded project keeps the new function, which is compatible: it writes less, never more.

## Open Questions

(none)
