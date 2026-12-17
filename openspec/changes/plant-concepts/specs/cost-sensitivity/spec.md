## ADDED Requirements

### Requirement: Concepts crossed with the variants
The analysis SHALL evaluate every estimated concept, including the base design as concept 0, under every variant of the analysis by re-pricing its results without another simulation, and SHALL save in `sensitivity.json` and show in the tab and the report, per concept, its plants, its deviation flag, the NPV of the base variant, the minimum, median and maximum NPV over the variants, the share of variants in which it has the lowest NPV, and the variants in which the concept with the lowest NPV differs from that of the base variant.

#### Scenario: Ranking flips with the electricity price
- **WHEN** the heat pump concept has the lowest NPV in the base variant and the boiler concept at + 30 % electricity price
- **THEN** the report lists the + 30 % electricity variant as a flip with both concepts named, and the win shares of both concepts are below 100 %

#### Scenario: Old analysis
- **WHEN** a `sensitivity.json` saved before this change is loaded
- **THEN** the results show as before, without a concept section

### Requirement: Validation of a concept
The validation SHALL offer (concept, variant) pairs besides the variants. A validated pair SHALL be simulated in a kept child version `<version>_v<k>` where the concept's plants have their templates and the concept's parameter values as the features' mapped values, with the variant's values, and the validation results SHALL compare the concept's estimated NPV with the simulated NPV in € and %.

#### Scenario: Heat pump concept validated
- **WHEN** the user validates the heat pump concept at the base variant
- **THEN** version `<version>_v<k>` has plant 3 on the heat pump template with the concept's `QRat`, and the validation table shows the estimated and the simulated NPV of the concept with the error
