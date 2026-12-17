# statics-steel-solver Specification

## Purpose
Statics of rigid steel pipes (single and twin) on the statics model after EN 13941-1:2019+A1:2021: loads, FE model on non-linear soil springs, laying methods, one-time compensators, load steps in three runs (lower friction, upper friction factored and characteristic), expansion pads, checks with limits that name their source (including fatigue B1, spec statics-fatigue), result tables and report. Created by archiving change statics-steel-solver, updated by statics-en13941 and statics-fatigue.
## Requirements
### Requirement: Calculate statics
"Calculate statics" SHALL calculate the rigid steel pipes (single and twin) of the loaded version's statics model. It SHALL refuse a model whose state is not current and name the reason. The calculation SHALL run as a background task with progress and cancel on its own DB connection, and SHALL write its results in one transaction at the end. A cancelled or failed calculation SHALL leave the previous results unchanged. Pipes that are not rigid steel (flexible, bare plastic) SHALL be skipped and listed; a rigid pipe that meets a skipped pipe at a junction SHALL get a free end there and a finding.

#### Scenario: Model out of date
- **WHEN** a line is moved after the statics model was built and the user starts "Calculate statics"
- **THEN** nothing is calculated and the message says the statics model is out of date

#### Scenario: Cancelled run
- **WHEN** a version has results and the user cancels a new calculation
- **THEN** the previous results are still there and unchanged

#### Scenario: Flexible line skipped
- **WHEN** a network has rigid lines and one isopex service line on a tee
- **THEN** the rigid lines have results, the isopex line is listed as skipped and the tee has a finding for the connection

### Requirement: Loads per pipe
For each pipe (each carrier of a twin) the calculation SHALL use the higher of the design value and the simulated maximum for temperature and pressure. Design values SHALL be the parameters `design_temperature_c`, `design_pressure_bar` and `laying_temperature_c`, overridden by `statics_sections` values stored in the model. The simulated maximum SHALL be taken over all times and segments of `line_s_temp$<seq>` and `line_s_p$<seq>` of the pipe's line and sequence, including the `_period<k>` tables. The lowest temperature of the cycle SHALL be the laying temperature. The results SHALL name the source of each value (parameter, section override, simulation).

#### Scenario: Simulation above design
- **WHEN** the design temperature is 120 °C and the simulated maximum of a supply pipe is 125 °C
- **THEN** that pipe is calculated at 125 °C with source simulation

#### Scenario: No results
- **WHEN** a version has no simulation results
- **THEN** every pipe is calculated at the design values and the report says the twin bending from a temperature difference is not included

#### Scenario: Section override
- **WHEN** a section override sets the design temperature to 90 °C and no results exist
- **THEN** the pipes of that section are calculated at 90 °C with source section override

### Requirement: Twin pipe
A twin pipe SHALL be one beam with the soil acting on its casing; both carriers SHALL deform with the casing (plane sections), with their offsets from the casing axis. A temperature difference between the carriers SHALL bend the twin. Each carrier's stress SHALL be computed from the axial strain, the curvature times its offset, and its own pressure.

#### Scenario: Equal temperatures
- **WHEN** both carriers of a straight restrained twin have 80 °C
- **THEN** both carriers have the same axial stress and the twin has no bending

#### Scenario: Temperature difference
- **WHEN** the carriers of a twin have 80 °C and 50 °C
- **THEN** the twin's axial strain is that of the mean temperature and the hotter carrier has the higher compressive stress

### Requirement: Soil
The axial friction per metre SHALL be F = μ·((1 + K0)/2·σ_v·π·D_c + G − γ·π·(D_c/2)²) (EN 13941-1 eq. 8) with K0 = 1 − sin φ′, σ_v by eq. (9)–(11) and G the weight of steel, water, foam and casing, mobilised over `axial_slip_m`. The lateral soil SHALL follow p/p_u = (v/v_u)/(0.15 + 0.85·v/v_u) (eq. 14) up to v_u and stay at p_u beyond, with p_u = γ·Z·K_q (eq. 16, K_q from Figure 10) and v_u from Table 12 (dense sand in the upper case if `sand_dense_upper`, loose sand in the lower case unless `sand_dense_lower`); PUR (E_PUR = `e_pur_mpa`), expansion cushion and soil SHALL act as springs in series (eq. 22). Upward movement SHALL be limited by Q = Gw + G + 2·S_F (eq. 40–42). Each load step SHALL be calculated with `friction_max` (stresses, forces) and with `friction_min` (displacements, legs, pads). Soil values SHALL come from the parameters, overridden by section.

