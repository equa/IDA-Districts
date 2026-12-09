## ADDED Requirements

### Requirement: OSM drop names what it deletes
The OSM import dialog SHALL label its "drop" option with its own text, which says that all customers, buildings and streets of the version are deleted before the import. The elevation import SHALL keep its own label.

#### Scenario: Label of the OSM dialog
- **WHEN** the OSM import dialog opens
- **THEN** the drop checkbox reads "Delete all customers, buildings and streets of the version before the import" and the elevation import's checkbox keeps "Drop old features"

### Requirement: Confirmation before the OSM drop
With "drop" checked, the OSM import SHALL ask before it starts, naming the number of rows that will be deleted in each table of the chosen import types: `customers` and `buildings` for buildings, `streets` for streets. Declining SHALL leave the version unchanged and start no import. Accepting SHALL delete those tables' rows as before and import.

#### Scenario: Declined
- **WHEN** a version has 12 customers and 30 buildings, buildings are chosen with "drop", and the question is declined
- **THEN** the question named 12 customers and 30 buildings, no import starts, and the version still has 12 customers and 30 buildings

#### Scenario: Accepted
- **WHEN** the same import is accepted
- **THEN** the version's customers and buildings are deleted and replaced by the imported ones

#### Scenario: Streets only
- **WHEN** only streets are chosen with "drop"
- **THEN** the question names only the number of streets, and customers and buildings stay

#### Scenario: Without drop
- **WHEN** "drop" is not checked
- **THEN** no question is asked and the imported features are added to the existing ones
