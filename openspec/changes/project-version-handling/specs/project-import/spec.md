## ADDED Requirements

### Requirement: Chosen name for an imported project
Importing a project ZIP SHALL ask for the project name, proposing the `projectName` of the ZIP's `DB_info.txt`, or the ZIP's file name without it. The project's database and its folder under `pathProjects` SHALL both get the chosen name, and the `DB_info.txt` of the new folder SHALL contain it.

#### Scenario: Default name
- **WHEN** a ZIP whose `DB_info.txt` names "district_a" is imported with the proposed name
- **THEN** the database "district_a" and the folder `pathProjects\district_a` exist and the project loads

#### Scenario: Second copy
- **WHEN** the same ZIP is imported again under the name "district_a_copy"
- **THEN** the database and the folder "district_a_copy" exist next to "district_a", and its `DB_info.txt` names "district_a_copy"

#### Scenario: Renamed ZIP
- **WHEN** the ZIP exported as "district_a.zip" is renamed to "backup.zip" and imported with the proposed name
- **THEN** the name "district_a" is proposed and the project's tables are imported

### Requirement: Checks before an import
Before anything is created, the import SHALL check the chosen name against the name rules and refuse it when a database or a folder of that name already exists. A refusal SHALL keep the name dialog open and create nothing. An existing folder SHALL never be merged with the imported files.

#### Scenario: Folder exists without a database
- **WHEN** the folder `pathProjects\district_b` exists but no database "district_b", and "district_b" is chosen
- **THEN** the import is refused naming the folder, and no database is created

#### Scenario: Invalid name
- **WHEN** "District B" is chosen
- **THEN** the import is refused with the name-rule message