#### Scenario: Friction by eq. (8)
- **WHEN** a straight DN 100 pipe with a 200 mm casing at 0.80 m cover runs 148 m between two expansion legs at 130 °C with μ 0.40 and rigid-plastic friction
- **THEN** its axial force at the centre is F·74 m with F from eq. (8), within ±2 %

#### Scenario: Lateral soil curve
- **WHEN** a pipe with Z = 1.0 m and D_c = 0.2 m in sand with φ′ 32.5° moves sideways by v_u
- **THEN** the soil reaction is p_u = γ·Z·K_q·D_c and at 0.259·v_u it is 0.7·p_u

#### Scenario: Lower friction gives larger movement
- **WHEN** an L bend is calculated with μ 0.40 and μ 0.20
- **THEN** the leg's movement with 0.20 is larger and is the one used for the pads

### Requirement: Laying methods
The laying method of a section SHALL be that of its section override and, without one, the project's parameter `laying_method` (cold, conventional or thermal prestressing; default conventional). It SHALL set the stress-free temperature: cold and conventional at the laying temperature; thermal prestressing and one-time compensators at the preheating temperature, by default the mean of laying and design temperature. Sections with prestressed legs SHALL design their legs and pads with VTf = T_E + (T_B − T_E)/3. Self-prestressing SHALL be reported as not supported and not calculated. An unknown method SHALL be a finding. Cold laying above `cold_laying_max_single_c` (single) or `cold_laying_max_twin_c` (twin) without length limitation SHALL be a finding, and a leg movement above `movement_prestress_mm` without prestressed legs SHALL be a finding.

#### Scenario: Thermal prestressing
- **WHEN** a section with laying temperature 10 °C and design temperature 130 °C is laid with thermal prestressing
- **THEN** it is stress-free at 70 °C and its restrained axial stress at 130 °C is that of a 60 K difference

#### Scenario: Prestressed legs
- **WHEN** a leg with laying temperature 10 °C and operating temperature 130 °C has prestressed legs
- **THEN** its pads are designed with VTf 50 °C

#### Scenario: Self-prestressing
- **WHEN** a section's laying method is self_prestress
- **THEN** it is not calculated and the report says the method is not supported

#### Scenario: Method of the project
- **WHEN** `laying_method` is thermal prestressing, the laying temperature 10 °C, the design temperature 90 °C and a section has no override
- **THEN** the section is stress-free at 50 °C

#### Scenario: Section override wins
- **WHEN** `laying_method` is thermal prestressing and a section override sets cold
- **THEN** that section is stress-free at the laying temperature and the other sections at the preheating temperature

#### Scenario: Cold project above the limit
- **WHEN** `laying_method` is cold and the design temperature of a single pipe is 100 °C
- **THEN** the section gets the finding for cold laying above `cold_laying_max_single_c`

### Requirement: One-time compensators
A `statics_points` one-time compensator SHALL let the pipe on its two sides slide against each other up to the preheating temperature and then act as rigid pipe. Its travel, axial spring rate and bellows area SHALL come from the point's columns, else from the isoplus table by DN. A one-time compensator SHALL be a finding when its travel exceeds the maximum travel, when it lies outside the restrained zone, in a bend, with less than 6 m of straight pipe on a side, or without an expansion leg or fixed point at both ends of its stretch.

#### Scenario: Travel exceeded
- **WHEN** a DN 100 one-time compensator must take 95 mm and has no own travel value
- **THEN** a finding names the travel 95 mm against 80 mm (isoplus planning manual 7/2)

#### Scenario: Compensator in the sliding zone
- **WHEN** a one-time compensator lies in a stretch shorter than the friction length
- **THEN** a finding says it lies outside the restrained zone

