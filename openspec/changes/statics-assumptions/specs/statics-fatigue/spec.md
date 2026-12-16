## MODIFIED Requirements

### Requirement: Load cycles
The calculation SHALL give every steel pipe and carrier a number of equivalent full cycles N₀ at ΔT_ref = 110 K for the service life `fatigue_service_life_a` (EN 13941-1 6.7.2, eq. 70, m = 4). Where simulated temperatures exist (`line_s_temp$<seq>`, also `<table>_period<k>`), each segment's series SHALL be counted by rainflow (ASTM E1049, half cycles of the residue as 0.5) and N₀ per year = Σ nᵢ·(ΔTᵢ/110)⁴, scaled from the simulated hours to 8760 h; in a period run each week SHALL be counted on its own and weighted by the sum of its hours' weights (`periods.json`) divided by its hours. The segment with the largest N₀ SHALL govern the pipe; a twin pipe SHALL take the larger N₀ of its carriers. N₀ SHALL NOT be lower than Table 14 for the line type of the pipe's section (`transmission_pipe` transmission, `service_pipe` and `customer_pipe` house connection, every other type and no type distribution): the lower end where a count exists; without simulation results the upper end when `fatigue_operation` is 0 (unknown or fluctuating) and the lower end when it is 1 (continuous or low temperature, Table 14 Note 1). For a service life between 30 and 50 years the columns SHALL be interpolated linearly, below 30 years the 30-year column and above 50 years the 50-year column scaled with the years SHALL apply. The source of N₀ (simulation, Table 14 lower end, Table 14 upper end) SHALL be kept.

#### Scenario: Rainflow count of a known series
- **WHEN** the series −2, 1, −3, 5, −1, 3, −4, 4, −2 is counted
- **THEN** the full and half cycles per range equal those of the rainflow example of ASTM E1049 (5.4.4)

#### Scenario: Night set-back below the floor
- **WHEN** a distribution pipe's simulated year has 365 cycles of 40 K and the service life is 30 years
- **THEN** the count gives about 190 cycles and N₀ is 250 with the source "Table 14 lower end"

#### Scenario: No simulation results
- **WHEN** a service pipe has no simulated temperatures and the service life is 30 years
- **THEN** N₀ is 2500 with the source "Table 14 upper end"

#### Scenario: Period run
- **WHEN** a period run has three weeks whose hours carry the weights 2000, 3000 and 3760
- **THEN** each week's count is multiplied by its weight sum divided by 168 and the three are added for the year

#### Scenario: Line type read from the model
- **WHEN** a version has one section of type `customer_pipe`, one of `transmission_pipe` and one of `distribution_pipe`, no simulation results, `fatigue_operation` 0 and a service life of 30 years
- **THEN** N₀ of their pipes is 2500, 250 and 500

#### Scenario: Continuous operation without results
- **WHEN** `fatigue_operation` is 1, no simulated temperatures exist and the service life is 30 years
- **THEN** N₀ of a house connection is 1000, of a distribution pipe 250 and of a transmission pipe 100, each with the source "Table 14 lower end"

#### Scenario: Operation with results
- **WHEN** a distribution pipe's count gives 320 cycles and `fatigue_operation` is changed from 0 to 1
- **THEN** N₀ is 320 with the source "simulation" in both cases
