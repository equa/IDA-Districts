# model-checks Specification

## Purpose
Coded checks of a version that find modelling errors in QGIS and in the IDA Districts models: findings with severity and location, the plugin's existing checks wrapped, missing outputs, rules for pipes and lines, substations and plants with thresholds, and the data a cost optimization needs. Created by archiving change ai-mcp-connection.
## Requirements
### Requirement: Findings
`run_checks(version, scope)` with scope `all`, `qgis`, `templates` or `results` SHALL run the rules of that scope and return a list of findings `{rule, severity, feature_type, feature_id or component, values, text}` with severity `error`, `warning` or `info`. `text` SHALL come from `tr_msg` and have a German translation; `values` SHALL hold the measured value, the threshold, its unit and its source (project, setting or default). The same version and data SHALL give the same findings.

#### Scenario: Scope
- **WHEN** `run_checks` is called with scope `qgis`
- **THEN** only rules of the scope qgis run

#### Scenario: Threshold named
- **WHEN** a line exceeds the default velocity limit
- **THEN** the finding's values hold the velocity, 3 m/s, the unit and the source `default`

### Requirement: Wrapped existing checks
The rules SHALL include the existing checks: network topology, unconnected features, missing heights, the energy-use and pump-list detection warnings, the errors of the IDA runs (`result.json`) and the comfort deficits (degree hours against the setpoint). A check that today only builds layers or dialog text SHALL return its result as data, and its layer or dialog SHALL be built from that data with unchanged content.

#### Scenario: Unconnected customer
- **WHEN** a customer is not connected to the network
- **THEN** a finding of the topology rule names the customer's id

#### Scenario: Height check unchanged
- **WHEN** the height check runs from its dialog after the change
- **THEN** it builds the same layers as before

### Requirement: Missing outputs
A result rule whose result tables or columns are missing SHALL NOT pass silently: it SHALL return one `info` finding `outputs_missing` naming the requested outputs to switch on.

#### Scenario: No line pressures
- **WHEN** a version has results but no `line_s_p` table
- **THEN** `run_checks` returns `outputs_missing` naming the line pressure output and no `pipe_pressure_limit` finding

### Requirement: Liquid of the networks
The rule `network_liquid` SHALL report, for every network with lines: a network without row in the table `network`, a liquid type that is empty or not in `public.liquids`, an empty freezing point, an empty reference temperature and a reference temperature that is not above the freezing point (0 °C for water), each as error; water with a freezing point other than 0 °C and another liquid with a freezing point of 0 °C or above, each as warning. The network build SHALL run the rule for its networks before it starts: with an error it SHALL show the findings and not build, with only warnings it SHALL show them and build.

#### Scenario: Reference temperature below the freezing point
- **WHEN** network 3 has the liquid Ethylene_Glycol, the freezing point -10 °C and the reference temperature -12 °C
- **THEN** `network_liquid` reports network 3 as error and the network build shows the finding and does not start

#### Scenario: Water with the freezing point 1 °C
- **WHEN** network 4 has the liquid Water and the freezing point 1 °C
- **THEN** `network_liquid` reports network 4 as warning and the network build shows it and goes on

### Requirement: Source files of the mappings
The rule `source_file_missing` SHALL evaluate every mapping of `public.model_parms` to the parameter `:SOURCE-FILE` for every customer or energy plant as the model build does, take the path as IDA reads it (a backslash escapes the next character) and report per mapping, with the count and examples: a path with a drive or root whose file does not exist (error) and a path without drive and root, which is not checked (warning). A feature with an empty field or value SHALL be skipped (its template may have no such source file) and a failing expression left to `mapping_expressions`. The network build SHALL show the findings before it starts and, on an error, SHALL start only if the user confirms it.

#### Scenario: A backslash too many in the load profile path
- **WHEN** the customers' field of a source file mapping holds the existing file's path with five backslashes before `40.prn` instead of four
- **THEN** `source_file_missing` reports the mapping as error with the path ending in a backslash, a space and `.prn`, and the network build shows the finding and asks whether to build anyway