### Requirement: Load steps and solution
Each part SHALL be calculated in three runs: the lower friction with characteristic actions (displacements, legs, pads), the upper friction with factored actions (pressure × `gamma_pressure`, temperature difference from the stress-free temperature × `gamma_temperature`, EN 13941-1 Table 9) for the EN checks, and the upper friction with characteristic actions for the manufacturer check. Each run SHALL take the steps stress-free state, heat-up, cooling to the laying temperature and second heat-up, in temperature increments of at most `load_increment_k`, with sticking and sliding friction. Each connected part SHALL be solved on its own; a part that does not converge within `max_iterations` SHALL get a finding and no results, and the other parts SHALL still be calculated. The reactions of every part SHALL be in equilibrium with its loads.

#### Scenario: Factored run
- **WHEN** a restrained straight pipe laid at 10 °C runs at 120 °C and 16 bar
- **THEN** the run for the EN checks uses a temperature difference of 132 K and 20 bar, the other runs 110 K and 16 bar

#### Scenario: Stress range from reversal
- **WHEN** a straight pipe between two L bends is heated, cooled and heated again
- **THEN** the sliding zones reverse on cooling and the stress range is taken over the steps

#### Scenario: Equilibrium
- **WHEN** a part with one fixed point is calculated
- **THEN** the sum of the soil reactions and the fixed point force is zero within the tolerance

### Requirement: Expansion pads
The calculation SHALL place pads where the lateral soil reaction per metre in the factored run exceeds `pur_compression_max_n7mm2` times the sum of the steel outer diameters (EN 13941-1 7.3.1): in pieces of `pad_piece_m` along the leg and layers of `pad_layer_mm`, one layer more per round while the limit is exceeded, never removing a pad once placed. The lower-friction run SHALL raise a pad's thickness where its largest lateral movement would compress it beyond `pad_max_compression` by the isoplus pad curve. A pad thicker than `pad_max_thickness_mm` SHALL be a finding that names prestressed legs or a longer leg.

#### Scenario: Pads at an L bend
- **WHEN** an L bend's leg presses 0.35 MPa onto the PUR without pads
- **THEN** the leg gets pads in 40 mm layers and whole metres until the PUR compressive stress is at most 0.15 MPa

#### Scenario: Pad too thick
- **WHEN** a leg would need more than 120 mm to bring the PUR compressive stress below 0.15 MPa
- **THEN** a finding says to prestress the legs or lengthen the leg

### Requirement: Checks and limits
The EN checks SHALL use the factored run and γ_m = `gamma_m` (EN 13941-1 Table 17): A1 membrane σ_j,m ≤ σ_d from the force-controlled actions only (temperature differences are not included, 7.2.2.2); A2 ratcheting (eq. 79); C1 local buckling (uniform strain and strain range); C2 global buckling N ≤ N_cr (eq. 37, 38, γ_s = `gamma_s`); PUR compressive stress ≤ `pur_compression_max_n7mm2` (7.3.1) and PUR axial shear ≤ `tau_pur_max_n7mm2` (7.3.2); cushion stress ≤ `cushion_stress_max_kpa`; kink angle ≤ Table 7. The thermal stresses of bends, T-pieces and small angular deviations SHALL be checked by fatigue B1 on the characteristic runs (capability `statics-fatigue`). The manufacturer check SHALL compare the axial stress of the characteristic upper-friction run with the series' allowed axial stress, only for pipes whose series gives one. Minimum cover, pad thickness, cold laying, leg movement and pressure SHALL be checked as before. Each check SHALL give a verdict only when its limit has a value and a source not marked "to be confirmed", and SHALL report its clause.

#### Scenario: A1 membrane from pressure
- **WHEN** a P235GH pipe at 130 °C has a factored hoop stress of 180 N/mm²
- **THEN** the A1 check fails against σ_d ≈ 174 N/mm² and names EN 13941-1 Table 17

#### Scenario: Thermal bend stress in B1, not in A1
- **WHEN** a bend carries a high pseudo-elastic thermal stress and a small pressure stress
- **THEN** A1 passes and the bend's thermal stress range is checked by B1

#### Scenario: Local buckling
- **WHEN** a DN 100 pipe (r_m/t ≈ 15) has an axial strain range of 0.18 %
- **THEN** the C1 check fails against 0.16 %

#### Scenario: Upheaval buckling
- **WHEN** a fully restrained DN 200 pipe at 0.4 m cover carries an effective compressive force above N_cr of eq. (37)
- **THEN** the C2 check fails

