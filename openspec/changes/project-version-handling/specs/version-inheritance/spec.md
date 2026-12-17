## ADDED Requirements

### Requirement: Changes reach all descendants
Inserts, deletes, truncates and updates in a table of the loaded version SHALL be forwarded to the same table of every descendant version (children, grandchildren and further), matched by the feature id. Changes in a version that is not loaded SHALL NOT be forwarded, and changes SHALL never be forwarded to a parent.

#### Scenario: Insert reaches the grandchild
- **WHEN** parent "p" with child "c" and grandchild "g" is loaded and a customer is added
- **THEN** "c" and "g" have the customer with the same id

### Requirement: A child's own values are kept
An update forwarded to a descendant SHALL change a column only where the descendant's value equals the parent's value before the update (NULL equal to NULL). A descendant whose value differs SHALL keep it. This SHALL hold for numeric, text, NULL and geometry values.

#### Scenario: Unchanged value inherited
- **WHEN** a customer's heat demand is 100 in "p" and "c", and "p" changes it to 120
- **THEN** "c" has 120

#### Scenario: Changed value kept
- **WHEN** "c" changed the heat demand to 150, and "p" changes it from 100 to 120
- **THEN** "c" keeps 150

#### Scenario: Chain
- **WHEN** "c" changed a value from 100 to 150, "g" inherited 150, and "p" changes 100 to 120
- **THEN** "c" and "g" keep 150

#### Scenario: Geometry and NULL
- **WHEN** "p" moves a customer that "c" did not move, and sets a NULL description that "c" left NULL to "a"
- **THEN** "c" has the moved geometry and the description "a"

### Requirement: Failed forwards are reported
A forward that fails for a column SHALL be recorded with time, source and target version, table, id, column and message, and the plugin SHALL show a warning with the number of failures and the first message after the edits are saved.

#### Scenario: Column of another type in the child
- **WHEN** a forwarded value cannot be written to a descendant's column
- **THEN** a warning names the failure after the save, and the other columns and descendants are still updated
