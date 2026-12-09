## ADDED Requirements

### Requirement: Templates in use are not deleted
Saving the customer or energy-plant template table SHALL refuse to delete a template that a customer (customer templates) or an energy plant (energy-plant templates) of any version of the project uses. The refusal SHALL list template, version, feature kind and count, SHALL delete no row and no file, and SHALL keep the dialog's table as it was. A version schema that cannot be read SHALL count as using the template.

#### Scenario: Used in another version
- **WHEN** customer template 3 is deleted in the dialog while version "v2" (not loaded) has 5 customers with template 3, and the table is saved
- **THEN** the save is refused with "3, v2, customers, 5", template 3 stays in the table and its folder stays

#### Scenario: Unused template
- **WHEN** a template that no version uses is deleted and the table is saved
- **THEN** its row and its files are deleted as before
