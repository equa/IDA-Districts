## ADDED Requirements

### Requirement: Equal entries are reused
The resource import SHALL compare every imported entry with the target project's entries: materials, connections, connection types, connection bundle types, pipe constructions, pipes, pipe bundle types, customer templates and energy-plant templates. An entry SHALL be equal when all its values except its id are equal, with its references mapped to the target's ids, and its child rows (layers of a construction, connections of a type, types of a bundle type, pipes of a bundle type) are equal in order. A template SHALL be equal when its name after the template number, its connection bundle type and its `.idm` file (with the template name and the connection names masked) are equal. An equal entry SHALL NOT be imported, and the imported entries that refer to it SHALL refer to the existing one; an equal template's files SHALL NOT be copied.

#### Scenario: Import twice
- **WHEN** the resources exported from a project are imported twice into another project
- **THEN** the second import adds no row to any resource table and no template folder

#### Scenario: Dependent on an existing entry
- **WHEN** an imported pipe refers to a pipe construction that is equal to an existing one
- **THEN** the pipe is imported with the existing construction's id

### Requirement: Differing entries with an existing name are copies
A named entry (material, pipe construction, pipe, connection bundle type, pipe bundle type, template) whose name exists in the target but whose values differ SHALL be imported under the name "<name> (imported)", or "<name> (imported <n>)" with the smallest free n ≥ 2. The existing entry SHALL stay unchanged. An unnamed entry that differs from every existing one SHALL be added.

#### Scenario: Changed material
- **WHEN** a material "Steel" with another conductivity is imported into a project that has "Steel"
- **THEN** the project has "Steel" unchanged and "Steel (imported)" with the imported conductivity

#### Scenario: Name of the copy taken
- **WHEN** "Steel" and "Steel (imported)" exist and a third differing "Steel" is imported
- **THEN** it is named "Steel (imported 2)"

### Requirement: Import summary
After an import the plugin SHALL show per resource table the number of reused, copied and added entries, with the names of the copies.

#### Scenario: Summary of a second import
- **WHEN** a second import reuses all entries
- **THEN** the summary shows only reused entries, none copied and none added

### Requirement: Import without residue
The import SHALL stage the entries outside the project's resource tables and SHALL leave no staging data behind, also when it fails; a failed import SHALL leave the resource tables as they were.

#### Scenario: Failure
- **WHEN** an import fails while comparing
- **THEN** the resource tables are unchanged and no staging schema is left
