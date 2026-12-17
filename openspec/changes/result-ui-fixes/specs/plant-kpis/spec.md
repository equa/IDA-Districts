## ADDED Requirements

### Requirement: Plant supply KPIs follow the network's sign convention
For energy plants the supply KPIs SHALL follow the convention of the heat balance: heat going into the network is positive, heat leaving it negative. `Qsup_heat_ep` SHALL be the heat the plants feed into the network (≥ 0), `Qsup_cold_ep` the heat they take out of it (≤ 0, as the customers' `Qsup_cold_c`), and `Qsup_ep` SHALL be computed from both as before. The network build SHALL record this convention in `versions/<version>/kpi_convention.json` as `plant_kpi_sign` 2.

#### Scenario: Heating network
- **WHEN** the heating sample with one plant is simulated
- **THEN** `Qsup_heat_ep` is positive and `Qsup_cold_ep` is at most 1 % of it in magnitude

#### Scenario: Plant taking heat out of the network
- **WHEN** a plant takes heat out of the network (cooling supply)
- **THEN** that heat is in `Qsup_cold_ep` as a negative value and not in `Qsup_heat_ep`

#### Scenario: Marker of the build
- **WHEN** a network with plant supply KPIs is built
- **THEN** `kpi_convention.json` of the version holds `plant_kpi_sign` 2

### Requirement: Results of the old convention are marked
When the network report's KPI table holds plant supply KPIs, the report SHALL state the convention under the table. For a version whose network build has no `kpi_convention.json`, the report SHALL add that its plant KPIs were simulated with the old sign convention and ask to build and simulate again.

#### Scenario: Version built before the change
- **WHEN** the report is made for a version without `kpi_convention.json`
- **THEN** the KPI table carries the convention note and the old-convention note

#### Scenario: Version built after the change
- **WHEN** the report is made for a version with `plant_kpi_sign` 2
- **THEN** the KPI table carries only the convention note

#### Scenario: No plant KPIs
- **WHEN** the KPI table holds only customer KPIs
- **THEN** no note is added
