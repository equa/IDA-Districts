## ADDED Requirements

### Requirement: Name rules for every version name
Creating, renaming and saving a version under a new name SHALL check the name rules (`checkString`: not empty, starting with a letter, no upper case, no white space, no special characters) before any schema, row or folder changes. A refused name SHALL leave the dialog open with the rule's message. Renaming to the version's current name to change only its description SHALL stay possible.

#### Scenario: Rename with an upper case
- **WHEN** version "v1" is renamed to "Variant A"
- **THEN** the rename is refused with the name-rule message, and schema, row and folder are still named "v1"

#### Scenario: Save as with a special character
- **WHEN** version "v1" is saved as "v1-copy"
- **THEN** no schema, row or folder "v1-copy" is created

#### Scenario: Description only
- **WHEN** version "v1" is renamed to "v1" with a new description
- **THEN** only the description changes
