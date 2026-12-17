## ADDED Requirements

### Requirement: Measurement import needs a loaded version
The `.prn` measurement import SHALL run only when a version is loaded. Without a loaded version it SHALL show the message "Please load a project version!" and SHALL neither query nor write any table.

#### Scenario: No version loaded
- **WHEN** a project is connected without a loaded version and a `.prn` file is imported
- **THEN** the message "Please load a project version!" appears and no SQL is run

#### Scenario: Version loaded
- **WHEN** a version is loaded and a valid `.prn` file named after a customer id is imported
- **THEN** the import runs as before
