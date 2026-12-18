## ADDED Requirements

### Requirement: Ancestor chain
The comparison SHALL cover the chain from a chosen ancestor (g0) to the loaded version (gN), read along `public.versionhandling.id_base`. The ancestor picker SHALL list only ancestors whose schema exists, with the direct mother as the default. A version without a mother SHALL not be compared, and the dialog SHALL say why. A generation that is a stage in the 'Stages' table of the oldest generation (stages are the children of the version holding the table) SHALL be labelled with its start year.

#### Scenario: Default ancestor
- **WHEN** the loaded version `v3` has the mother `v2` and the grandmother `v1` and the dialog opens
- **THEN** the ancestor picker offers `v2` and `v1`, with `v2` selected

#### Scenario: Missing schema ends the chain
- **WHEN** the grandmother's schema has been deleted
- **THEN** the picker offers only the mother

#### Scenario: Base version
- **WHEN** the loaded version has no mother
- **THEN** Run is refused with the message that the version has no parent version

#### Scenario: Stage label
- **WHEN** the mother is listed in the oldest generation's 'Stages' table with the start year 2030
- **THEN** its legend entry reads `<mother> (2030)`

### Requirement: Origin generation of line pieces
Each line of the loaded version SHALL be cut into pieces. Each piece SHALL get the oldest generation from which on it lies, without a break, within the tolerance (default 0.5 m) of a line of the same network (`lines.network`). An old line SHALL cover a piece only where it runs along it: an overlap of at most 4 tolerances (60 % of a shorter piece), as of a crossing or a branch touching the line, SHALL be no cover. A part outside the cover shorter than the tolerance SHALL count as covered. Matching SHALL be by geometry, never by `id`.

#### Scenario: Extension after a topology rebuild
- **WHEN** the child's topology was rebuilt (all line ids new) and it adds a 120 m branch to the mother's network
- **THEN** the pieces of the mother's network get g0, the 120 m branch gets g1, and their total length equals the child's network length

#### Scenario: Re-segmented line
- **WHEN** a child line runs 60 m along a mother line and continues 40 m beyond its end
- **THEN** the line yields a 60 m piece of g0 and a 40 m piece of g1

#### Scenario: Removed and added again
- **WHEN** a line exists in g0, is missing in g1 and is back in g2
- **THEN** its piece in g2 gets generation g2

#### Scenario: Two networks in one street
- **WHEN** a new line of network 2 runs 0.3 m beside an old line of network 1
- **THEN** the line's piece is new, not matched to the line of network 1

#### Scenario: Short line along an old one
- **WHEN** a 1.5 m line of the loaded version lies along a line of every older generation
- **THEN** its piece gets g0

### Requirement: Matching of customers and plants
Customers and plants SHALL be matched to the nearest point of the older generation within the point tolerance (default 2 m), at most one partner each. A point without a partner SHALL be new in its generation.

#### Scenario: New customer
- **WHEN** the child has a customer 15 m from every customer of the mother
- **THEN** it is marked as new in the child's generation

#### Scenario: Customer with a new id at the same place
- **WHEN** a customer of the child lies 0.5 m from a mother's customer with another id
- **THEN** both are matched and the customer is not new

### Requirement: Removed elements
For each pair of consecutive generations (gk, gk+1), the line parts of gk outside the tolerance of gk+1's lines and the customers and plants of gk without a partner in gk+1 SHALL be shown as removed in gk+1, dashed, in gk+1's color.

#### Scenario: Removed branch
- **WHEN** a branch of the mother is missing in the child
- **THEN** the layer of removed elements holds the branch, dashed, in the child's color

### Requirement: Changed elements of the picked pair
Between the loaded version and the generation picked for the results, the comparison SHALL mark pieces whose pipe bundle differs from their partner's (with Δd of the chosen pipe sequence), customers whose template or load differs, and plants whose template differs.

#### Scenario: Larger pipe
- **WHEN** a piece's partner line has DN80 and the piece DN100 in the chosen sequence
- **THEN** the piece is in the changed layer with Δd equal to the difference of the inner diameters

#### Scenario: Other customer template
- **WHEN** a matched customer uses another template than its partner
- **THEN** it is marked as changed (template)

### Requirement: Comparison layers
A run SHALL replace the QGIS layer group "Version comparison" with memory layers: line pieces by generation (a color ramp with one step per generation), new customers and plants, removed elements, changed elements and, if comparable, result differences. Nothing SHALL be written to the database.

