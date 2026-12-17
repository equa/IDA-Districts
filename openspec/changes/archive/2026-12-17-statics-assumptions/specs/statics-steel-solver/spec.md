## ADDED Requirements

### Requirement: Assumptions in the start window
The window of "Calculate statics" SHALL list, before a run starts, the assumptions of the run with value and source: design temperature, design pressure, laying temperature, laying method, operation, line ends at buildings and T-piece type (choices as their text), and the numbers of section and point overrides. The design temperature row SHALL say whether simulation results exist: with results the higher of the parameter and the simulated maximum applies, without them the parameter. A button "Statics parameters…" SHALL open the statics parameter dialog; the list SHALL be read again when it closes. List and button SHALL be disabled while a calculation runs. The list SHALL NOT be editable.

#### Scenario: Assumptions of a template project
- **WHEN** the user opens "Calculate statics" in a project created from heating_network without simulation results
- **THEN** the list shows the template's design temperature with its source and the note "no simulation results", the laying method, the operation, "held" for the line ends at buildings and "drawn collar" for the T-pieces

#### Scenario: Parameter changed from the window
- **WHEN** the user presses "Statics parameters…", sets the operation to "continuous or low temperature" and closes the dialog
- **THEN** the list shows the new text without reopening the window

#### Scenario: Disabled while running
- **WHEN** a calculation is running
- **THEN** the button "Statics parameters…" is disabled

### Requirement: Line ends at buildings
A building end SHALL be a line end of the model whose line is listed in the version's customer connections or energy plant connections. A building end SHALL be held in all six degrees of freedom when `building_ends` is 1 and free when it is 0; a point override at the end SHALL win: kind fixed_point holds, kind free_end frees. Every other line end SHALL stay free unless a fixed_point override holds it. The result summary SHALL give the mode, the numbers of held and free building ends and the largest axial force of the pipe at a held end with its node, from the run with the load factors; a held end SHALL give no finding. A free building end SHALL be reported with its largest movement in the run with the lower friction and SHALL get the finding `end_movement`: a warning without a verdict while `end_max_movement_mm` has no value or its source is "to be confirmed", an error when the movement exceeds a confirmed value, no finding within it. Changing `building_ends` SHALL make the results out of date and SHALL leave the model state current.

#### Scenario: Held by default
- **WHEN** a straight line of 40 m ends at a customer, no override exists and the pipe is heated
- **THEN** the end node does not move, the summary counts one held end with its axial force and no finding `end_movement` exists

#### Scenario: Free by the project
- **WHEN** `building_ends` is 0 and `end_max_movement_mm` has no value
- **THEN** the end moves, and the finding `end_movement` gives the movement as a warning without a verdict

#### Scenario: Limit set
- **WHEN** `building_ends` is 0, `end_max_movement_mm` is 10 with a source that names a document and an end moves 25 mm
- **THEN** the finding `end_movement` is an error with the value 25 mm and the limit 10 mm

#### Scenario: Value without a confirmed source
- **WHEN** `end_max_movement_mm` is 10 and its source still starts with "to be confirmed"
- **THEN** the finding `end_movement` stays a warning without a verdict

#### Scenario: Override frees one end
- **WHEN** `building_ends` is 1 and a point of kind free_end lies on one of two building ends
- **THEN** that end is free with the finding `end_movement`, the other is held, and the summary counts one held and one free end

#### Scenario: End in the ground
- **WHEN** a line stops without a customer or an energy plant and `building_ends` is 1
- **THEN** its end is free and gets no finding `end_movement`

#### Scenario: Model stays current
- **WHEN** `building_ends` is changed after a run
- **THEN** the model state is current and the result state is out of date

### Requirement: Assumptions in the report
The statics report SHALL show, at the top of its overview, the assumptions of the run as listed in the start window with their sources, and the line ends at buildings: the mode, the numbers of held and free ends, the largest axial force on a held end with its node, and the movement of every free end with the limit and its source. The texts SHALL be translated in every language of the plugin.

#### Scenario: Report of a run with held ends
- **WHEN** a calculation with `building_ends` 1 finishes
- **THEN** the report names the laying method, the operation and the T-piece type with their sources and gives the largest force on a held end

#### Scenario: Report of a run with free ends
- **WHEN** a calculation with `building_ends` 0 and no `end_max_movement_mm` finishes
- **THEN** the report lists the movement of each free building end and says that the limit is to be confirmed

## MODIFIED Requirements

### Requirement: Laying methods
The laying method of a section SHALL be that of its section override and, without one, the project's parameter `laying_method` (cold, conventional or thermal prestressing; default conventional). It SHALL set the stress-free temperature: cold and conventional at the laying temperature; thermal prestressing and one-time compensators at the preheating temperature, by default the mean of laying and design temperature. Sections with prestressed legs SHALL design their legs and pads with VTf = T_E + (T_B − T_E)/3. Self-prestressing SHALL be reported as not supported and not calculated. An unknown method SHALL be a finding. Cold laying above `cold_laying_max_single_c` (single) or `cold_laying_max_twin_c` (twin) without length limitation SHALL be a finding, and a leg movement above `movement_prestress_mm` without prestressed legs SHALL be a finding.

#### Scenario: Thermal prestressing
- **WHEN** a section with laying temperature 10 °C and design temperature 130 °C is laid with thermal prestressing
- **THEN** it is stress-free at 70 °C and its restrained axial stress at 130 °C is that of a 60 K difference

#### Scenario: Prestressed legs
- **WHEN** a leg with laying temperature 10 °C and operating temperature 130 °C has prestressed legs
- **THEN** its pads are designed with VTf 50 °C

#### Scenario: Self-prestressing
- **WHEN** a section's laying method is self_prestress
- **THEN** it is not calculated and the report says the method is not supported

#### Scenario: Method of the project
- **WHEN** `laying_method` is thermal prestressing, the laying temperature 10 °C, the design temperature 90 °C and a section has no override
- **THEN** the section is stress-free at 50 °C

#### Scenario: Section override wins
- **WHEN** `laying_method` is thermal prestressing and a section override sets cold
- **THEN** that section is stress-free at the laying temperature and the other sections at the preheating temperature

#### Scenario: Cold project above the limit
- **WHEN** `laying_method` is cold and the design temperature of a single pipe is 100 °C
- **THEN** the section gets the finding for cold laying above `cold_laying_max_single_c`
