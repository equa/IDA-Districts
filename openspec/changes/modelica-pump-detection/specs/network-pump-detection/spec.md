## ADDED Requirements

### Requirement: Network pumps are detected by a table of pump types
The pump detection SHALL count a component of a plant or customer template as a network pump when the fluid graph reaches it from the template's network connections and its type is in the pump table: `PUMP`, `PUMPMCTRL`, `PUMPCIRC`, `PUMPECTRL`, `PUMPUPE` with the power variable `PPUMP`, and `|pumpLimitFlow|`, `|pumpVarSpeed|` with `|Pel|`. Each detected pump SHALL carry its type's power variable, spelled as the template lists it for the component, otherwise as in the table.

#### Scenario: Modelica pumps of the low-temperature sample
- **WHEN** the pumps of the installed sample `low_temperature_network`, customer template `4_simplified_consumer_hp`, are detected
- **THEN** the result is `pump_cooling_sub` and `pump_heating_sub`, each with the variable `|Pel|`, and not the hot water pump `dhw_pump_sub`

#### Scenario: Every table type
- **WHEN** a template links a component of any type of the table to a network connection
- **THEN** it is detected with the power variable of its type

#### Scenario: Variable as written in the template
- **WHEN** the component lists its power variable in another spelling (with or without bars, other case)
- **THEN** the detected pump carries the variable as the template writes it

### Requirement: Pump-like components of unknown type are reported
A component whose type contains "pump" (case-insensitive, bars ignored), is not in the pump table and is neither a heat pump nor `Bi2UniSwitchPump` SHALL NOT be detected; the detection SHALL report it as a warning that the "Network pumps" dialog shows with the template, the component and its type. Pumps in the template's macros SHALL give the macro warning, whether their type is in the table or unknown.

#### Scenario: Unknown pump type
- **WHEN** a template holds a component of type `|pumpNew|` linked to a network connection
- **THEN** it is not in the detected pumps and the dialog shows a warning naming the component and its type

#### Scenario: Heat pumps and switches
- **WHEN** a template holds `HP_B2B` or `|Bi2UniSwitchPump|` components
- **THEN** neither is detected nor reported as an unknown pump

### Requirement: Detection is independent of the installed IDA Districts library
The pump detection SHALL read only the template files; it SHALL NOT need a pump type's model in the installed IDA Districts library, and no plugin function SHALL fail because a template's pump model is missing there.

#### Scenario: Installation without pumpVarSpeed
- **WHEN** the installed IDA Districts has no `pumpVarSpeed` model and a template uses it
- **THEN** the detection still finds the pump with `|Pel|`, and the pump list can be saved