#### Scenario: Relative path
- **WHEN** the field holds `profiles/40.prn`
- **THEN** `source_file_missing` reports the mapping as warning and the network build shows it and goes on

### Requirement: Pipe and line rules
The rules SHALL report: a line without pipe or a pipe without diameter, roughness or u-value (`pipe_data_missing`, error); a line whose maximum pressure exceeds `pipes.p_max_bar` (`pipe_pressure_limit`, error; skipped when empty); a line whose velocity at peak exceeds v_max (`line_velocity_high`, warning) or whose pressure loss per metre at peak exceeds the limit (`line_dp_spec_high`, warning). v_max and the limit SHALL be the values given to `run_checks` as thresholds, else 3 m/s and 300 Pa/m.

#### Scenario: Pressure above rating
- **WHEN** a line's simulated pressure reaches 17 bar and its pipe has `p_max_bar` 16
- **THEN** `pipe_pressure_limit` reports the line with 17 bar against 16 bar

#### Scenario: Velocity limit given
- **WHEN** `run_checks` gets the threshold v_max 2 m/s and a line reaches 2.4 m/s at peak
- **THEN** `line_velocity_high` reports it with the source `argument`

### Requirement: Substation rules
At a customer's load hours (heat flow above 10 % of its peak), the rules SHALL report: a mean ΔT below 15 K for heating or 4 K for cooling (`delta_t_low`, warning); a Δp across the customer below the template or customer value, else 0.5 bar (`substation_dp_low`, warning); a supply temperature below the required supply temperature of the template or customer (`supply_temp_low`, warning). Without a required supply temperature, `supply_temp_low` SHALL return one `info` finding "no required supply temperature" and no warning.

#### Scenario: Poor substation
- **WHEN** a heating customer's mean ΔT at load hours is 9 K
- **THEN** `delta_t_low` reports the customer with 9 K against 15 K

#### Scenario: Standstill ignored
- **WHEN** a customer's ΔT is 2 K only in steps below 10 % of its peak heat flow
- **THEN** no `delta_t_low` finding is reported for it

#### Scenario: No required supply temperature
- **WHEN** neither the template nor the customer holds a required supply temperature
- **THEN** `supply_temp_low` returns one info finding and no warning

### Requirement: Cost optimization data
With scope `cost_optimization`, `run_checks` SHALL report: every mapping expression of `public.model_parms` that names an unknown field or fails to evaluate for a customer or energy plant, evaluated as the model build does (error, with the count and examples), that meets an empty field (warning), or that has a direction but no macro, model or parameter name (warning); requested outputs the optimization needs that are off (warning); no economic scenario (error); pipes in use without costs (error) or with example costs (info); a series in use with fewer than two priced pipes (warning); a network without a supply/return pair from the plant connections (error); a customer template in use with a source file and no required-load entry (warning); an unreadable climate file of the version (error); an empty network pump list (warning) or energy-use list (info).

#### Scenario: Failing mapping expression
- **WHEN** the mapping expression `"id" / 0` is defined for customers and the version has two customers
- **THEN** a `mapping_expressions` error names the mapping, the count 2 and an example with its ZeroDivisionError

#### Scenario: Unknown field
- **WHEN** a mapping expression names `"no_such_field"`, which the customers do not have
- **THEN** a `mapping_expressions` error lists `no_such_field`

#### Scenario: No pair
- **WHEN** a network has no energy plant with supply and return connections
- **THEN** `cost_pairs` reports an error for the network

### Requirement: Plant rules
The rules SHALL report a plant whose power exceeds its nominal power (`plant_power_high`, warning; skipped without nominal power) and a plant whose power never exceeds 1 % of the peak over the results (`plant_never_runs`, warning).

#### Scenario: Idle plant
- **WHEN** a second plant delivers no heat in any step
- **THEN** `plant_never_runs` reports it