#### Scenario: Manufacturer check only for its product
- **WHEN** a network has an isoplus DRE line and a line whose series gives no allowed axial stress
- **THEN** only the DRE line gets the manufacturer check, both lines get the EN checks

#### Scenario: Kink angle
- **WHEN** a kink of 3° lies in a pipe with Δσ = E·α·ΔT of 230 N/mm²
- **THEN** the check fails against 1° (Table 7)

### Requirement: Results and result state
A calculation SHALL store `statics_result_run` (time, model fingerprint, parameters used, summary, status), `statics_result_elements` (per element, carrier, load step and friction case: stresses, stress intensification factor, utilisation, governing check), `statics_result_nodes` (displacements, axial force, pads) and `statics_result_findings` (rule, severity, element or node, values with limit and source, text). The result state SHALL be missing without a run, out of date when the model is not current, its fingerprint differs from the run's, or the statics parameters, the material values or the series' allowed axial stress changed since the run, and current otherwise. New versions SHALL get the tables from `DB_versionTablesDefault.txt`, existing versions on load, child versions with their rows through the schema copy.

#### Scenario: Model rebuilt after a run
- **WHEN** the model is built again with a changed line after a calculation
- **THEN** the result state is out of date

#### Scenario: Old version loaded
- **WHEN** a version created before this change is loaded
- **THEN** the four result tables exist afterwards and are empty

### Requirement: Statics report
After a calculation the plugin SHALL show a report with the edition of EN 13941-1, the parameters used and their sources, the counts of pipes, elements and parts, the project class per section (Figure 1, and the applied class where an override raises it), the skipped lines, the parts not converged, the findings by rule with their clause, the pads, and the fatigue section of capability `statics-fatigue`. Report texts SHALL be translated (de/en).

#### Scenario: Report after a run
- **WHEN** a calculation finishes with two findings
- **THEN** the report lists both with their limits and clauses, names EN 13941-1:2019+A1:2021 and has the section "Fatigue (B1)" instead of the note "fatigue not checked"

### Requirement: Steel properties
For steels the calculation SHALL use E(T) = (21.4 − T/175)·10⁴ N/mm² and α(T) = (11.4 + T/129)·10⁻⁶ /K (EN 13941-1 eq. 2, 3). The design stress SHALL be σ_d = R_p0.2(T)/γ_m with γ_m = `gamma_m`: R_p0.2(T) from the P235GH table (R_e(20) up to 50 °C, linear between the tabulated temperatures) for a material named P235GH, otherwise R_m·(720 − T)/1400 (eq. 1) with R_m = `steel_rm_n7mm2`, never above the material's yield strength.

#### Scenario: P235GH at 130 °C
- **WHEN** a P235GH pipe is checked at 130 °C
- **THEN** R_p0.2 is about 191 N/mm² and σ_d about 174 N/mm²

#### Scenario: Steel without a table
- **WHEN** a pipe of material P235TR1 is checked at 130 °C
- **THEN** its R_p0.2 is 360·590/1400 ≈ 152 N/mm²

### Requirement: Component factors
Bends SHALL get the flexibility factor k_b of EN 13941-1 (C.1–C.3, reduced linearly below 90°) and the stress intensification factors i_a2, i_a5 and i_ap of Table C.1; directly welded T-pieces the factors of Table C.4 (run 1.2·k2 and k1, branch k, eq. C.17); small angular deviations k = 1 + 1.65·√(d_o/t)·tan Θ (C.20). Axial stresses SHALL be σ_a = i_a1·N/A + i_a2·M/W and tangential stresses σ_t = i_ap·p·d_i/(2t) + i_a5·M/W, combined by Tresca.

#### Scenario: Bend factors
- **WHEN** a DN 100 bend (114.3 × 3.6 mm) has R = 1.5·d_o
- **THEN** k_b = 1.24·d_m²/(4·t·R), i_a2 = 0.9·(d_m²/(4·t·R))^(2/3) and i_a5 = 2·i_a2

#### Scenario: Tee run and branch
- **WHEN** a DN 50 branch meets a DN 100 run at a tee
- **THEN** the run elements at the tee get k1 for bending and 1.2·k2 for axial force, the branch elements k

