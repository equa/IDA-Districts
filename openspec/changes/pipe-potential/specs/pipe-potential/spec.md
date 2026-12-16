## ADDED Requirements

### Requirement: Pipe margin (level a)
"Calculate" in the pipe potential dialog SHALL compute, for every line with a pipe of known inner diameter and every supply/return pair of its bundle, at every simulated time step:
- the allowed mass flow of the pipe: the smaller of `ρ·v_max·A` and the flow at which the specific pressure loss (Swamee-Jain, water properties at the pipe's simulated temperature of that step) equals R_max;
- the margin: the allowed flow minus the absolute simulated flow.

Level a SHALL be the smallest margin over the steps, with its step, its criterion (`R_max` or `v_max`, whichever gives the smaller allowed flow) and the utilisation `|ṁ_sim| / ṁ_allowed` at the pipe's largest simulated flow. A pipe above a limit SHALL get a negative margin and a utilisation above 1.

#### Scenario: Margin of a DN 100 pipe
- **WHEN** a pipe with inner diameter 0.1071 m and roughness 0.01 mm carries at most 5 kg/s at 70 °C, with R_max 300 Pa/m and v_max 3 m/s
- **THEN** level a is the flow at 300 Pa/m minus 5 kg/s, the criterion is `R_max`, and the step is the step of the largest flow

#### Scenario: Pipe already over its limit
- **WHEN** a pipe's simulated peak flow gives 450 Pa/m with R_max 300 Pa/m
- **THEN** level a is negative and the utilisation is above 1

### Requirement: Connection capacity along the path (levels b1, b2, b3)
For every line and pair, the plugin SHALL compute the extra mass flow Δṁ that can be drawn at the line's end node (in the simulated flow direction), from the supply to the return sequence. At each step Δṁ SHALL be added in full to every pipe upstream of the node along that step's flow directions, and to the same lines of the return sequence. The levels are:
- **b1:** the smallest margin (level a's definition) over the pipes of that upstream set;
- **b2:** with the plant pressure as simulated, the largest Δṁ for which the node's own differential pressure, and that of every customer whose path shares pipes with the node's, stays at or above Δp_min after the added friction loss of the shared pipes;
- **b3:** with the plant raising its pressure difference by the added loss of the node's path (and by the node's shortfall below Δp_min), the largest Δṁ for which the pressure difference of every plant reached stays at or below its `dp_max_bar`, and the supply pressure of every supply pipe of the network at or below its `p_max_bar`.

The differential pressure of a customer, of a plant and of the node SHALL be taken from the line pressures at that node (supply minus return), so that the geodetic part cancels. Customers without flow at a step SHALL NOT bind.

Each level SHALL be the minimum over the steps, with its step and the binding pipe, customer or plant. The dialog and the layers SHALL show two connection capacities: "without changing the plant" = min(b1, b2), and "plant raises its pressure" = min(b1, b3). They SHALL NOT be combined into a single minimum.

#### Scenario: Tree with a bottleneck upstream
- **WHEN** a branch line has a margin of 2 kg/s and the main line upstream of it a margin of 0.5 kg/s at the same step
- **THEN** b1 of the branch line is 0.5 kg/s, and the binding pipe is the main line

#### Scenario: Customer pressure binds
- **WHEN** a customer sharing the main line has a simulated differential pressure of 0.6 bar with Δp_min 0.5 bar
- **THEN** b2 of a line behind that main line is the Δṁ whose added loss on the shared pipes is 0.1 bar, and the binding customer is that customer

#### Scenario: No plant limit
- **WHEN** no energy plant of the pair has `dp_max_bar`
- **THEN** b3 is empty with the reason "no plant limit", and the capacity "plant raises its pressure" is not shown

### Requirement: Approximation outside trees
When the upstream set of a line at its binding step contains a node with more than one inflow, or more than one feeding plant, the line's levels b1 to b3 SHALL be marked `approximate`. At a step where the line has no flow (below 1 % of its peak), the path SHALL follow the network graph to the nearest feeding plant, and the levels SHALL be marked `approximate`. A pair SHALL be computed in the order the user gives it (supply → return). A bidirectional network SHALL get the reversed direction only as a pair the user adds.

#### Scenario: Meshed network
- **WHEN** a line is fed through a ring at its binding step
- **THEN** its b1 to b3 are computed with the full Δṁ on both branches and marked `approximate`

### Requirement: Time steps of the calculation
The calculation SHALL use every time step of the version's line results:
- for a period run, the tables `<table>_period<k>` of the weeks in `periods.json`, with the week stored next to the step;
- for any other run, its tables, including runs shorter than a year.

Weights SHALL NOT be applied to the minima.

#### Scenario: Period run
- **WHEN** the version was simulated as three representative weeks
- **THEN** the minimum is taken over the steps of all three weeks, and the stored step names its week

#### Scenario: One simulated month
- **WHEN** the version's results cover one month
- **THEN** the potential is computed over that month, without an error about the missing year

### Requirement: Units and ΔT
The result table SHALL hold mass flows in kg/s only. The dialog and the layers SHALL convert them to kW with `c_p = 4.19 kJ/(kg·K)` and a ΔT per pair:
- by default from the pair's design temperatures;
- otherwise 15 K for a heating pair and 4 K for a cooling pair.

Changing ΔT or the unit SHALL redraw the layers without a new calculation. The mean simulated ΔT of each line over the steps with flow SHALL be stored and shown for information.

#### Scenario: Changed ΔT
- **WHEN** the user changes the ΔT of pair 1/2 from 30 K to 20 K after a calculation
- **THEN** the kW values of that pair drop by a third, and no calculation runs

### Requirement: Limits with their source
The dialog SHALL take R_max, v_max and Δp_min as inputs:
- defaults from the model checks (300 Pa/m, 3.0 m/s, 0.5 bar), shown with the source "default (model checks)";
- an edited value shown with the source "project".

The plant limit SHALL be the column `energy_plants.dp_max_bar`, edited in the dialog. The inputs SHALL be saved in `versions/<version>/pipe_potential.json`. Each result SHALL be traceable to its limit and source. Results SHALL be marked out of date when the version's results were loaded after the calculation, or when an input changed.

#### Scenario: Edited velocity limit
- **WHEN** the user sets v_max to 2.0 m/s and calculates
- **THEN** `pipe_potential.json` holds 2.0 with source "project", and the levels use 2.0 m/s

#### Scenario: Results reloaded
- **WHEN** the results are loaded again after a calculation
- **THEN** the dialog marks the potential as out of date

### Requirement: Missing outputs
A level whose inputs are missing SHALL be left empty, with a reason naming the missing outputs, while the other levels are computed:
- a and b1 need line mass flows and temperatures;
- b2 and b3 also need line pressures (`p_lines`).

#### Scenario: No pressure outputs
- **WHEN** the version was simulated without `p_lines`
- **THEN** a and b1 are computed, and b2 and b3 are empty with the reason "outputs missing: p_lines"

### Requirement: Result table
The version table `pipe_potential` SHALL hold one row per line, pair and level (`a`, `b1`, `b2`, `b3`), with:
- the mass flow, the step and the week;
- the criterion (`R_max`, `v_max`, `dp_min`, `dp_plant`, `p_max`);
- the binding line and sequence, customer or plant;
- the utilisation (level a), `approximate`, the reason of an empty level, and the mean simulated ΔT.

A calculation SHALL replace the table's rows in one transaction. `upgrade.py` SHALL create the table and the column `energy_plants.dp_max_bar` in versions that lack them, and `DB_versionTablesDefault.txt` SHALL contain both.

#### Scenario: Old version
- **WHEN** a version created before this change is loaded
- **THEN** it has an empty `pipe_potential` table and `energy_plants.dp_max_bar` NULL, and no other data changes

#### Scenario: Cancelled calculation
- **WHEN** the user cancels a calculation
- **THEN** the rows of the previous calculation are unchanged

### Requirement: Section, dialog and layers in the Results and visualization tab
The Results and visualization tab SHALL have a section "Pipe potential" with:
- a read-only `QTextEdit` describing the levels, their limits, kg/s and kW, that capacities do not add up, the approximation outside trees and the validation (German and English);
- the button `btn_pipePotential`.

Without a loaded version or database connection, the button SHALL show the same message as the other result buttons.

The button SHALL open a dialog with the tabs:
- "Inputs": limits with source, pairs with ΔT, plant limits;
- "Results": per line a, both capacities, binding limit, step, `approximate`; selection and zoom to the line;
- "Validation".

"Calculate" SHALL run in a worker with progress and cancel. After a calculation, the layer group "Pipe potential" SHALL be replaced with PostgreSQL query layers over `pipe_potential` joined with `lines`:
- "Pipe margin", "Capacity without changing the plant" and "Capacity with plant raise", in kg/s or kW;
- "Utilisation", in the utilisation classes of the statics results;
- "Binding limit", by criterion.

#### Scenario: Layers after a calculation
- **WHEN** a calculation finishes on a version with pressure outputs and a plant limit
- **THEN** the group "Pipe potential" has the five layers, and a line selected in the results list is selected on the map

#### Scenario: No version loaded
- **WHEN** the user clicks the button without a loaded version
- **THEN** the message "no version loaded" appears and no dialog opens
