## ADDED Requirements

### Requirement: Assumption parameters
`public.statics_parameters` SHALL hold the solver keys `laying_method` (default 1), `fatigue_operation` (default 0), `building_ends` (default 1) and `end_max_movement_mm` (no value, source "to be confirmed"), added to an existing project at project load without changing existing values. `laying_method` (0 cold, 1 conventional, 2 thermal prestressing), `fatigue_operation` (0 unknown or fluctuating, 1 continuous or low temperature; source EN 13941-1:2019+A1:2021 6.7.2, Table 14 Note 1) and `building_ends` (0 free, 1 held) SHALL be stored as numbers and shown and edited as a dropdown with their texts in the parameter dialog. The four keys SHALL be part of the solver fingerprint.

#### Scenario: Keys added to an old project
- **WHEN** a project from before this change with `design_temperature_c` 90 is loaded
- **THEN** the four keys exist with their defaults and sources, `design_temperature_c` is still 90, and the results of earlier runs are out of date

#### Scenario: Choice as a dropdown
- **WHEN** the user opens the statics parameters
- **THEN** the value cells of `laying_method`, `fatigue_operation` and `building_ends` are dropdowns with their texts, and choosing "continuous or low temperature" stores 1

#### Scenario: Project defaults equal the code
- **WHEN** the inserts of `DB_projectTablesDefault.txt` are compared with the parameter defaults of the code
- **THEN** keys, values and sources are equal

### Requirement: Statics parameters of a template
A template folder MAY hold a file `staticsParameters.json` with entries `"<key>": {"value": <number or null>, "source": "<text>"}`. Creating a project from the template SHALL create the statics parameters with their defaults and then set value and source of the listed keys, once; the file SHALL NOT be copied into the project folder, and importing an exported project SHALL keep that project's values. An unknown key, a value that is no number or a choice outside its range SHALL be skipped and written to the message log; a template without the file SHALL give the defaults. The plugin's template heating_network SHALL ship the file with `design_temperature_c`, `laying_method`, `fatigue_operation` and `tee_type` 2 (drawn collar), each with a source that names the template and the rule; a source without a cited document SHALL end with "to be confirmed".

#### Scenario: Project from heating_network
- **WHEN** a project is created from the template heating_network
- **THEN** `public.statics_parameters` holds the file's values and sources for its four keys and the defaults for every other key

#### Scenario: Template without the file
- **WHEN** a project is created from the template empty_project
- **THEN** `design_temperature_c` is 120 and `tee_type` is 0

#### Scenario: Unknown key
- **WHEN** a template's file lists `desing_temperature_c` and `laying_method` 0
- **THEN** `laying_method` is 0, no key `desing_temperature_c` exists and the message log names the skipped key

#### Scenario: User value survives a reload
- **WHEN** the user sets `design_temperature_c` to 95 in a project created from heating_network and loads the project again
- **THEN** `design_temperature_c` is still 95

## MODIFIED Requirements

### Requirement: Overrides by location
`statics_points` (kind fixed_point, free_end, compensator, one_time_compensator, valve or bend; bend class, radius, maximum travel, spring rate, bellows area, note) and `statics_sections` (cover, soil unit weight, friction angle, friction coefficient as the upper value, lower friction coefficient, groundwater depth, traffic load, laying temperature, laying method, prestressed legs, preheating temperature, design temperature, design pressure, project class A, B or C, note) SHALL be matched at every build by location: a point to the only model node within `snap_tolerance_m`, a section to every model section whose midpoint lies within `snap_tolerance_m` of it. An override with a bend class SHALL replace the rule's class (source override); the values of a matched override SHALL be stored in the model rows. A point with two or more nodes within the tolerance SHALL NOT be applied. Unmatched and ambiguous overrides SHALL be kept and listed in the report; a point of kind free_end at a node that is no line end SHALL be listed as applied without effect. Loading an existing version SHALL add the new columns and allow the kind free_end without changing existing rows.

#### Scenario: Override survives a new topology
- **WHEN** a bend override lies 0.2 m from a vertex and the network topology is generated again with new line ids
- **THEN** the next build applies it to the vertex at the same place

#### Scenario: Ambiguous point
- **WHEN** a point override has two vertices within 0.5 m
- **THEN** it is not applied and the report lists it as ambiguous

#### Scenario: Unmatched override
- **WHEN** a section override lies 3 m away from every line
- **THEN** it is not applied, it is still in `statics_sections` and the report lists it

#### Scenario: Cover override
- **WHEN** a section override with cover 0.6 m covers a section
- **THEN** the pipe rows of that section have cover 0.6 m

#### Scenario: Solver values stored in the model
- **WHEN** a section override with design temperature 90 °C and laying method thermal_prestress covers a section
- **THEN** that model section holds 90 °C and thermal_prestress, and editing the override afterwards makes the model state out of date

#### Scenario: Project class stored in the model
- **WHEN** a section override with project class C covers a section
- **THEN** that model section holds C, and a value other than A, B or C is refused by the table

#### Scenario: Old override table
- **WHEN** a version whose `statics_sections` has one row from before this change is loaded
- **THEN** the table has the new columns, empty for that row, and the row's other values are unchanged

#### Scenario: Kind free_end on an old version
- **WHEN** a version whose `statics_points` has one fixed_point row and the kind check from before this change is loaded
- **THEN** a row of kind free_end can be inserted, the fixed_point row is unchanged, and the kind check equals that of `DB_versionTablesDefault.txt`

#### Scenario: free_end away from a line end
- **WHEN** a point of kind free_end lies on a tee
- **THEN** the build report lists it as applied without effect