### Requirement: Assumptions in the start window
The window of "Calculate statics" SHALL list, before a run starts, the assumptions of the run with value and source: design temperature, design pressure, laying temperature, laying method, operation, line ends at buildings and T-piece type (choices as their text), and the numbers of section and point overrides. The design temperature row SHALL say whether simulation results exist: with results the higher of the parameter and the simulated maximum applies, without them the parameter. A button "Statics parameters…" SHALL open the statics parameter dialog; the list SHALL be read again when it closes. List and button SHALL be disabled while a calculation runs. The list SHALL NOT be editable.

#### Scenario: Assumptions of a template project
- **WHEN** the user opens "Calculate statics" in a project created from heating_network without simulation results
- **THEN** the list shows the template's design temperature with its source and the note "no simulation results", the laying method, the operation, "held" for the line ends at buildings and "drawn collar" for the T-pieces

#### Scenario: Parameter changed from the window
- **WHEN** the user presses "Statics parameters…", sets the operation to "continuous or low temperature" and closes the dialog
- **THEN** the list shows the new text without reopening the window

#### Scenario: Disabled while running
- **WHEN** a calculation is running
- **THEN** the button "Statics parameters…" is disabled

### Requirement: Line ends at buildings
A building end SHALL be a line end of the model whose line is listed in the version's customer connections or energy plant connections. A building end SHALL be held in all six degrees of freedom when `building_ends` is 1 and free when it is 0; a point override at the end SHALL win: kind fixed_point holds, kind free_end frees. Every other line end SHALL stay free unless a fixed_point override holds it. The result summary SHALL give the mode, the numbers of held and free building ends and the largest axial force of the pipe at a held end with its node, from the run with the load factors; a held end SHALL give no finding. A free building end SHALL be reported with its largest movement in the run with the lower friction and SHALL get the finding `end_movement`: a warning without a verdict while `end_max_movement_mm` has no value or its source is "to be confirmed", an error when the movement exceeds a confirmed value, no finding within it. Changing `building_ends` SHALL make the results out of date and SHALL leave the model state current.

#### Scenario: Held by default
- **WHEN** a straight line of 40 m ends at a customer, no override exists and the pipe is heated
- **THEN** the end node does not move, the summary counts one held end with its axial force and no finding `end_movement` exists

#### Scenario: Free by the project
- **WHEN** `building_ends` is 0 and `end_max_movement_mm` has no value
- **THEN** the end moves, and the finding `end_movement` gives the movement as a warning without a verdict

#### Scenario: Limit set
- **WHEN** `building_ends` is 0, `end_max_movement_mm` is 10 with a source that names a document and an end moves 25 mm
- **THEN** the finding `end_movement` is an error with the value 25 mm and the limit 10 mm

#### Scenario: Value without a confirmed source
- **WHEN** `end_max_movement_mm` is 10 and its source still starts with "to be confirmed"
- **THEN** the finding `end_movement` stays a warning without a verdict

#### Scenario: Override frees one end
- **WHEN** `building_ends` is 1 and a point of kind free_end lies on one of two building ends
- **THEN** that end is free with the finding `end_movement`, the other is held, and the summary counts one held and one free end

#### Scenario: End in the ground
- **WHEN** a line stops without a customer or an energy plant and `building_ends` is 1
- **THEN** its end is free and gets no finding `end_movement`

#### Scenario: Model stays current
- **WHEN** `building_ends` is changed after a run
- **THEN** the model state is current and the result state is out of date

### Requirement: Assumptions in the report
The statics report SHALL show, at the top of its overview, the assumptions of the run as listed in the start window with their sources, and the line ends at buildings: the mode, the numbers of held and free ends, the largest axial force on a held end with its node, and the movement of every free end with the limit and its source. The texts SHALL be translated in every language of the plugin.

#### Scenario: Report of a run with held ends
- **WHEN** a calculation with `building_ends` 1 finishes
- **THEN** the report names the laying method, the operation and the T-piece type with their sources and gives the largest force on a held end

#### Scenario: Report of a run with free ends
- **WHEN** a calculation with `building_ends` 0 and no `end_max_movement_mm` finishes
- **THEN** the report lists the movement of each free building end and says that the limit is to be confirmed

