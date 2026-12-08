# component-costs Specification

## Purpose
The costs of the plant and substation equipment in the NPV: a component list per project detected from the templates, a size per component and feature (parameter, formula, simulated peak or count, with the parameter mapping), its cost from the active scenario's component type or an override, stage rules for staged networks, a start check and the component tables of the reports.
## Requirements
### Requirement: Component list
The project SHALL hold a list of costed components, detected from the plant and customer templates and editable by the user. Each entry SHALL have a stable name, the feature kind, the template, the component, its component type, its size source (parameter, formula of parameters, simulated peak or count) and its stage rule ("grows in steps" or "sized for all stages"). Valves and expansion vessels SHALL NOT be proposed, because the substation and plant prices include them; the network pumps SHALL remain the single pump item of the evaluation.

#### Scenario: Detection of a substation's heat exchanger
- **WHEN** a customer template contains a component of type hx with QRat = 100'000 W
- **THEN** the list proposes an entry of type heat exchanger with the size parameter QRat (100 kW) and the stage rule "sized for all stages"

#### Scenario: Ideal boiler
- **WHEN** a plant template contains a BOIL1CIRC whose QMax is the default 99'999 kW
- **THEN** the list proposes the plant's simulated peak heat into the network as the boiler's size

### Requirement: Size of a component
A component's size SHALL be its rating parameter or formula evaluated from the feature's parameter values (the template's values overlaid with those the parameter mapping gives the feature), its simulated peak, or its count, by the entry's size source. A component whose size cannot be determined SHALL be costed at 0, and the start check of the cost optimization and the reports SHALL name it.

#### Scenario: Heat pump size from a formula
- **WHEN** a heat pump entry has the formula Q_cond_1 · nUnits and the template sets Q_cond_1 = 8 kW and nUnits = 2
- **THEN** its size is 16 kW

#### Scenario: Substation sized by the parameter mapping
- **WHEN** the parameter mapping sets QRat of the substation to the customer's attribute load_w, 30000 for one customer and 80000 for another
- **THEN** their substations are sized 30 kW and 80 kW

#### Scenario: Missing parameter
- **WHEN** an entry's parameter does not exist in its template
- **THEN** the entry is costed at 0 and the report names it as without size

### Requirement: Cost of a component
The investment of a component SHALL be a + b · size^n of its type in the scenario times the scenario's component cost factor, with the type's maintenance and lifetime, unless an override of the scenario names that component (and optionally one feature), whose investment, maintenance and lifetime replace the type's values where given. The component dialog SHALL show the types and the overrides of the chosen scenario. New scenarios SHALL get example costs for every type; scenarios created before this change SHALL get the types without costs, named by the start check and the reports.

#### Scenario: Override of one heat exchanger
- **WHEN** an override sets the investment of the heat exchanger of customer 12 to 10 €
- **THEN** that heat exchanger costs 10 € and every other heat exchanger costs its type's function

### Requirement: Components in the NPV and the cost model
Every simulated NPV of the cost optimization and of the network report SHALL contain one investment item per component entry, its cost the sum over the features of its template, with its replacements, residual value and maintenance in the parts investment, residual value and maintenance. The cost model's step SHALL change only the pumps' costs and treat the other components as constant.

#### Scenario: Forty substations
- **WHEN** 40 customers use a template with one heat exchanger costing 3'000 €
- **THEN** the NPV's investment contains 120'000 € for the heat exchangers in year 0

#### Scenario: Step of a pipe
- **WHEN** the cost model values a smaller pipe on a line
- **THEN** the ΔNPV contains the change of the pumps' costs and no change of the heat exchangers, boilers or heat pumps

### Requirement: Components over stages
In a network built in stages, a component SHALL be bought at the start of the stage it first appears in. With the stage rule "grows in steps", a later stage with a larger size SHALL buy the cost difference f(new) − f(old) at its start; with "sized for all stages", the component SHALL be bought once at its first appearance for its largest size over its stages.

#### Scenario: Plant grows in stage 2
- **WHEN** a boiler with the rule "grows in steps" needs 500 kW in stage 1 and 700 kW in stage 2 from year 10
- **THEN** f(500 kW) is bought in year 0 and f(700 kW) − f(500 kW) in year 10

#### Scenario: Heat exchanger of a new customer
- **WHEN** a customer appears in stage 2 from year 10 with a heat exchanger sized for all stages
- **THEN** its heat exchanger is bought in year 10

### Requirement: Components in the reports
The cost optimization report and the network report SHALL show, per component type, the entries, the features, the size with its source, the cost function, the investment and the maintenance, mark overrides, name entries without size or costs, and list each component's purchases and enlargements in the purchase table.

#### Scenario: Size from representative weeks
- **WHEN** a boiler's size comes from the simulated peak of a run over representative weeks
- **THEN** the report names the size as the maximum of the simulated weeks

