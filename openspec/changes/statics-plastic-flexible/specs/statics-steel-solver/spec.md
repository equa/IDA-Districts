## MODIFIED Requirements

### Requirement: Calculate statics
"Calculate statics" SHALL calculate the rigid steel pipes (single and twin) of the loaded version's statics model and check the flexible and plastic pipes after capability `statics-flexible`. It SHALL refuse a model whose state is not current and name the reason. The calculation SHALL run as a background task with progress and cancel on its own DB connection, and SHALL write its results in one transaction at the end. A cancelled or failed calculation SHALL leave the previous results unchanged. Pipes that are neither rigid steel nor checkable by `statics-flexible` SHALL be skipped and listed; a rigid pipe that meets a non-rigid pipe at a junction SHALL get a free end there, and that node SHALL be checked as a transition by `statics-flexible`.

#### Scenario: Model out of date
- **WHEN** a line is moved after the statics model was built and the user starts "Calculate statics"
- **THEN** nothing is calculated and the message says the statics model is out of date

#### Scenario: Cancelled run
- **WHEN** a version has results and the user cancels a new calculation
- **THEN** the previous results are still there and unchanged

#### Scenario: Flexible line checked
- **WHEN** a network has rigid lines and one isopex service line on a tee
- **THEN** the rigid lines have results, the isopex line has a row in `statics_result_flexible` and is not listed as skipped, and the tee is checked as a transition instead of getting the finding "connection to a non-rigid pipe not calculated"

### Requirement: Results and result state
A calculation SHALL store `statics_result_run` (time, model fingerprint, parameters used, summary, status), `statics_result_elements` (per element, carrier, load step and friction case: stresses, stress intensification factor, utilisation, governing check), `statics_result_nodes` (displacements, axial force, pads), `statics_result_findings` (rule, severity, element or node, values with limit and source, text) and `statics_result_flexible` (capability `statics-flexible`). The result state SHALL be missing without a run, out of date when the model is not current, its fingerprint differs from the run's, or the statics parameters, the material values or the series' allowed axial stress changed since the run, and current otherwise. New versions SHALL get the tables from `DB_versionTablesDefault.txt`, existing versions on load, child versions with their rows through the schema copy.

#### Scenario: Model rebuilt after a run
- **WHEN** the model is built again with a changed line after a calculation
- **THEN** the result state is out of date

#### Scenario: Old version loaded
- **WHEN** a version created before this change is loaded
- **THEN** the five result tables exist afterwards, the new one is empty, and earlier results are out of date

### Requirement: Statics report
After a calculation the plugin SHALL show a report with the edition of EN 13941-1, the parameters used and their sources, the counts of pipes, elements and parts, the project class per section (Figure 1, and the applied class where an override raises it), the skipped lines, the parts not converged, the findings by rule with their clause, the pads, the fatigue section of capability `statics-fatigue` and the section "Flexible and plastic pipes" of capability `statics-flexible`. Report texts SHALL be translated (de/en).

#### Scenario: Report after a run
- **WHEN** a calculation finishes with two findings
- **THEN** the report lists both with their limits and clauses, names EN 13941-1:2019+A1:2021 and has the section "Fatigue (B1)" instead of the note "fatigue not checked"

#### Scenario: Report with flexible pipes
- **WHEN** a calculated network has isopex service lines
- **THEN** the report has the section "Flexible and plastic pipes" and the isopex lines are not in the list of skipped lines
