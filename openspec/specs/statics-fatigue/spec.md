# statics-fatigue Specification

## Purpose
Fatigue check B1 of rigid steel pipes after EN 13941-1:2019+A1:2021 (6.7, 7.2.3): load cycles from the simulated temperatures by rainflow count with Table 14 as the floor, the stress range of the cycle cooling -> reheat with the pressure range, S-N curves 1 and 2 and Miner's sum with γ_fat of the project class, results per element and per pipe. Created by archiving change statics-fatigue.
## Requirements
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

### Requirement: Fatigue stress range
For each element and carrier of the two characteristic runs (lower and upper friction, action and material factors 1.0, EN 13941-1 7.2.3.1) the calculation SHALL take Δσ_a and Δσ_t, with the Annex C factors, between the end of the cooling and the end of the reheat, and the Tresca range max(|Δσ_a|, |Δσ_t|, |Δσ_a − Δσ_t|) over the fibres. The thermal range SHALL be scaled to 110 K by 110/ΔT_model, ΔT_model being the carrier's temperature difference between the two states. The hoop range of the pressure (simulated maximum minus minimum of |p|, without results the design pressure) with i_ap, and its axial part in a restrained pipe, SHALL be added in phase with the sign that gives the larger range, unscaled. The thermal part, the pressure part and ΔT_model SHALL be stored.

#### Scenario: Range of a straight restrained pipe
- **WHEN** a fully restrained straight pipe cycles between 10 °C and 120 °C without pressure change
- **THEN** its thermal range S_T equals E·α·110 K within 2 % and the pressure part is zero

#### Scenario: Scaling to 110 K
- **WHEN** a return pipe's model cycle runs from 10 °C to 65 °C (ΔT_model 55 K)
- **THEN** its stored thermal range is twice the range between the two states

#### Scenario: Pressure in phase
- **WHEN** a restrained straight DN 100 pipe (114.3 × 3.6 mm) has simulated pressures between 4 and 10 bar
- **THEN** the hoop range is 0.6·114.3/(2·3.6) ≈ 9.5 N/mm² and the pressure part of S is (1 − ν)·9.5 ≈ 6.7 N/mm² (the axial part ν·Δσ_t on the side of the thermal range)

### Requirement: S-N curves and Miner's sum
Every element SHALL use curve 1 of EN 13941-1 Figure 29, S = 5000·N^(−1/4) MPa (eq. 81); the elements touching a point with a closed one-time compensator SHALL use curve 2 (fillet welds) with m = 4 and k = 3570 MPa, the lower envelope of curve 2 traced from Figure 29 between N = 100 and 10 000, its source naming the tracing. N = (k/S)⁴ (eq. 72), damage D = N₀/N and utilisation D·γ_fat (eq. 71) with γ_fat = 5, 6.67, 10 for project class A, B, C (Table 15). The project class SHALL be the class of Figure 1 for the section, raised by the section override `project_class`; an override below the computed class SHALL be ignored and reported. A utilisation above 1 SHALL give the finding `b1_fatigue` with S, N₀ and its source, the curve, γ_fat and the clause; B1 SHALL enter the element's governing check.

#### Scenario: Bend fails B1
- **WHEN** a bend element in class B has S = 600 N/mm² and N₀ = 500
- **THEN** N = (5000/600)⁴ ≈ 4823, D ≈ 0.104, the utilisation is about 0.69 and the check passes

#### Scenario: Higher class from the override
- **WHEN** the same element lies in a section whose override sets `project_class` C
- **THEN** γ_fat is 10, the utilisation is about 1.04 and the finding `b1_fatigue` names class C from the override

#### Scenario: Override below the computed class
- **WHEN** a section of computed class B has the override `project_class` A
- **THEN** γ_fat stays 6.67 and the report lists the ignored override

#### Scenario: Compensator weld
- **WHEN** a closed one-time compensator lies between two elements
- **THEN** both elements use curve 2 and their rows name it

### Requirement: Fatigue results
`statics_result_elements` SHALL hold, in the rows of the two characteristic runs, `fatigue_s_thermal_n7mm2`, `fatigue_s_pressure_n7mm2`, `fatigue_dt_model_k`, `fatigue_cycles`, `fatigue_cycles_source`, `fatigue_curve`, `gamma_fat`, `fatigue_damage` and `fatigue_utilisation`; existing versions SHALL get the columns on load. The report SHALL have a section "Fatigue (B1)" with N₀ per line, its source and the Table 14 end, the five elements with the highest utilisation, the computed and applied project class per section, and the notes that fixing bars of twin pipes and high cycle fatigue (B2) are not checked. Report texts SHALL be translated (de/en).

#### Scenario: Results after a run
- **WHEN** a calculation of a network with simulated temperatures finishes
- **THEN** every element row of the two characteristic runs has the fatigue columns filled and the report names the source of N₀ per line

#### Scenario: Old version loaded
- **WHEN** a version with result tables from before this change is loaded
- **THEN** `statics_result_elements` has the fatigue columns, empty in the old rows

