## Why

The feedback list on Districts Modeler 1.1 names four ways the plugin loses or corrupts project data without warning. All
four are still in the code:

- the OSM import's "drop" option empties all customers, buildings and streets of the version, drawn ones included;
- changing the project's CRS relabels the geometries (`UpdateGeometrySRID`) without transforming them;
- the resource import adds every entry again, so a second import doubles the catalogue;
- a template can be deleted while customers or plants of a version still use it.

## What Changes

- **OSM import, "drop":**
  - the behaviour stays: all customers and buildings (with buildings) and all streets (with streets) of the version are
    deleted;
  - the checkbox of the OSM dialog says so in its own text;
  - before the import starts, a confirmation names the number of features that will be deleted per table.
- **Project CRS:** a changed SRID asks whether to transform the coordinates into the new CRS (default) or only assign it
  (the coordinates are already in it), with the number of features per version. Transforming reprojects every geometry
  table of every version.
- **Resource import:**
  - every imported entry is matched by name and content against the target project;
  - an entry with the same name and the same values is reused: it is not imported, and its dependents point to the
    existing one;
  - an entry with the same name and other values is imported as a copy named "<name> (imported)";
  - a summary lists what was reused, copied and added.
- **Template deletion:** saving the template table refuses to delete a template that a customer or energy plant of any
  version still uses, and lists version, feature kind and count.

## Capabilities

### New Capabilities

- `osm-import`: what the OSM import deletes with "drop" and the confirmation before it.
- `project-crs`: changing the project's coordinate system, with transformation or assignment.
- `resource-import`: importing resources from a file or another project without duplicates.
- `template-deletion`: deleting customer and energy-plant templates only when no version uses them.

### Modified Capabilities

(none)

## Impact

- Code:
  - `osm.py`, `import_osm_dialog.ui` and `districts.py` (`importFromOSM`): label, confirmation;
  - `ida_ph.py` (`saveProjectConfigSettings`) and `utility_functions/layer_visualization.py` (`updateTableSrid`): the
    CRS question and the transformation;
  - `ida_resources.py` (`importResources`, the template table's save): matching, copies, summary, usage check.
- DB: no schema change; the CRS transformation rewrites the geometry columns of existing tables.
- UI texts: new `tr_msg` texts and a new label key for the OSM checkbox (the key `drop_old_features` stays for the
  elevation import), German translations.
- Tests: e2e tests on the test DB for every point; no IDA Districts needed.
