## ADDED Requirements

### Requirement: Transform or assign on a CRS change
When the project's SRID is changed, the plugin SHALL ask whether to transform the coordinates to the new CRS (the default) or only assign the new CRS, showing the number of features per version, or to cancel. Cancelling SHALL keep the old SRID in the dialog, in `projectConfig.txt` and in every geometry column.

#### Scenario: Cancel
- **WHEN** the SRID is changed from 2056 to 4326 and the question is cancelled
- **THEN** `projectConfig.txt` and all geometry columns keep SRID 2056 and no coordinate changes

#### Scenario: Unknown SRID
- **WHEN** an SRID that is not in `spatial_ref_sys` is entered
- **THEN** it is refused with a message before the question, and nothing changes

### Requirement: Transformation of all geometry columns
Transforming SHALL reproject every geometry column listed in `geometry_columns` for every version schema and for `temp` to the new SRID, keeping each column's geometry type and Z/M dimension, in one transaction. An error SHALL roll back all versions and keep the old SRID, with a message naming the version and table. The terrain raster SHALL NOT be changed.

#### Scenario: Point transformed
- **WHEN** a customer at E 2600000, N 1200000 in EPSG:2056 is transformed to EPSG:21781
- **THEN** the customer is at E 600000, N 200000 within 1 m, and the column `customers.geom` has SRID 21781 and its type unchanged

#### Scenario: Tables beyond the fixed list
- **WHEN** a version has a geometry table that the old fixed table list did not name (e.g. a statics model table)
- **THEN** that table's geometries are transformed too

#### Scenario: Failure rolls back
- **WHEN** the transformation of one table in the second version fails
- **THEN** the first version is unchanged as well and the project keeps its old SRID

### Requirement: Assignment without transformation
Assigning SHALL set the new SRID on every geometry column listed in `geometry_columns` for every version schema and for `temp`, leaving the coordinate values unchanged.

#### Scenario: Coordinates kept
- **WHEN** a customer at x 2600000, y 1200000 is assigned EPSG:21781
- **THEN** its coordinates are still 2600000, 1200000 and the column has SRID 21781
