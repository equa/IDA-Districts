## ADDED Requirements

### Requirement: Plant concepts of a version
A version SHALL hold plant concepts in `plant_concepts.json`: each with a name, a description and a list of features (type, id, template, parameters), where this change admits energy plants only. A concept SHALL give each listed plant a template of the project and MAY set values of the template's mapped parameters. The base design SHALL be concept 0 and not editable. A concept naming a plant that no longer exists SHALL be shown as invalid and skipped by a run, naming the plant.

#### Scenario: Heat pump instead of a boiler
- **WHEN** the user creates a concept giving plant 3 the template of an air heat pump with `QRat = 800000`
- **THEN** `plant_concepts.json` holds the concept with plant 3, the template and the parameter

#### Scenario: Plant deleted
- **WHEN** plant 3 is deleted after a concept named it
- **THEN** the concept is shown as invalid with plant 3 named and the run skips it

### Requirement: Concepts in the sensitivity tab
The sensitivity tab SHALL list the concepts with a checkbox (part of the analysis or not) and the actions new, edit, copy and delete; "edit" SHALL open a concept dialog with the concept's plants, their templates and a table of the mapped parameters of each chosen template. The dialog SHALL offer only templates that provide every connection of the plant they replace (matched by connection type and sequence) and SHALL name why another template is not offered.

#### Scenario: Template with another connection layout
- **WHEN** a plant template has no return connection of the replaced plant's layout
- **THEN** the concept dialog does not offer it and names the missing connection

### Requirement: Standalone estimate of a concept
For every checked concept the estimate SHALL invoke and simulate its plants standalone, with the source "latest simulation run" of the base version on every connection whatever the template says, once per representative period of the base run (once for a full-year run), and SHALL compute the concept's NPV as the base evaluation with, for the replaced plants only, the investment and replacements of the concept's components, their maintenance and the plants' energy per carrier weighted by `periods.json`. Pipes, trench, network pumps, losses and penalties SHALL stay those of the base run, and the results SHALL say so. The run SHALL show the number of standalone simulations before it starts.

#### Scenario: Two concepts over four periods
- **WHEN** two concepts are checked and the base run used four representative weeks
- **THEN** the run announces eight standalone simulations, and each concept's energy costs are the weekly results weighted by `periods.json`

#### Scenario: Base version without results
- **WHEN** the base version has no network results
- **THEN** the estimate of the concepts refuses and asks for a simulation of the base version

### Requirement: Deviation check
The estimate SHALL compare, per concept and hour outside the start-up days, the supply temperature and the heat delivered by the concept's plants with the base run, at the time steps of the concept's run, and SHALL flag the concept "needs validation" when the supply temperature of a connection is more than 1 K below the base in more than 5 % of the hours while the connection carries more than 1 % of the plant's peak flow in the base run, or the heat over the weighted year is more than 2 % below the base. The three thresholds SHALL be run settings with these defaults and saved with the results.

#### Scenario: Heat pump misses the supply temperature
- **WHEN** a concept's heat pump delivers its supply temperature 3 K below the base in 8 % of the hours
- **THEN** the concept is flagged "needs validation" with the share of hours shown

#### Scenario: The base plant as its own concept
- **WHEN** a concept keeps a plant on its own template and one of its supply connections carries almost no flow
- **THEN** the concept is not flagged

### Requirement: Entries of a concept's template
When a concept picks a template, its component and energy-use entries SHALL be detected into the project's `components.json` and `energyUse.json` if missing, marked as used only by concepts while no plant of the loaded version uses the template; the component and energy-use dialogs SHALL show the mark.

#### Scenario: New template in a concept
- **WHEN** a concept picks a heat pump template that no plant uses
- **THEN** its heat pump entry and its electricity entry appear in the lists, marked as used only by concepts
