## ADDED Requirements

### Requirement: Flexible and plastic pipes checked
"Calculate statics" SHALL check every model pipe whose system type is `flexible_plastic`, `flexible_metal` or `bare_plastic`, per carrier, without an FE model, in the same run as the rigid pipes. A check whose input is missing (no series, no pressure ratings, no material values) SHALL be reported without a verdict and with the reason; values of another series SHALL NOT be used. Every limit SHALL name its source (the isoplus catalogue chapter 3 by section and page, DIN 16893 for the pressure ratings, ISO 13760 for Miner's rule, or the parameter).

#### Scenario: Network with flexible service lines
- **WHEN** a network has rigid lines and isopex service lines
- **THEN** the rigid lines have their steel results and every isopex line has a row in `statics_result_flexible`, none is listed as skipped

#### Scenario: Series without ratings
- **WHEN** a flexible plastic pipe's series has no pressure ratings
- **THEN** its lifetime has no verdict and the reason names the missing ratings, while its temperature and pressure checks have verdicts

### Requirement: Temperature and pressure limits
The highest simulated temperature of a carrier (all segments, also the period tables), else the design temperature, SHALL be checked against the series' `t_max_peak_c`; without simulation results the design temperature SHALL also be checked against `t_max_continuous_c`; the lowest simulated temperature against `t_min_c` where it is set. The highest simulated pressure, else the design pressure, SHALL be checked against the pipe's `p_max_bar`. Each check SHALL give a finding with value, limit and source when it fails.

#### Scenario: Peak above the limit
- **WHEN** an isopex pipe's simulated temperature reaches 97 °C
- **THEN** the pipe fails `flex_temperature_peak` with value 97 and limit 95

#### Scenario: Pressure above the pipe's limit
- **WHEN** an isopex H pipe (`p_max_bar` 6) has a simulated maximum of 6.5 bar
- **THEN** the pipe fails `flex_pressure` with value 6.5 and limit 6

### Requirement: Lifetime of plastic pipes
For flexible and bare plastic pipes with pressure ratings, the lifetime SHALL follow Miner's rule (ISO 13760): the simulated hours per carrier and segment in 1 K temperature classes, a period run weighting each week by its hours' weights; for each class the permissible time at the operating pressure (simulated maximum, else the design pressure) from the ratings, log10 of the time interpolated linearly against the pressure between the rating years and linearly in temperature between the rating temperatures; Miner's sum per year D = Σ hᵢ / (8760 · tᵢ). The segment with the largest D SHALL govern. Without simulation results the design temperature SHALL count for the whole year. Below the lowest rating temperature the lowest column SHALL apply; above the highest rating temperature or above `t_max_peak_c` the permissible time SHALL be zero. The lifetime 1/D SHALL be checked against `fatigue_service_life_a`, the utilisation SHALL be service life · D, and no safety factor SHALL be added to the ratings. A time outside the table's years SHALL be marked as extrapolated.

#### Scenario: Continuous operation at a rating point
- **WHEN** an isopex H pipe runs 80 °C all year at 7.7 bar (the 10-year rating at 80 °C)
- **THEN** its lifetime is 10 years, its utilisation 3.0 with a 30-year service life, and it fails `flex_lifetime`

#### Scenario: Low pressure extrapolated
- **WHEN** an isopex H pipe runs 70 °C all year at 6 bar, below the 50-year rating of 8.5 bar
- **THEN** its lifetime is above 30 years, it passes, and its row is marked extrapolated

#### Scenario: Representative weeks
- **WHEN** a period run has a winter week at 85 °C weighted 26 and a summer week at 65 °C weighted 26
- **THEN** each week's hours count 26 times in the temperature classes, and the result equals that of a year with those hours

### Requirement: Axial stress of flexible metal pipes
For flexible metal pipes the axial stress SHALL be limited by soil friction: per straight run between free ends (junctions, line ends, transitions and bends with a deflection of at least `flex_free_end_angle_deg`), σ = min(E·α·ΔT, f · L/2 / A), with f the axial friction per metre of EN 13941-1 eq. (8) for the section's cover, soil and casing with the upper friction coefficient, L the run length, A the carrier's area, E and α of the carrier material and ΔT the design temperature minus the laying temperature. A run with branches SHALL take its total length. σ SHALL be checked against the series' `sigma_ax_max_n7mm2`.

#### Scenario: Short house connection
- **WHEN** an isoflex 28 run of 8 m between two 90° bends runs at 120 °C laid at 10 °C
- **THEN** σ is the friction value f · 4 m / A, below E·α·ΔT, and the run passes against 150 N/mm²

#### Scenario: Long straight run
- **WHEN** an isoflex 28 run is 150 m straight at the same temperatures
- **THEN** σ reaches E·α·ΔT (about 261 N/mm²) and the run fails `flex_axial_stress` against 150 N/mm²

### Requirement: Transitions to rigid pipes
A model node joining a rigid and a non-rigid pipe SHALL be a transition. Its rigid end's largest axial and lateral displacement over the steel run's load steps and friction cases SHALL be checked against `transition_max_movement_mm`; while that parameter's source is "to be confirmed" the finding SHALL report the movement without a verdict. Where a non-rigid pipe leaves a tee through a rigid stub, the rigid length from the tee to the transition SHALL be checked against `transition_min_rigid_m` (isoplus 3.7: 2.50 m). Without a converged steel part at the transition, the movement SHALL be reported as not calculated. The finding "connection to a non-rigid pipe not calculated" SHALL no longer be written.

#### Scenario: Movement reported before a limit is set
- **WHEN** a rigid line ends at an isopex line and its end moves 18 mm axially, with `transition_max_movement_mm` still "to be confirmed"
- **THEN** the transition has a finding with the movement 18 mm and no verdict

#### Scenario: Rigid stub too short
- **WHEN** an isopex branch leaves a tee through a rigid stub of 1.2 m
- **THEN** the transition fails `transition_rigid_piece` with value 1.2 and limit 2.5

### Requirement: Flexible results
A calculation SHALL write `statics_result_flexible` (one row per non-rigid model pipe and carrier: geometry, line, system type, series, highest temperature and its source, pressure and `p_max_bar`, lifetime, Miner's sum per year, extrapolated, run length, axial stress and its limit, utilisation, governing check) together with the other result tables, and the findings into `statics_result_findings`, each with the location of its model node or, without one, the middle of its model pipe. The report SHALL have a section "Flexible and plastic pipes" with the counts, the five worst pipes, the transitions and the assumptions (free-end angle, open movement limit). New versions SHALL get the table from `DB_versionTablesDefault.txt`, existing versions on load.

#### Scenario: Old version
- **WHEN** a version created before this change is loaded
- **THEN** `statics_result_flexible` exists and is empty, and earlier results are out of date

#### Scenario: Report section
- **WHEN** a calculation checks five isopex lines and finds one too short rigid stub
- **THEN** the report has the section "Flexible and plastic pipes" with five pipes and the transition finding
