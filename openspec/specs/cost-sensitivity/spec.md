# cost-sensitivity Specification

## Purpose
Sensitivity analysis of the cost optimization: varied economic and run parameters, variant designs (one at a time, combinations, sample), a model-based estimate or a full optimization per variant, results as plots, tables and a map layer; and the pricing of the pipe losses when a bought carrier has no price. Created by archiving change cost-sensitivity.
## Requirements
### Requirement: Parameter table
The cost optimization dialog SHALL offer a table of sensitivity parameters (interest rate, period, start price and escalation per cost group, cost factors for pipes, trench and pumps, penalty prices, limits of a smaller pipe), each with its base value from the scenario and the run, a mode (absolute or relative) and a − and a + value; a row not marked as varied SHALL keep its base value in every variant.

#### Scenario: Relative interest variation
- **WHEN** the interest rate of 3 % is varied relatively with −50 % and +50 %
- **THEN** its variants use 1.5 % and 4.5 %

### Requirement: Variant designs
The analysis SHALL form the variants one at a time by default (the base and each varied parameter at its − and its + value), and optionally as all combinations of −, base and + or as a Latin-hypercube sample of a given size with a saved seed, and SHALL show the number of variants and the estimated duration before the start.

#### Scenario: Two parameters one at a time
- **WHEN** interest and electricity price are varied one at a time
- **THEN** the analysis has five variants: the base and four with one parameter changed

#### Scenario: Reproducible sample
- **WHEN** a sample of 20 variants is drawn twice with the same seed
- **THEN** both draws give the same variants

### Requirement: Scenario unchanged
A variant SHALL apply its values in memory; the economic scenario stored in the project SHALL stay unchanged.

#### Scenario: After an analysis
- **WHEN** an analysis with a varied interest rate has finished
- **THEN** the scenario in the project has its original interest rate

### Requirement: Estimate per variant
In the estimate mode the analysis SHALL start from the best iteration of the last run in the loaded version (every stage version for a run over stages), refuse with a reason when the versions no longer carry its pipes, and compute per variant the NPV of that design with the variant's values and one step of the cost model with them, giving the lines whose pipe changes and the estimated NPV after the step; the base variant SHALL reproduce the NPV of the best iteration.

#### Scenario: Base variant
- **WHEN** the estimate runs the base variant
- **THEN** its NPV equals the NPV of the best iteration of the run

#### Scenario: Pipes changed after the run
- **WHEN** a line's pipe was changed after the run and the estimate is started
- **THEN** the dialog refuses and names the reason

### Requirement: Full optimization per variant
In the full mode the analysis SHALL run a cost optimization per variant with the dialog's settings and the variant's values into new child versions, one after another, load the base version again after each run, and keep the finished variants when stopped.

#### Scenario: Stop during the third variant
- **WHEN** the user stops the analysis during the third of five full optimizations
- **THEN** the third run ends after its current step, the base version is loaded again and the result holds the finished variants

### Requirement: Results
The analysis SHALL save its inputs and results in `sensitivity.json` of the version and show, in the dialog and the report, a parallel-coordinates plot of the varied parameters and the results, a tornado chart of the NPV swing per parameter (rank correlations for combinations and samples), a table of the variants, a table of the lines whose pipe changes and a map layer of the share of variants changing each line's pipe (per stage for a run over stages).

#### Scenario: One line flips at high interest
- **WHEN** at the + interest the step makes line 114 smaller and no other variant changes it
- **THEN** the flip table lists line 114 with its base pipe and the smaller pipe at + interest, and the map layer shows line 114 with the share 1 / number of variants

### Requirement: Carrier without a price
When the plants (or, for the whole system, the customers) buy a carrier that has no price in the scenario, the evaluation SHALL price the pipe losses with the price curves instead of counting the bought energy as free, the start of the cost optimization SHALL warn, and the reports SHALL name the reason.

#### Scenario: Boilers without a fuel price
- **WHEN** the plants buy fuel and the scenario has no fuel price
- **THEN** the NPV contains the pipe losses priced with the curves, the plant energy is shown for information and the start log names fuel

### Requirement: Validation of an estimate by simulation
The results of an estimate SHALL offer a validation that simulates, for each chosen variant whose step changes pipes, the pipes of the estimate's basis plus that variant's step with the variant's values. The user SHALL choose all variants with a step, the selected variant or the variants passing the filter, and SHALL see the number of simulations and the estimated duration before the start. Variants whose step changes no pipe SHALL NOT be simulated and SHALL be marked "not simulated".

#### Scenario: Only variants with a step are simulated
- **WHEN** an estimate of five variants changes pipes in three of them and the user validates all variants
- **THEN** three simulations run and the other two variants are marked "not simulated"

#### Scenario: Validation of the selected variant
- **WHEN** the user selects one variant in the parallel coordinates and validates the selected variant
- **THEN** only that variant is simulated

#### Scenario: Analysis without saved steps
- **WHEN** the user validates an estimate saved before the steps were saved
- **THEN** the dialog refuses and asks to run the estimate again

### Requirement: Validation versions
Each validated variant SHALL be simulated in kept child versions `<version>_v<k>`, one per stage version in a run over stages, linked in the version handling like the versions of a cost optimization over stages. The variants SHALL run one after another, the base version SHALL be loaded again after each, and a stop SHALL keep the finished variants. The validation SHALL refuse when the pipes of the versions no longer match the estimate's basis.

#### Scenario: Child version holds the step
- **WHEN** variant 2 of an estimate makes line 114 smaller and is validated
- **THEN** version `<version>_v2` holds the smaller pipe on line 114, the other lines keep the pipes of the best iteration, and the base version is loaded again afterwards

#### Scenario: Pipes changed after the run
- **WHEN** a line's pipe was changed after the run and the user starts the validation
- **THEN** the dialog refuses and names the reason

### Requirement: Validation results
For each validated variant the analysis SHALL save and show, in the dialog and the report, the NPV of the basis design, the forecast NPV after the step, the simulated NPV, the error in € and %, whether the simulation confirms the step (simulated NPV below the NPV of the basis design), the change of the present value of the comfort penalties against the basis design, the lines over a limit (specific pressure loss or velocity at the simulated peak flow above the run's limits, plant pressure above the least p_max of the pipes in use) and its versions, together with a plot of the forecast change against the simulated change with a diagonal. The parallel coordinates and the tornado chart SHALL keep the forecast values.

#### Scenario: Forecast too optimistic
- **WHEN** the forecast of a variant's step is −2'500 € and the simulation gives +2'600 €
- **THEN** the validation table shows the error of 5'100 €, the step as not confirmed, and the plot shows the variant's point above the diagonal

#### Scenario: Step with a new comfort violation
- **WHEN** a validated step lowers the NPV but a customer gets a new comfort violation
- **THEN** the step is shown as confirmed and the comfort penalty change is positive

