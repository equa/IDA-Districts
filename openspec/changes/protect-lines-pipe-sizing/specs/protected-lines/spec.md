## ADDED Requirements

### Requirement: Protected line list in the pipe sizing dialog
The pipe sizing dialog of the pre-processing tab SHALL have a section "Protected lines" with the list of line IDs, its buttons "+", "−" and "Add selected lines" behaving as in the cost optimization. When the dialog opens, the list SHALL be filled from `dynamic_sizing_protected_lines.json` of the loaded version, the list of the hydraulic balancing and the cost optimization; a missing file SHALL give an empty list. At every start the valid IDs SHALL be saved to this file. The texts and the info text of the dialog SHALL have a German translation.

#### Scenario: List of the hydraulic balancing
- **WHEN** lines 12 and 15 were protected in the hydraulic balancing of the loaded version
- **THEN** the pipe sizing dialog opens with 12 and 15 in its list

#### Scenario: Saved at the start
- **WHEN** line 20 is added in the pipe sizing dialog and the sizing starts
- **THEN** the version's file holds 20 and the hydraulic balancing dialog opened afterwards shows it

### Requirement: Entries are checked at the start of the pipe sizing
The pipe sizing SHALL NOT start, and SHALL show an error naming the entries, if an entry of the list is not a positive integer. IDs that are no line of the sized network SHALL be named in an info and not protected in this run; they SHALL stay in the list and the file.

#### Scenario: Text entry
- **WHEN** the list holds "12a"
- **THEN** the sizing does not start and the error names "12a"

#### Scenario: Line of another network
- **WHEN** the list holds 900, line 900 belongs to network 2 and network 1 is sized
- **THEN** the sizing runs, an info names 900, and 900 stays in the list

### Requirement: Protected lines keep their pipe bundle in the pipe sizing
In both sizing modes ("energy demand of the customers" and "energy demand of the lines") a protected line SHALL keep its pipe bundle, in the result shown and after "Save"; all other lines of the network SHALL be sized as without protection. When the sizing generates the topology first, a line SHALL count as protected if it lies on a protected line of the version (matched by geometry, since the topology splits, merges and renumbers lines); a line that only touches a protected line at its end SHALL NOT count as protected.

#### Scenario: Topology mode
- **WHEN** the longest line of the network is protected with a pipe bundle the sizing would not choose and the sizing by the customers' energy demand is run and saved
- **THEN** every line on the geometry of the protected line has this pipe bundle

#### Scenario: Neighbouring line
- **WHEN** line 12 is protected and line 13 starts at the end of line 12
- **THEN** line 13 is sized
