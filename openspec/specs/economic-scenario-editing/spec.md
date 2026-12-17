# economic-scenario-editing Specification

## Purpose
Editing the economic scenarios in one dialog: a scenario dropdown that sets the project's active scenario (used by the cost optimization, the NPV of a version, the network report and the MCP key figures), the scenario settings as a form, and the scenario's tables as tabs saved row by row, so another scenario is never touched.
## Requirements
### Requirement: Scenario dropdown and active scenario
The dialog "Economic scenarios" SHALL show one scenario at a time, chosen in a dropdown, and SHALL mark the chosen scenario as the project's active scenario. The cost optimization, the NPV of a version, the network report and the MCP tools SHALL start on the active scenario; the cost optimization SHALL still allow another one, and a run SHALL keep the scenario it used.

#### Scenario: Report follows the active scenario
- **WHEN** the user chooses scenario "high prices" in the dialog and then opens the network report
- **THEN** the report's scenario selection shows "high prices"

#### Scenario: Old project without an active scenario
- **WHEN** a project created before this change is loaded
- **THEN** its first scenario is the active scenario

### Requirement: Main settings as a form
The dialog SHALL show the main settings of the chosen scenario as a form: interest, period, residual value as a checkbox, default surface and system boundary as dropdowns, the electricity profile with a file choice, the marginal plant threshold, the example flag and the description. It SHALL ask before switching the scenario or closing when the form or a tab has unsaved changes.

#### Scenario: Residual value switched off
- **WHEN** the user clears the residual value checkbox and saves
- **THEN** the scenario's NPV contains no residual value

### Requirement: Tables filtered to the scenario
Prices, price levels, price curves and trench costs SHALL be tabs of the dialog showing only the rows of the chosen scenario, without a scenario column. Saving SHALL change only the rows of the chosen scenario.

#### Scenario: Other scenario untouched
- **WHEN** the user deletes a trench cost row of scenario A and saves while scenario B also has trench costs
- **THEN** the trench costs of scenario B are unchanged

### Requirement: New, copy and delete
"+" SHALL create a scenario with the example values of a new project under a name the user enters, "Save as / copy" SHALL copy the chosen scenario with all its rows including its components, and "−" SHALL delete the chosen scenario with all its rows after a confirmation, SHALL refuse to delete the last scenario and SHALL make the first remaining scenario active when the active one is deleted. The report of a saved run whose scenario was deleted SHALL name the scenario as deleted.

#### Scenario: New scenario has prices
- **WHEN** the user creates a scenario with "+"
- **THEN** it has prices for electricity, fuel and purchased heat, price curves, trench costs and pump costs

#### Scenario: Last scenario
- **WHEN** the project has one scenario and the user presses "−"
- **THEN** the dialog refuses and the scenario stays

### Requirement: Component costs table
The project SHALL hold component costs per scenario and component type, each with a size variable and its unit, the cost as breakpoints of the specific investment (a power law between two neighbouring points, i.e. interpolated on a log-log scale; outside the first and the last point the nearest point's value, without extrapolation) or as a + b · size^n, a validity range, the maintenance per year, the lifetime, the price year, the scope, the VAT basis, the source, the licence and the confidence. Example costs from a third party SHALL carry their source and licence. The pump costs SHALL be the component type "pumps" with the peak electric power in kW as size, and the dialog "Components…" SHALL show and edit them for the chosen scenario. Projects with the former pump columns SHALL get a pumps row per scenario with their values.

#### Scenario: Size between two breakpoints
- **WHEN** a type has the breakpoints 160 kW at 919 €/kW and 1000 kW at 1150 €/kW and a component has 580 kW
- **THEN** its investment is 580 kW times 1076 €/kW, interpolated on a log-log scale

#### Scenario: Size outside the breakpoints
- **WHEN** a component's size is below the first breakpoint
- **THEN** the specific cost of the first breakpoint is used and the size is named as outside the validity range

#### Scenario: Upgrade of the pump columns
- **WHEN** a project whose scenario has pumps at 500 €/kW, 2.5 %/a and 15 a is loaded
- **THEN** the scenario has a pumps row with a = 0, b = 500, n = 1, maintenance 2.5 %/a, lifetime 15 a, and the NPV of its versions is unchanged

