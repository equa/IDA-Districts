# statics-results Specification

## Purpose
Statics results on the map and in a dialog: the layer group "Statics results" (elements by utilisation, fatigue, pads, findings) as query layers on the result tables, the governing envelope or one load step and friction case, loading and out-of-date marking, and the results dialog with pipes, findings and pads. Created by archiving change statics-result-layers.
## Requirements
### Requirement: Result layers
The plugin SHALL show the statics results of the loaded version in a layer group "Statics results" with four PostgreSQL layers whose data sources are queries on the result tables (no copies, no new DB objects): "Statics findings" (`statics_result_findings`), "Statics pads" (the result nodes with a pad thickness above 0), "Statics elements" (`statics_result_elements`) and "Statics fatigue" (the element rows with fatigue results). The key of each layer SHALL be the row `id` of its table. Loading the group again SHALL replace it, so the project never holds two groups. Without a calculation run the group SHALL NOT be loaded.

#### Scenario: Group after a calculation
- **WHEN** a calculation of a version with steel pipes finishes
- **THEN** the project holds one group "Statics results" with the four layers, and "Statics fatigue" is not visible

#### Scenario: No results
- **WHEN** the results dialog opens on a version that was never calculated
- **THEN** no result group is loaded and the dialog says that there are no results

### Requirement: Envelope and step view
The layers "Statics elements" and "Statics pads" SHALL show either the envelope or one load step and friction case. In the envelope, each element and carrier SHALL appear once, with the row of the highest utilisation over all steps and cases (rows without a verdict only when no row of the element has one), and each node of a pipe once, with the row of the largest displacement. In a step view, only the rows of that load step and friction case SHALL appear. The envelope SHALL be the default. "Statics fatigue" SHALL always show the envelope of the fatigue utilisation, and "Statics findings" all findings, whatever the view. The names of the two switching layers SHALL state the view.

#### Scenario: Envelope picks the governing row
- **WHEN** an element has utilisation 0.6 after heat-up with μ max design and 0.9 after cooling with μ min
- **THEN** the envelope shows the element once with utilisation 0.9, step cooling and case μ min

#### Scenario: Step view
- **WHEN** the user chooses heat-up with μ max design
- **THEN** "Statics elements" shows only rows of that step and case and its name says so, while "Statics fatigue" and "Statics findings" are unchanged

#### Scenario: One feature per element
- **WHEN** the envelope of a calculated network is loaded
- **THEN** "Statics elements" has exactly one feature per element and carrier of the run

### Requirement: Result styling
"Statics elements" SHALL be coloured by utilisation and "Statics fatigue" by fatigue utilisation in the classes up to 0.5, 0.5 to 0.8, 0.8 to 1.0 and above 1.0, with a separate grey class for elements without a verdict. "Statics pads" SHALL be sized by pad thickness. "Statics findings" SHALL be categorised by severity (error, warning) and labelled with the rule. Layer names and legend labels SHALL be translated (de/en).

#### Scenario: Element above its limit
- **WHEN** an element has utilisation 1.2
- **THEN** it is drawn in the class above 1.0

#### Scenario: Element without a verdict
- **WHEN** every row of an element has no utilisation because its limit's source is to be confirmed
- **THEN** the element is drawn in the grey class, not left out

### Requirement: Loading and out-of-date results
The group SHALL load after each successful calculation and when the results dialog opens, never at version load. A rebuild of the statics model SHALL reload a group that is shown. When the result state is out of date, the results SHALL stay visible, the group name SHALL end with "(out of date)" and the results dialog SHALL say that the results are out of date and need a new calculation.

#### Scenario: Model changed after a run
- **WHEN** the user rebuilds the model with a changed line after a calculation while the result group is shown
- **THEN** the group stays, its name ends with "(out of date)" and the dialog warns

#### Scenario: Version load
- **WHEN** the user loads another version
- **THEN** the result group is removed and not loaded again until a calculation or the results dialog

### Requirement: Results dialog
A button "Statics results" SHALL open a non-modal dialog with the view selector (envelope and every load step with every friction case), the result state, the time of the run and three tabs. "Pipes" SHALL list per pipe and carrier the line, the governing check, the step and case and the utilisation of the envelope's worst element, and the highest fatigue utilisation with its cycles and their source, sorted by utilisation. "Findings" SHALL list rule, severity, line or node and the finding text, errors first. "Pads" SHALL list each pad with its line, start, length, thickness and the largest lateral displacement it takes up, and the sum of the pad lengths per thickness. Columns SHALL sort numerically where they hold numbers. A click on a row SHALL select the matching features on their layer (loading the group first if needed) and zoom to them. Changing the view SHALL reload the switching layers and the "Pipes" tab.

#### Scenario: Pad quantities
- **WHEN** a calculation placed two pads of 40 mm with 2 m and 3 m and one of 80 mm with 1 m
- **THEN** the "Pads" tab lists the three pads and the sums 5 m for 40 mm and 1 m for 80 mm

#### Scenario: Zoom to a finding
- **WHEN** the user clicks a finding in the "Findings" tab
- **THEN** that finding is selected on "Statics findings" and the map zooms to it

#### Scenario: Pipe list follows the view
- **WHEN** the user switches the view from the envelope to reheat with μ max
- **THEN** the "Pipes" tab shows the utilisations of that step and case

### Requirement: Same row in the layers and the lists
Where several rows of an element have the same utilisation (same fatigue utilisation, same displacement of a pad node), the envelope SHALL take the row with the lowest id, in the layers and in the lists of the results dialog alike, so that a row of the dialog always finds its feature on the map.

#### Scenario: Equal utilisation in heat-up and reheat
- **WHEN** an element has the same highest utilisation in the steps heat-up and reheat and the user clicks its pipe in the dialog
- **THEN** the envelope layer and the list hold the same row of the element and the click selects one feature

