## ADDED Requirements

### Requirement: Defaults need a loaded version
The defaults dialogs of lines, customers and energy plants SHALL open only when a version is loaded. Without a loaded version they SHALL show a message asking to load a version and open nothing.

#### Scenario: No version loaded
- **WHEN** a project is connected but no version is loaded and the customer defaults are opened
- **THEN** the message "Please load a project version!" appears and no dialog opens

#### Scenario: Version loaded
- **WHEN** a version is loaded and the line defaults are opened
- **THEN** the dialog opens with the defaults of that version's `lines` table