#### Scenario: Second run
- **WHEN** Run is pressed twice
- **THEN** the project holds one group "Version comparison" with the layers of the second run

#### Scenario: Database untouched
- **WHEN** a comparison runs
- **THEN** no table, column or other object is created or changed in any schema

### Requirement: Result differences
The dialog SHALL compute result differences between the loaded version and one generation of the chain (default: the mother) per matched element: minimum supply temperature and minimum differential pressure at customers, and the pipe heat loss over the simulated time, with a selectable statistic (min, mean, max; sum for energies). Only quantities whose result tables exist in both versions SHALL be offered. New elements SHALL have no difference. When the two versions' results differ in basis, in simulated days or in the weeks of `periods.json`, no result layer SHALL be made and the dialog SHALL give the reason.

#### Scenario: Lower supply temperature
- **WHEN** a matched customer's minimum supply temperature is 62 °C in the loaded version and 65 °C in the mother
- **THEN** its difference is −3 K

#### Scenario: Output only in one version
- **WHEN** the loaded version has `line_s_qamb` and the mother does not
- **THEN** the pipe heat loss is not offered

#### Scenario: Different coverage
- **WHEN** the loaded version has full-year results and the mother representative periods
- **THEN** no result layer is made and the dialog names the two bases

### Requirement: Table of the generations
The Table tab SHALL show one row per generation with:
- trench length added and removed
- customers added and removed, plants added
- the connected load added (sum of the new customers' `*load_w` attributes, kW)
- the key figures of `version_kpis` with its results basis
- the NPV computed fresh

The NPV of every generation with results SHALL be computed with the active economic scenario and the same inputs (the loaded version's Version NPV inputs, or the defaults), as the Version NPV dialog computes it, each generation as its own network. A generation without enough results SHALL show "not simulated". The header SHALL name the scenario with its interest rate and period (the scenarios have no price year).

#### Scenario: Same as Version NPV
- **WHEN** the loaded version is evaluated in the Version NPV dialog and in the comparison with the same scenario and inputs
- **THEN** both NPVs are equal

#### Scenario: Ancestor not simulated
- **WHEN** the mother has no results
- **THEN** its row shows the network figures and "not simulated" in the NPV and result columns

### Requirement: Comparison report
The Report button SHALL write an HTML report of the last comparison (`writeReport` kind `comparison`) under `versions/<version>/reports/` and open it. The report SHALL contain the chain, the tolerances, the scenario, the table of the generations and the list of new, removed and changed elements.

#### Scenario: Report after a run
- **WHEN** a comparison has run and Report is pressed
- **THEN** a file `comparison_<timestamp>.html` is written and opened, and it holds the table of the run

### Requirement: Non-modal dialog in Results & visualization
The button Compare versions (`btn_compareVersions`) in the Map group of the tab Results & visualization SHALL open a non-modal dialog with the ancestor, the tolerances and Run at the top, the tabs Map and Table, and the button Report. The run SHALL execute as a background task with progress, and QGIS SHALL stay usable while it runs.

#### Scenario: Map stays usable
- **WHEN** a comparison runs
- **THEN** the map can be panned and the progress names the current step

#### Scenario: Changing the quantity
- **WHEN** the result quantity is changed after a run
- **THEN** only the result layer is redrawn and the geometric comparison is not repeated

### Requirement: Pipe diameter style compared with the parent version
The option "compare with parent version" of the pipe diameter style SHALL take each line's parent diameter from the parent line with the longest overlap within the tolerance, by geometry. A line without such a partner SHALL be categorized as "no pipe in parent version".

#### Scenario: Child with a rebuilt topology
- **WHEN** the child's topology was rebuilt with the same geometry and no pipe changed
- **THEN** every line is categorized as Δd_i = ±0 mm

### Requirement: MCP tool compare_version_chain
The read tool `compare_version_chain(ancestor, scenario_id)` SHALL return the chain, the table of the generations and the geometric summary per generation, without geometries, computed by the same function as the dialog. The tool `compare_versions` SHALL stay unchanged.

#### Scenario: Same as the dialog
- **WHEN** the tool and the dialog compare the same chain with the same scenario
- **THEN** the trench lengths, customer counts and NPVs are equal
