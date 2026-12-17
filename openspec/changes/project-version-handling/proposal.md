## Why

The feedback list on Districts Modeler 1.1 names five gaps in project and version handling that are still in the code:

- version names that break the name rules can be given by renaming or "Save as";
- an imported project can end up with a folder and a database of different names, which the plugin then cannot
  connect;
- "Create project" has load options that are hidden in the dialog, but described in the Getting started page;
- the defaults dialogs open without a loaded version;
- inheritance between versions silently overwrites values a child version changed on purpose.

## What Changes

- **Version names:** version rename and version "Save as" check the name rules (`checkString`) like creating a version.
- **Defaults dialogs:** the defaults of lines, customers and plants refuse to open without a loaded version.
- **Project import:**
  - the import asks for the project name, with DB_info's name as the default;
  - the folder and the database both get that name, and `DB_info.txt` of the new folder is rewritten with it;
  - the name rules and a clash check for both the database and the folder run before anything is created;
  - the SQL file inside the ZIP is found by DB_info's name, so a renamed ZIP still imports.
- **Create project:**
  - **BREAKING** (UI only): the hidden load options are removed: database results, `.prn` results, invoked features,
    and the always disabled "DB default values";
  - a new project is always created without results, as it is today.
- **Inheritance:**
  - an update forwarded to a descendant version writes a column only where the descendant still has the parent's old
    value, so a value changed in the child is kept;
  - insert, delete and truncate are forwarded as before;
  - a forward that fails is reported as a warning instead of being dropped as a database notice;
  - the version-handling text, the README and the Getting started page describe this.

## Capabilities

### New Capabilities

- `version-naming`: the name rules for every way a version gets a name (create, rename, save as).
- `project-import`: the name of an imported project, its folder and database, clash checks.
- `project-creation`: what a project created from a sample contains.
- `version-inheritance`: which changes reach the descendant versions, and how a child's own values are kept.
- `feature-defaults`: the defaults dialogs need a loaded version.

### Modified Capabilities

(none)

## Impact

- Code:
  - `ida_ph.py` (`treeItem_rename`, `treeItem_saveAs`, `createNewProject`);
  - `ida_ph_dialog.py` (`NewProjectDlg`, a name dialog for the import);
  - `districts.py` (`importProject`, `show_Defaults*Dialog`);
  - `utility_functions/workers.py` (`WorkerImportProject`);
  - `SQL_scripts.txt` (update trigger function).
- DB: the trigger function `my_trigger_update_function` changes. `upgrade.py` replaces it in existing projects; no
  table changes.
- UI texts: new `tr_msg` texts (import name, refusals, inheritance warning), the changed version-handling text, German
  translations.
- Outside the repo: the Getting started page on the XWiki (load options, version handling) needs an update by whoever
  maintains it.
- Tests: unit tests for names and defaults, e2e tests for import, creation and inheritance; no IDA Districts needed.
