## MODIFIED Requirements

### Requirement: Result layers
The plugin SHALL show the statics results of the loaded version in a layer group "Statics results" with five PostgreSQL layers whose data sources are queries on the result tables (no copies, no new DB objects): "Statics findings" (`statics_result_findings`), "Statics pads" (the result nodes with a pad thickness above 0), "Statics elements" (`statics_result_elements`), "Statics fatigue" (the element rows with fatigue results) and "Statics flexible pipes" (`statics_result_flexible`, coloured by utilisation like the elements, not switched by the view). The key of each layer SHALL be the row `id` of its table. Loading the group again SHALL replace it, so the project never holds two groups. Without a calculation run the group SHALL NOT be loaded.

#### Scenario: Group after a calculation
- **WHEN** a calculation of a version with steel pipes finishes
- **THEN** the project holds one group "Statics results" with the five layers, and "Statics fatigue" is not visible

#### Scenario: No results
- **WHEN** the results dialog opens on a version that was never calculated
- **THEN** no result group is loaded and the dialog says that there are no results

#### Scenario: Flexible pipes on the map
- **WHEN** a calculated network has an isopex line with utilisation 1.2
- **THEN** "Statics flexible pipes" draws it in the class above 1.0, in every view

### Requirement: Results dialog
A button "Statics results" SHALL open a non-modal dialog with the view selector (envelope and every load step with every friction case), the result state, the time of the run and three tabs. "Pipes" SHALL list per pipe and carrier the line, the governing check, the step and case and the utilisation of the envelope's worst element, and the highest fatigue utilisation with its cycles and their source, sorted by utilisation; it SHALL also list the flexible and plastic pipes with their governing check and utilisation, without step and case. "Findings" SHALL list rule, severity, line or node and the finding text, errors first. "Pads" SHALL list each pad with its line, start, length, thickness and the largest lateral displacement it takes up, and the sum of the pad lengths per thickness. Columns SHALL sort numerically where they hold numbers. A click on a row SHALL select the matching features on their layer (loading the group first if needed) and zoom to them. Changing the view SHALL reload the switching layers and the "Pipes" tab.

#### Scenario: Pad quantities
- **WHEN** a calculation placed two pads of 40 mm with 2 m and 3 m and one of 80 mm with 1 m
- **THEN** the "Pads" tab lists the three pads and the sums 5 m for 40 mm and 1 m for 80 mm

#### Scenario: Zoom to a finding
- **WHEN** the user clicks a finding in the "Findings" tab
- **THEN** that finding is selected on "Statics findings" and the map zooms to it

#### Scenario: Pipe list follows the view
- **WHEN** the user switches the view from the envelope to reheat with μ max
- **THEN** the "Pipes" tab shows the utilisations of that step and case

#### Scenario: Flexible pipe in the list
- **WHEN** the user clicks a flexible pipe in the "Pipes" tab
- **THEN** it is selected on "Statics flexible pipes" and the map zooms to it
